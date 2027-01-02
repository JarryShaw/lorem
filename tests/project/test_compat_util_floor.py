# -*- coding: utf-8 -*-
"""#182: each ``Compat`` leg compiles the :file:`util/` scripts that run on it.

The scripts a KTLO leg's own Python runs, :data:`~tests._util_floors.UTIL_FLOOR_SCRIPTS`,
keep to :data:`~tests._util_floors.UTIL_FLOOR`'s syntax, so syntax newer than a KTLO
leg's would first fail on that leg's own run. Every other script runs on
ubuntu-latest's ``python3``, conda's base ``python`` or ``latest``, and keeps to the
oldest supported CPython's grammar. Python Compatibility's ``compatibility`` job
therefore compiles the floor scripts on each KTLO leg and all of :file:`util/` on each
supported one, as ``Verify package`` compiles :mod:`lorem`. Ported from DictDumper's,
after PyPCAPKit's. Pinned here, of the step ``Compile the util scripts``:

* it compiles all of :file:`util/` on a supported leg and the floor scripts on a KTLO
  one, with no ``-x`` or other path leaving a script out, so a script off the floor
  set using grammar the oldest supported CPython cannot parse fails that leg;
* it runs on every leg once the interpreter check succeeded, so on no leg of a
  docs-only or test-only diff, which skips the check;
* it is bounded and reported as ``Verify package`` is, and a script that does not
  compile fails it with one annotation, an ``::error`` on a supported leg and a
  ``::warning`` on a KTLO one, counting the failures and naming the first;
* both steps fail on a ``SyntaxWarning``, which ``PYTHONWARNINGS`` on the compile's
  command alone turns into the error: an invalid escape from CPython 3.12, a
  ``return`` in ``finally`` from 3.14; and ``-f`` compiles a script whose :file:`.pyc`
  is fresh, which would otherwise pass unread;
* ``Verify package`` then imports :mod:`lorem` outside the checkout, and fails with one
  annotation on an import that raises or finds the checkout's copy;
* the tree's :file:`util/` scripts compile quietly, run as the step runs them.

Every test reads the workflow with PyYAML, so each skips without it, and in the source
distribution, which ships no :file:`.github/`.

"""

from __future__ import annotations

#: Test tier (#172): reads Python Compatibility and runs its compile steps' shell, a question about the tree.
__tier__ = 'LATEST'

import os
import pathlib
import re
import shlex
import shutil
import subprocess  # nosec: B404
import sys
import tempfile
import unittest
from typing import TYPE_CHECKING

from tests import _workflows
from tests._bash import bash_argv
from tests._util_floors import UTIL_FLOOR, UTIL_FLOOR_SCRIPTS
from tests._workflows import evaluate_condition
from tests.project.test_ci_python_versions import expand, matrix, writable_copy
from tests.project.test_ci_workflows import BASH

if TYPE_CHECKING:
    from typing import Any

UTIL = _workflows.ROOT / 'util'
WORKFLOW = 'python-compatibility.yml'
JOB = 'compatibility'
STEP = 'Compile the util scripts'
VERIFY = 'Verify package'
#: The ``compileall`` call in a step's ``run:``, its lines joined: the variables set on its command, and its arguments.
COMPILEALL = re.compile(r'(?P<env>(?:\w+=\S+ )*)python -m compileall (?P<args>[^>\n]*?)\s*>')
#: What both steps' compile runs with, on its command alone, so a ``SyntaxWarning`` fails it.
WARNINGS = 'PYTHONWARNINGS=error::SyntaxWarning '
#: The ``env`` each step reads, and the job's, as the workflow writes them.
LEG_ENV = "Python ${{ matrix.python-version }}${{ matrix.ktlo && ' (KTLO, non-blocking)' || '' }}"
STEP_ENV = {'LEG': LEG_ENV, 'KTLO': '${{ matrix.ktlo == true }}'}
JOB_ENV = {'ANNOTATION_LEVEL': "${{ matrix.ktlo && 'warning' || 'error' }}"}
#: The legs the step is run as: each tier's oldest, as its annotations name it, with their level.
LEGS = {'supported': ('3.11', 'error', 'Python 3.11'), 'ktlo': ('3.7', 'warning', 'Python 3.7 (KTLO%2C non-blocking)')}
#: An expression of an ``env`` the steps read: a ``matrix`` property, or a condition, as ``true`` or ``false``, or
#: as what ``&&`` and ``||`` choose between.
EXPRESSION = re.compile(r"\$\{\{\s*(?:(?P<path>matrix\.[\w-]+)|(?P<condition>[^}']*?)"
                        r"(?:\s*&&\s*'(?P<then>[^']+)'\s*\|\|\s*'(?P<otherwise>[^']*)')?)\s*\}\}")
#: Each warning both steps fail on, as the lines a script gains, the line of those it is reported at, and the first
#: CPython that raises it.
SYNTAX_WARNINGS = {
    'an invalid escape': ("PROBE = '\\d'\n", 1, (3, 12)),
    'a return in finally': ('def probe():\n    try:\n        pass\n    finally:\n        return\n', 5, (3, 14)),
}
#: Grammar the oldest supported CPython cannot parse, which a script off the floor set keeps out of: PEP 701's
#: f-string reusing its quotes, as the lines a script gains, the line of those it is reported at, and the first
#: CPython that parses it.
NEWER_GRAMMAR = ("PROBE = {'k': 1}\nPROBE_TEXT = f\"{PROBE[\"k\"]}\"\n", 2, (3, 12))


def checkout() -> None:
    """Skip the caller where :file:`.github/` is missing, as in the source distribution."""
    if not _workflows.WORKFLOWS.is_dir():
        raise unittest.SkipTest('.github/ is not shipped in the source distribution')


def job() -> dict[str, Any]:
    """The ``compatibility`` job."""
    checkout()
    return _workflows.job(WORKFLOW, JOB)


def steps() -> list[dict[str, Any]]:
    """The steps of the ``compatibility`` job."""
    return job()['steps']


def step(name: str = STEP) -> dict[str, Any]:
    """The ``compatibility`` job's one step named ``name``."""
    found = [spec for spec in steps() if spec.get('name') == name]
    if len(found) != 1:
        raise AssertionError(f'{WORKFLOW} {JOB} holds {len(found)} steps named {name!r}')
    return found[0]


def legs() -> list[dict[str, Any]]:
    """The legs the job expands to on a push."""
    checkout()
    return expand(matrix(WORKFLOW, JOB))


def leg(tier: str) -> dict[str, Any]:
    """The leg of ``tier``, a key of :data:`LEGS`, as the matrix holds it."""
    version = LEGS[tier][0]
    found = [entry for entry in legs() if entry['python-version'] == version]
    if len(found) != 1 or bool(found[0].get('ktlo')) != (tier == 'ktlo'):
        raise AssertionError(f'{WORKFLOW} {JOB} holds no one {tier} leg on {version}: {found}')
    return found[0]


def render(value: object, on: dict[str, Any]) -> str:
    """``value``, an ``env`` entry, as the runner sets it on leg ``on``, for the forms :data:`EXPRESSION` reads."""
    def one(match: re.Match[str]) -> str:
        if match['path']:
            found = on.get(match['path'].split('.', 1)[1])
            return '' if found is None else str(found)
        held = evaluate_condition('${{ %s }}' % match['condition'], {'matrix': on})
        if match['then'] is None:
            return 'true' if held else 'false'
        return match['then'] if held else match['otherwise']
    text = EXPRESSION.sub(one, str(value))
    if '${{' in text:
        raise AssertionError(f'{value!r} holds an expression render() does not read')
    return text


def step_annotation(tier: str, first: str, line: int, count: int = 1, what: str = 'util/',
                    noun: str = 'scripts') -> str:
    """The step's one annotation on ``tier``'s leg where ``count`` scripts fail to compile, the first at ``line`` of
    ``first``; ``Verify package``'s, with ``what`` and ``noun`` its own."""
    _, level, title = LEGS[tier]
    return (f'::{level} title={what} does not compile on {title}::{count} {noun} fail to compile, '
            f'the first at File "{first}", line {line}; see this step\'s log.')


def import_annotation(tier: str = 'supported') -> str:
    """``Verify package``'s one annotation on ``tier``'s leg where its import raises or finds the checkout's copy."""
    _, level, title = LEGS[tier]
    return (f'::{level} title=lorem does not import from the wheel on {title}::The import raised, or found the '
            "checkout's copy; see this step's log.")


def run_step(spec: dict[str, Any], cwd: pathlib.Path, tmp: pathlib.Path, tier: str = 'supported',
             warnings: bool = True, **extra: str) -> subprocess.CompletedProcess[str]:
    """Step ``spec``'s ``run:`` in ``cwd`` on ``tier``'s leg, as the runner's bash runs it with the job's and the
    step's ``env`` and ``extra``, and this interpreter as ``python``; with ``warnings`` false, its compile less
    ``PYTHONWARNINGS``."""
    bindir = tmp / 'bin'
    bindir.mkdir(exist_ok=True)
    launcher = bindir / 'python'
    if not launcher.exists():
        # A launcher, not a symlink: through a symlink a venv's interpreter starts as its base Python, without the
        # venv's packages.
        launcher.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -B "$@"\n', encoding='utf-8')
        launcher.chmod(0o755)
    run = spec['run']
    if not warnings:
        if run.count(WARNINGS) != 1:
            raise AssertionError(f'{spec["name"]} compiles with {WARNINGS!r} {run.count(WARNINGS)} times')
        run = run.replace(WARNINGS, '')
    on = leg(tier)
    own = {key: render(value, on) for key, value in dict(job().get('env') or {}, **spec.get('env', {})).items()}
    env = {key: value for key, value in os.environ.items() if key != 'PYTHONWARNINGS'}
    env.update(own, PATH=f'{bindir}{os.pathsep}{os.environ.get("PATH", "")}', RUNNER_TEMP=str(tmp), **extra)
    return subprocess.run(bash_argv('-eo', 'pipefail', '-c', run, executable=BASH),  # nosec: B603
                          cwd=cwd, env=env, capture_output=True, text=True, check=False, timeout=120)


def annotations(result: subprocess.CompletedProcess[str]) -> tuple[int, list[str]]:
    """A run's exit status and the workflow commands it prints."""
    return result.returncode, [line for line in result.stdout.splitlines() if line.startswith('::')]


class TestEveryLegCompilesItsScripts(unittest.TestCase):
    """The step compiles :file:`util/`'s scripts wherever ``Verify package`` compiles :mod:`lorem`, and holds a
    KTLO leg to the floor scripts alone."""

    def test_it_compiles_all_of_util_on_a_supported_leg_and_the_floor_scripts_on_a_ktlo_one(self) -> None:
        """``-q -f "$@"`` alone, ``"$@"`` set to ``util`` unless the leg is KTLO: an ``-x``, an ``-i`` or a list of
        paths would leave a script out."""
        run = step()['run']
        calls = [(match['env'], shlex.split(match['args'])) for match in COMPILEALL.finditer(run.replace('\\\n', ' '))]
        self.assertEqual(calls, [(WARNINGS, ['-q', '-f', '$@'])])
        if BASH is None:  # pragma: no cover
            self.skipTest('the step is a bash script')
        self.assertIn('log=', run)
        prelude = run[:run.index('log=')] + 'printf "%s\\n" "$@"\n'
        for ktlo, expected in (('false', ['util']), ('true', sorted(UTIL_FLOOR_SCRIPTS)), ('', ['util'])):
            with self.subTest(KTLO=ktlo):
                result = subprocess.run(bash_argv('-eo', 'pipefail', '-c', prelude, executable=BASH),  # nosec: B603
                                        env={'PATH': os.environ.get('PATH', ''), 'KTLO': ktlo}, capture_output=True,
                                        text=True, check=False, timeout=30)
                self.assertEqual((result.returncode, result.stdout.splitlines(), result.stderr), (0, expected, ''))

    def test_it_runs_on_every_leg_once_the_interpreter_check_succeeded(self) -> None:
        """Each tier's oldest leg among them; and a docs-only or test-only diff skips the check on every leg."""
        condition = str(step()['if'])
        versions = [entry['python-version'] for entry in legs()]
        self.assertIn(LEGS['supported'][0], versions, 'the oldest supported CPython is one of the legs')
        self.assertIn(f'{UTIL_FLOOR[0]}.{UTIL_FLOOR[1]}', versions, 'the util floor is one of the legs')
        for outcome in ('success', 'failure', 'skipped'):
            ran = [entry['python-version'] for entry in legs()
                   if evaluate_condition(condition, {'matrix': entry, 'steps': {'python': {'outcome': outcome}}})]
            with self.subTest(python=outcome):
                self.assertEqual(ran, versions if outcome == 'success' else [])
        check = str(next(spec for spec in steps() if spec.get('id') == 'python')['if'])
        for entry in legs():
            for outcome in ('success', 'failure'):
                context = {'matrix': entry, 'needs': {'changes': {'outputs': {'light': 'true'}}},
                           'steps': {'checkout': {'outcome': outcome}, 'setup': {'outcome': outcome}}}
                with self.subTest(leg=entry['python-version'], outcome=outcome):
                    self.assertIs(evaluate_condition(check, context), False)

    def test_it_follows_the_interpreter_check_it_waits_on(self) -> None:
        names = [spec.get('name') for spec in steps()]
        check = next(index for index, spec in enumerate(steps()) if spec.get('id') == 'python')
        self.assertGreater(names.index(STEP), check)

    def test_it_is_bounded_and_reported_as_verify_package_is(self) -> None:
        """Gated on the interpreter check, where ``Verify package`` waits on the install: :file:`util/` needs no
        wheel. Its report is ``Verify package``'s, for its own log, paths and names."""
        verify, compile_util = step(VERIFY), step()
        for key in ('env', 'shell', 'continue-on-error', 'timeout-minutes'):
            with self.subTest(key=key):
                self.assertEqual(compile_util.get(key), dict(verify[key], KTLO=STEP_ENV['KTLO']) if key == 'env'
                                 else verify.get(key))
        self.assertEqual(compile_util['env'], STEP_ENV)
        self.assertEqual(job()['env'], JOB_ENV)
        self.assertEqual((verify['if'], compile_util['if']),
                         ("${{ steps.install.outcome == 'success' }}", "${{ steps.python.outcome == 'success' }}"))
        self.assertIn(f'{WARNINGS}python -m compileall -q -f lorem', verify['run'])
        report = verify['run'][:verify['run'].index('cd "$RUNNER_TEMP"')]
        for before, after in (('compileall.log', 'compileall-util.log'), (' -f lorem ', ' -f "$@" '),
                              ('title=lorem does', 'title=util/ does'), ('$count modules', '$count scripts')):
            with self.subTest(replace=before):
                self.assertEqual(report.count(before), 1)
            report = report.replace(before, after)
        run = compile_util['run']
        self.assertEqual(run[run.index('log='):], report)

    def test_both_steps_fail_on_a_syntax_warning(self) -> None:
        """``PYTHONWARNINGS`` on each compile's command alone, and in no ``env``, which would reach pip and the
        import check."""
        for name, spec in {name: step(name) for name in (VERIFY, STEP)}.items():
            with self.subTest(step=name):
                self.assertEqual([match['env'] for match in COMPILEALL.finditer(spec['run'])], [WARNINGS])
                self.assertNotIn('PYTHONWARNINGS', spec.get('env') or {})
        self.assertNotIn('PYTHONWARNINGS', job().get('env') or {})
        self.assertNotIn('PYTHONWARNINGS', _workflows.load(WORKFLOW).get('env') or {})


class TestAScriptThatDoesNotCompileFailsTheStep(unittest.TestCase):
    """The step's script, run against a copy of :file:`util/`, and ``Verify package``'s against one of
    :mod:`lorem`."""

    def setUp(self) -> None:
        if os.name == 'nt' or BASH is None:  # pragma: no cover
            self.skipTest('the step is a bash script')
        if sys.implementation.name != 'cpython':
            self.skipTest("Python Compatibility's legs are CPython")
        self.step = step()
        self.tmp = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(prefix='lorem-182-')))
        self.tree = self.tmp / 'tree'
        writable_copy(UTIL, self.tree / 'util', ignore=shutil.ignore_patterns('__pycache__'))
        #: A script off the floor set, and one on it, each with its text.
        self.target = self.tree / 'util' / 'release_tags.py'
        self.text = self.target.read_text(encoding='utf-8')
        self.floor = self.tree / 'util' / 'leg_summary.py'
        self.floor_text = self.floor.read_text(encoding='utf-8')
        self.assertNotIn('util/release_tags.py', UTIL_FLOOR_SCRIPTS)
        self.assertIn('util/leg_summary.py', UTIL_FLOOR_SCRIPTS)
        #: Each script off the floor set, as the step names it, sorted as ``compileall`` compiles them, and its text.
        self.others = sorted({f'util/{path.name}' for path in UTIL.glob('*.py')} - set(UTIL_FLOOR_SCRIPTS))
        self.assertTrue(self.others)
        self.texts = {name: (self.tree / name).read_text(encoding='utf-8') for name in self.others}

    def run_step(self, tier: str = 'supported', warnings: bool = True) -> subprocess.CompletedProcess[str]:
        return run_step(self.step, self.tree, self.tmp, tier, warnings)

    def append_to(self, names: list[str] | set[str], source: str) -> int:
        """Write each of ``names`` as its own text and ``source``, giving the first one's lines before it."""
        texts = {name: (self.tree / name).read_text(encoding='utf-8') for name in names}
        for name, text in texts.items():
            (self.tree / name).write_text(text + source, encoding='utf-8')
        return texts[sorted(names)[0]].count('\n')

    def test_the_tree_compiles_quietly(self) -> None:
        for tier in LEGS:
            with self.subTest(leg=tier):
                result = self.run_step(tier)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, '', ''))

    def test_a_syntax_error_fails_with_one_annotation(self) -> None:
        """A supported leg fails on any script; a KTLO leg on a floor script alone, with a warning."""
        self.target.write_text(self.text + 'def (:\n', encoding='utf-8')
        self.assertEqual(annotations(self.run_step()),
                         (1, [step_annotation('supported', 'util/release_tags.py', self.text.count('\n') + 1)]))
        result = self.run_step('ktlo')
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, '', ''))
        self.floor.write_text(self.floor_text + 'def (:\n', encoding='utf-8')
        self.assertEqual(annotations(self.run_step('ktlo')),
                         (1, [step_annotation('ktlo', 'util/leg_summary.py', self.floor_text.count('\n') + 1)]))

    def test_a_syntax_warning_fails_from_the_python_raising_it(self) -> None:
        """Without ``PYTHONWARNINGS``, quietly; then with it, from its first CPython with one annotation, and before
        it quietly. The first run leaves each :file:`.pyc` fresh, which ``-f`` compiles again. A supported leg is
        run with a script off the floor set gaining each warning, a KTLO leg with a floor script."""
        for tier, path, text in (('supported', self.target, self.text), ('ktlo', self.floor, self.floor_text)):
            for warning, (source, line, since) in SYNTAX_WARNINGS.items():
                with self.subTest(leg=tier, warning=warning):
                    path.write_text(text + source, encoding='utf-8')
                    result = self.run_step(tier, warnings=False)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, '', ''))
                    result = self.run_step(tier)
                    if sys.version_info[:2] >= since:
                        self.assertEqual(annotations(result), (1, [
                            step_annotation(tier, f'util/{path.name}', text.count('\n') + line)]))
                    else:
                        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, '', ''))
            path.write_text(text, encoding='utf-8')

    def test_verify_package_fails_on_a_syntax_warning_from_the_python_raising_it(self) -> None:
        """As the step above is tested, with :file:`lorem/__init__.py` gaining each warning. The import, of a copy
        outside the checkout as the install's is, prints its path, so stderr alone is quiet."""
        writable_copy(_workflows.ROOT / 'lorem', self.tree / 'lorem', ignore=shutil.ignore_patterns('__pycache__'))
        writable_copy(_workflows.ROOT / 'lorem', self.tmp / 'site' / 'lorem',
                      ignore=shutil.ignore_patterns('__pycache__'))
        target = self.tree / 'lorem' / '__init__.py'
        original = target.read_text(encoding='utf-8')
        length, verify = original.count('\n'), step(VERIFY)
        installed = {'GITHUB_WORKSPACE': str(self.tree), 'PYTHONPATH': str(self.tmp / 'site')}
        for warning, (source, line, since) in SYNTAX_WARNINGS.items():
            with self.subTest(warning=warning):
                target.write_text(original + source, encoding='utf-8')
                result = run_step(verify, self.tree, self.tmp, warnings=False, **installed)
                self.assertEqual((result.returncode, result.stderr), (0, ''))
                result = run_step(verify, self.tree, self.tmp, **installed)
                if sys.version_info[:2] >= since:
                    self.assertEqual(annotations(result), (1, [
                        step_annotation('supported', 'lorem/__init__.py', length + line, what='lorem',
                                        noun='modules')]))
                else:
                    self.assertEqual((result.returncode, result.stderr), (0, ''))

    def test_verify_package_fails_on_an_import_of_the_checkouts_copy(self) -> None:
        """Its import runs outside the checkout and prints the path it found: an installed copy passes, and the
        checkout's, found through ``PYTHONPATH``, fails with one annotation."""
        writable_copy(_workflows.ROOT / 'lorem', self.tree / 'lorem', ignore=shutil.ignore_patterns('__pycache__'))
        writable_copy(_workflows.ROOT / 'lorem', self.tmp / 'site' / 'lorem',
                      ignore=shutil.ignore_patterns('__pycache__'))
        for where, status, reported in ((self.tmp / 'site', 0, []), (self.tree, 1, [import_annotation()])):
            with self.subTest(copy=where.name):
                result = run_step(step(VERIFY), self.tree, self.tmp, GITHUB_WORKSPACE=str(self.tree),
                                  PYTHONPATH=str(where))
                self.assertEqual((result.returncode, result.stdout.splitlines(), result.stderr),
                                 (status, [str(where / 'lorem' / '__init__.py'), *reported], ''))

    def test_verify_package_fails_on_an_import_that_raises(self) -> None:
        """An installed copy raising on import prints no path, and fails each leg with the same one annotation, its
        title's ``,`` escaped on a KTLO leg, and the traceback on stderr."""
        writable_copy(_workflows.ROOT / 'lorem', self.tree / 'lorem', ignore=shutil.ignore_patterns('__pycache__'))
        site = self.tmp / 'site'
        writable_copy(_workflows.ROOT / 'lorem', site / 'lorem', ignore=shutil.ignore_patterns('__pycache__'))
        init = site / 'lorem' / '__init__.py'
        init.write_text(init.read_text(encoding='utf-8') + "raise ImportError('lorem-211')\n", encoding='utf-8')
        for tier in LEGS:
            with self.subTest(leg=tier):
                result = run_step(step(VERIFY), self.tree, self.tmp, tier, GITHUB_WORKSPACE=str(self.tree),
                                  PYTHONPATH=str(site))
                self.assertEqual((result.returncode, result.stdout.splitlines(), result.stderr.splitlines()[-1:]),
                                 (1, [import_annotation(tier)], ['ImportError: lorem-211']))

    def test_each_script_off_the_floor_set_keeps_to_grammar_the_oldest_supported_cpython_parses(self) -> None:
        """PEP 701's quote reuse in each fails the oldest supported leg, one annotation counting them all, and
        compiles from 3.12; a KTLO leg, which compiles none of them, passes."""
        source, line, since = NEWER_GRAMMAR
        length = self.append_to(self.others, source)
        result = self.run_step()
        if sys.version_info[:2] >= since:
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, '', ''))
        else:
            self.assertEqual(annotations(result),
                             (1, [step_annotation('supported', self.others[0], length + line, len(self.others))]))
        result = self.run_step('ktlo')
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, '', ''))

    def test_each_script_off_the_floor_set_fails_on_a_syntax_warning(self) -> None:
        """From the CPython raising it, one annotation counting them all, and before it quietly; a KTLO leg passes."""
        for warning, (source, line, since) in SYNTAX_WARNINGS.items():
            with self.subTest(warning=warning):
                for name, text in self.texts.items():
                    (self.tree / name).write_text(text, encoding='utf-8')
                length = self.append_to(self.others, source)
                result = self.run_step()
                if sys.version_info[:2] >= since:
                    self.assertEqual(annotations(result),
                                     (1, [step_annotation('supported', self.others[0], length + line,
                                                          len(self.others))]))
                else:
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, '', ''))
                result = self.run_step('ktlo')
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, '', ''))


if __name__ == '__main__':
    unittest.main()
