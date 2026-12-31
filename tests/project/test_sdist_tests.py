# -*- coding: utf-8 -*-
"""#137: Unit Tests runs :file:`tests` from the extracted sdist.

The sdist leaves out :file:`.github/`, the :file:`Makefile` and :file:`docs/` but
its changelog pages, and :file:`MANIFEST.in` says a test reading such a file
skips. ``sdist-tests`` holds every test to that:

* :class:`TestTheJob`: it runs once, on ``latest``, on every path but
  ``gate-only``, and ``required-checks`` needs it.
* :class:`TestTheSteps`: its steps, as ``bash -e`` runs them with a stand-in
  ``python``, build the sdist in the checkout, extract it outside the checkout
  and run ``tests`` from the extracted tree, with nothing installed, as every leg
  runs the suite.
* :class:`TestTheSkips`: a test that skips inside a ``subTest`` has run its earlier
  cases, and a run lists the skip under the case rather than the test, so the
  tests of :data:`READERS` that :func:`may_read` keeps run in a copy of the tree
  with no :file:`.github/`, and none may skip inside one. :func:`may_read`
  leaves out the tests :func:`scan` finds reading none of it, as running them too
  takes minutes, so a read in a form :func:`scan` does not see goes unchecked there,
  as it does in :data:`READERS`, which lists each module :func:`subtest_readers`
  finds reading :file:`.github/` inside one.

Ported from DictDumper's.

"""

from __future__ import annotations

#: Test tier (#172): reads Unit Tests, runs its steps under bash and the readers of .github/, a question about the tree.
__tier__ = 'LATEST'

import ast
import json
import os
import pathlib
import shutil
import subprocess  # nosec: B404
import sys
import tempfile
import textwrap
import unittest
from typing import TYPE_CHECKING

from tests import _workflows
from tests._bash import bash_argv
from tests.project.test_ci_python_versions import live_outputs, resolve, setups
from tests.project.test_codeql_report import write_launcher

if TYPE_CHECKING:
    from collections.abc import Iterator
    from typing import Any

WORKFLOW = 'unit-tests.yml'
JOB = 'sdist-tests'
#: The steps after setup-python, in order: the suite needs nothing installed, so none installs the sdist.
STEPS = ('Build and extract the sdist', 'Run the tests from the sdist')
#: A stand-in ``python``: logs its arguments and working directory to
#: ``$FAKE_PYTHON_LOG`` and, unless ``$FAKE_NO_SDIST`` is set, has ``-m build``
#: write an sdist holding ``pyproject.toml`` and ``tests/`` into ``--outdir``.
FAKE_PYTHON = textwrap.dedent('''\
    import io, json, os, sys, tarfile
    args = sys.argv[1:]
    with open(os.environ['FAKE_PYTHON_LOG'], 'a', encoding='utf-8') as file:
        file.write(json.dumps({'args': args, 'cwd': os.getcwd()}) + '\\n')
    if args[:2] == ['-m', 'build'] and not os.environ.get('FAKE_NO_SDIST'):
        outdir = args[args.index('--outdir') + 1]
        os.makedirs(outdir, exist_ok=True)
        with tarfile.open(os.path.join(outdir, 'lorem-0.0.0.tar.gz'), 'w:gz') as archive:
            for name in ('pyproject.toml', 'tests/__init__.py'):
                archive.addfile(tarfile.TarInfo(f'lorem-0.0.0/{name}'), io.BytesIO())
''')
#: How the step runs the suite: under :file:`util/cap_file_size.py`, the sdist's own copy.
UNITTEST = ('util/cap_file_size.py', 'python', '-m', 'unittest', 'discover')
#: The one expression a step's ``working-directory`` may hold, and what the runner reads it as.
RUNNER_TEMP = '${{ runner.temp }}'
#: The modules :class:`TestTheSkips` runs, among them each whose tests read :file:`.github/` in a ``subTest``.
READERS = (
    'tests.project.test_actions_pinned',
    'tests.project.test_artifact_attempts',
    'tests.project.test_check_suite_report',
    'tests.project.test_ci_conda_dry_run',
    'tests.project.test_ci_python_versions',
    'tests.project.test_ci_release',
    'tests.project.test_codeql_report',
    'tests.project.test_compat_util_floor',
    'tests.project.test_coverage_report',
    'tests.project.test_cron_python_versions',
    'tests.project.test_discussion_report',
    'tests.project.test_milestone',
    'tests.project.test_pages_discussion_report',
    'tests.project.test_pages_versions',
    'tests.project.test_project_status_on_release',
    'tests.project.test_requires_python_floor',
    'tests.project.test_secret_environments',
    'tests.project.test_stable_branch',
    'tests.project.test_sync_develop',
    'tests.project.test_test_tiers',
    'tests.project.test_update_python_versions',
    'tests.project.test_workflow_hardening',
    'tests.project.test_workflow_loader_unit',
)
#: The tree :meth:`TestTheSkips.test_none_skips_inside_a_subtest` copies, as the sdist ships it less the rest: the
#: package, the tests and the scripts they load.
TREE = ('lorem', 'tests', 'util')
#: Run in that copy: the tests of :data:`READERS` that :func:`may_read` keeps, and what :class:`SubtestSkips` saw, as
#: JSON into the file the first argument names.
DRIVER = textwrap.dedent('''\
    import json, sys, unittest
    from tests.project import test_sdist_tests as here
    functions = here.scan(here.parse_tests())[1]
    loaded = unittest.defaultTestLoader.loadTestsFromNames(here.READERS)
    suite = unittest.TestSuite(test for test in here.cases(loaded) if here.may_read(test, functions))
    result = here.SubtestSkips()
    suite.run(result)
    with open(sys.argv[1], 'w', encoding='utf-8') as file:
        json.dump({'file': here.__file__, 'skipped': sorted({type(test).__module__ for test, _ in result.skipped}),
                   'inside': sorted(result.inside)}, file)
''')
#: What runs before a test's method, so a skip there comes before its first ``subTest``.
FIXTURES = ('setUpClass', 'setUp', 'asyncSetUp')
#: A module for :func:`subtest_readers` to scan, each field a line of statements: ``setup`` in
#: ``setUp``, ``before`` above the ``subTest`` loop and ``inside`` in its body.
PROBE = textwrap.dedent('''\
    import json
    import os
    import unittest
    from tests import _workflows, helper
    from tests import _workflows as flows
    from tests._workflows import WORKFLOWS, load
    from tests.helper import UNIT as HELD, spec, text

    UNIT = WORKFLOWS / 'unit-tests.yml'
    LINT: object = WORKFLOWS / 'lint.yml'
    DOCS = _workflows.ROOT / 'docs'
    JOINED = os.path.join(os.curdir, '.github', 'workflows')
    ELSEWHERE = os.path.join(os.curdir, 'docs')

    def workflow():
        return _workflows.load('unit-tests.yml')

    def parsed(name):
        return json.loads(name)

    class TestIt(unittest.TestCase):
        def setUp(self):
            {setup}

        def jobs(self):
            return workflow()['jobs']

        def test_it(self):
            {before}
            for name in ('unit-tests.yml',):
                with self.subTest(name=name):
                    {inside}
''')
#: ``tests.helper`` for :data:`PROBE`: ``UNIT``, a path under the directory, ``spec``, which reads, and
#: ``text``, which does not.
HELPER = textwrap.dedent('''\
    from tests import _workflows

    UNIT = _workflows.WORKFLOWS / 'unit-tests.yml'

    def spec(name):
        return _workflows.steps(name, 'test')

    def text(name):
        return name
''')


def job() -> dict[str, Any]:
    if not _workflows.WORKFLOWS.is_dir():
        raise unittest.SkipTest('.github/ is not shipped in the source distribution')
    return _workflows.job(WORKFLOW, JOB)


class TestTheJob(unittest.TestCase):
    """Where ``sdist-tests`` runs, and what it gates."""

    def setUp(self) -> None:
        self.job = job()

    def test_it_runs_on_every_path_but_gate_only_and_gates(self) -> None:
        self.assertEqual(self.job['if'], '${{ inputs.gate-only != true }}')
        self.assertIn(JOB, _workflows.job(WORKFLOW, 'required-checks')['needs'])

    def test_it_runs_once_on_latest(self) -> None:
        self.assertNotIn('strategy', self.job)
        (step,) = setups(self.job)
        self.assertEqual(resolve(WORKFLOW, JOB, step['with']['python-version']), live_outputs()['latest'])

    def test_its_steps_follow_setup_python(self) -> None:
        entries = self.job['steps']
        (step,) = setups(self.job)
        self.assertEqual(tuple(entry.get('name') for entry in entries[entries.index(step) + 1:]), STEPS)


@unittest.skipIf(os.name == 'nt' or shutil.which('bash') is None or shutil.which('tar') is None,
                 'needs bash, tar and a POSIX shell')
class TestTheSteps(unittest.TestCase):
    """The job's steps, as ``bash -e`` runs them in turn from a checkout, with a stand-in ``python``."""

    def setUp(self) -> None:
        # Resolved, as the working directory the stand-in logs is.
        self.root = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(prefix='lorem-137-'))).resolve()
        for name in ('bin', 'checkout', 'runner'):
            (self.root / name).mkdir()
        write_launcher(self.root / 'bin', 'python', FAKE_PYTHON)
        self.log = self.root / 'log.jsonl'

    def run_steps(self, **env: str) -> tuple[str, str]:
        """Each of :data:`STEPS` in turn until one fails: the one that failed, if any, and its output.

        Each runs in the checkout, or in its ``working-directory``, :data:`RUNNER_TEMP` read as the runner's.

        """
        runner = self.root / 'runner'
        environ = {'PATH': f'{self.root / "bin"}{os.pathsep}{os.environ.get("PATH", "")}', 'LC_ALL': 'C',
                   'RUNNER_TEMP': str(runner), 'FAKE_PYTHON_LOG': str(self.log), **env}
        for entry in job()['steps']:
            if entry.get('name') not in STEPS:
                continue
            cwd = str(entry.get('working-directory', self.root / 'checkout')).replace(RUNNER_TEMP, str(runner))
            self.assertNotIn('${{', cwd, entry['name'])
            script = self.root / 'step.sh'
            script.write_text(entry['run'], encoding='utf-8')
            done = subprocess.run(bash_argv('-e', str(script)),  # nosec: B603 B607
                                  cwd=cwd, env=environ, capture_output=True, text=True, check=False, timeout=60)
            if done.returncode:
                return entry['name'], done.stdout + done.stderr
        return '', ''

    def calls(self, *prefix: str) -> list[dict[str, Any]]:
        """Each run of the stand-in whose arguments start with ``prefix``."""
        found = [json.loads(line) for line in self.log.read_text(encoding='utf-8').splitlines()]
        return [call for call in found if call['args'][:len(prefix)] == list(prefix)]

    def test_the_tests_run_from_the_extracted_sdist(self) -> None:
        self.assertEqual(self.run_steps(), ('', ''))
        checkout = self.root / 'checkout'
        [build] = self.calls('-m', 'build')
        self.assertIn('--sdist', build['args'])
        self.assertEqual(build['cwd'], str(checkout))
        [test] = self.calls(*UNITTEST)
        # `-v` lists each skip with its reason, so the log shows what the sdist left out.
        self.assertEqual(test['args'][len(UNITTEST):], ['-s', 'tests', '-t', '.', '-v'])
        tree = pathlib.Path(test['cwd'])
        # The archive's top-level directory, outside the checkout.
        self.assertTrue((tree / 'pyproject.toml').is_file(), tree)
        self.assertTrue((tree / 'tests' / '__init__.py').is_file(), tree)
        self.assertNotIn(checkout, [tree, *tree.parents])
        # `build` alone: the suite runs from the tree, with nothing installed.
        self.assertEqual([call['args'][3:] for call in self.calls('-m', 'pip', 'install')], [['build']])

    def test_no_sdist_runs_no_tests(self) -> None:
        failed, _ = self.run_steps(FAKE_NO_SDIST='1')
        self.assertEqual(failed, STEPS[0])
        self.assertEqual(self.calls(*UNITTEST), [])


class SubtestSkips(unittest.TestResult):
    """A run's results, and the id of each test that skipped inside a ``subTest``."""

    def __init__(self) -> None:
        super().__init__()
        self.started = ''
        self.inside: set[str] = set()

    def startTest(self, test: unittest.TestCase) -> None:
        super().startTest(test)
        self.started = test.id()

    def addSkip(self, test: unittest.TestCase, reason: str) -> None:
        super().addSkip(test, reason)
        # A subtest is a case of its own, never started; a class's or a module's skip has no case.
        if isinstance(test, unittest.TestCase) and test.id() != self.started:
            self.inside.add(self.started)


def parse_tests() -> dict[str, ast.Module]:
    """Each module under :file:`tests`, parsed and keyed by dotted name."""
    trees: dict[str, ast.Module] = {}
    for path in sorted((_workflows.ROOT / 'tests').rglob('*.py')):
        name = path.relative_to(_workflows.ROOT).with_suffix('')
        trees['.'.join(name.parts)] = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    return trees


def scan(trees: dict[str, ast.Module]) -> tuple[set[str], dict[tuple[str, str], bool]]:
    """The modules of ``trees``, parsed and keyed by dotted name, that read :file:`.github/` inside a ``subTest``, and
    each function and method of theirs, by module and qualified name, with whether it reads it anywhere.

    A module does where a statement in the body of a ``with`` holding a ``subTest(...)``
    call uses :data:`tests._workflows.WORKFLOWS`, a module constant set to
    ``WORKFLOWS / ...`` or to a call taking ``'.github'``, as
    ``os.path.join(ROOT, '.github', 'workflows')`` is, or a function of ``trees`` using
    either: :mod:`tests._workflows`'s ``load``, ``job``, ``steps`` and ``versions``, a
    module's own ``workflow()`` or ``job()``, and any other helper calling one; a function
    reads it where its body, a nested ``def`` included, uses either anywhere. A module uses
    a function by a name it defines or imports with ``from``, through a module it so
    imports, or, for a method of one of its classes, through ``self`` or ``cls``; a bare
    name counts only where it is called, since a variable may share a helper's name. Not
    seen: any other path to :file:`.github/`, such as ``ROOT / '.github'``,
    ``os.path.join(ROOT, '.github/x.yml')`` or one a function builds; a module or
    name imported other than by name in an absolute, top-level ``from``, such as by a plain
    ``import`` or ``*``; a name bound to ``WORKFLOWS`` or a path under it other than by
    ``/`` in a top-level assignment, such as ``W = WORKFLOWS``; paths carried into the
    ``with`` in a container, a local or an attribute, such as a list from ``glob``; a
    function held in a variable or defined inside another; and a method called other than
    through ``self`` or ``cls``, or inherited from another module.

    """
    home = (_workflows.__name__, 'WORKFLOWS')
    modules: dict[str, dict[str, str]] = {}
    names: dict[str, dict[str, tuple[str, str]]] = {}
    methods: dict[str, dict[str, set[tuple[str, str]]]] = {}
    bodies: dict[tuple[str, str], ast.AST] = {}

    def resolved(key: tuple[str, str]) -> tuple[str, str]:
        """``key``, a module and a name in it, or ``home`` where that name holds a path under it."""
        return home if names.get(key[0], {}).get(key[1]) == home else key

    def uses(module: str, node: ast.AST) -> set[tuple[str, str]]:
        """What ``node``, in ``module``, uses: ``home``, and each function by its module and qualified name."""
        called = {id(call.func) for call in ast.walk(node) if isinstance(call, ast.Call)}
        found: set[tuple[str, str]] = set()
        for sub in ast.walk(node):
            if isinstance(sub, ast.Name) and sub.id in names[module]:
                key = resolved(names[module][sub.id])
                if id(sub) in called or key == home:
                    found.add(key)
            elif isinstance(sub, ast.Attribute) and isinstance(sub.value, ast.Name):
                if sub.value.id in modules[module]:
                    found.add(resolved((modules[module][sub.value.id], sub.attr)))
                elif sub.value.id in ('self', 'cls'):
                    found |= methods[module].get(sub.attr, set())
        return found

    for module, tree in trees.items():
        modules[module], methods[module] = {}, {}
        # Its own name for the directory, which the other modules import.
        names[module] = {'WORKFLOWS': home} if module == home[0] else {}
        for node in tree.body:
            if isinstance(node, ast.ImportFrom) and node.module and not node.level:
                for alias in node.names:
                    local, full = alias.asname or alias.name, f'{node.module}.{alias.name}'
                    if full in trees:
                        modules[module][local] = full
                    else:
                        names[module][local] = (node.module, alias.name)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                names[module][node.name] = (module, node.name)
                bodies[module, node.name] = node
            elif isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        bodies[module, f'{node.name}.{item.name}'] = item
                        methods[module].setdefault(item.name, set()).add((module, f'{node.name}.{item.name}'))
            elif isinstance(node, (ast.Assign, ast.AnnAssign)) and (
                    isinstance(node.value, ast.BinOp) and isinstance(node.value.op, ast.Div)
                    and home in uses(module, node.value.left) or isinstance(node.value, ast.Call)
                    and any(isinstance(arg, ast.Constant) and arg.value == '.github' for arg in node.value.args)):
                for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                    if isinstance(target, ast.Name):
                        names[module][target.id] = home

    reach = {key: uses(key[0], body) for key, body in bodies.items()}
    read: set[tuple[str, str]] = set()
    more = {home}
    while more:
        read |= more
        more = {key for key, used in reach.items() if key not in read and not used.isdisjoint(read)}
    subtests = [(module, node) for module, tree in trees.items() for node in ast.walk(tree)
                if isinstance(node, (ast.With, ast.AsyncWith)) and any(
                    isinstance(item.context_expr, ast.Call) and isinstance(item.context_expr.func, ast.Attribute)
                    and item.context_expr.func.attr == 'subTest' for item in node.items)]
    return ({module for module, node in subtests
             if any(not uses(module, statement).isdisjoint(read) for statement in node.body)},
            {key: key in read for key in bodies})


def subtest_readers(trees: dict[str, ast.Module]) -> set[str]:
    """The modules of ``trees`` that read :file:`.github/` inside a ``subTest``, as :func:`scan` finds them."""
    return scan(trees)[0]


def cases(suite: unittest.TestSuite) -> Iterator[unittest.TestCase]:
    """Each test of ``suite``, its nested suites flattened, in order."""
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from cases(test)
        else:
            yield test


def may_read(test: unittest.TestCase, functions: dict[tuple[str, str], bool]) -> bool:
    """Whether ``test`` may read :file:`.github/`, by :func:`scan`'s ``functions``: where its method or one of
    :data:`FIXTURES` reads it, as its class or any class it derives from defines it, since ``super()`` reaches those
    unseen, or where the scan read no such method, as in a nested class."""
    mro = type(test).__mro__
    name = test.id().rpartition('.')[2]
    method = [(klass.__module__, f'{klass.__qualname__}.{name}') for klass in mro if name in vars(klass)]
    fixtures = [(klass.__module__, f'{klass.__qualname__}.{fixture}') for fixture in FIXTURES for klass in mro
                if fixture in vars(klass)]
    return not method or method[0] not in functions or any(functions.get(key, False) for key in method + fixtures)


class TestTheSkips(unittest.TestCase):
    """Each test of :data:`READERS` that reads :file:`.github/` skips before its first ``subTest``; :data:`READERS`
    holds every module reading it inside one."""

    maxDiff = None

    def test_none_skips_inside_a_subtest(self) -> None:
        """Only the tests :func:`may_read` keeps run, as running the rest too takes minutes. The rest are those
        :func:`scan` finds reading none of :file:`.github/`, so a read in a form it does not see goes unchecked here, as
        in :meth:`test_every_module_reading_inside_one_is_listed`.

        They run in a copy of :data:`TREE`, which holds no :file:`.github/`, as the sdist holds none, rather than with
        the directory moved in this process: :mod:`tests._workflow_files` and the modules keeping to Python 3.11 name
        it by a string, and decide a class's skip as they are imported (#172).

        """
        with tempfile.TemporaryDirectory(prefix='lorem-137-') as tmp:
            copy = pathlib.Path(tmp).resolve()
            for name in TREE:
                shutil.copytree(_workflows.ROOT / name, copy / name, ignore=shutil.ignore_patterns('__pycache__'))
            env = {key: value for key, value in os.environ.items() if key != 'PYTHONPATH'}
            done = subprocess.run([sys.executable, '-c', DRIVER, str(copy / 'result.json')],  # nosec: B603
                                  cwd=copy, env=env, capture_output=True, text=True, check=False, timeout=300)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            found = json.loads((copy / 'result.json').read_text(encoding='utf-8'))
        self.assertEqual(pathlib.Path(found['file']).parent, copy / 'tests' / 'project')
        self.assertLessEqual(set(READERS), set(found['skipped']), 'a module skipped no test, so it still read .github/')
        self.assertEqual(found['inside'], [], 'read .github/ before the first subTest')

    def test_the_result_sees_a_skip_inside_a_subtest(self) -> None:
        """The contrast that shows :class:`SubtestSkips` can fail: it keeps a test skipping inside a ``subTest``, not
        one skipping before its first, nor a class's skip, which has no case."""
        class Probe(unittest.TestCase):
            def test_inside(self) -> None:
                for case in ('a',):
                    with self.subTest(case=case):
                        self.skipTest('inside')

            def test_before(self) -> None:
                self.skipTest('before')

        class Skipped(unittest.TestCase):
            @classmethod
            def setUpClass(cls) -> None:
                raise unittest.SkipTest('class')

            def test_it(self) -> None:
                pass

        result = SubtestSkips()
        unittest.TestSuite([Probe('test_inside'), Probe('test_before'), Skipped('test_it')]).run(result)
        self.assertEqual(len(result.skipped), 3)
        self.assertEqual(sorted(result.inside), [Probe('test_inside').id()])

    def test_the_selection_keeps_each_test_that_may_read(self) -> None:
        """:func:`may_read` keeps a test whose method, or a fixture of any class it derives from, reads, or whose
        method the scan did not read, and leaves out the rest; an inherited method counts as the class defining it."""
        class Base(unittest.TestCase):
            @classmethod
            def setUpClass(cls) -> None:
                pass

            def setUp(self) -> None:
                pass

            async def asyncSetUp(self) -> None:
                pass

            def test_inherited(self) -> None:
                pass

            def test_overridden(self) -> None:
                pass

            def test_overridden_unread(self) -> None:
                pass

        class Probe(Base):
            def setUp(self) -> None:
                super().setUp()

            def test_overridden(self) -> None:
                super().test_overridden()

            def test_overridden_unread(self) -> None:
                super().test_overridden_unread()

            def test_reads(self) -> None:
                pass

            def test_reads_not(self) -> None:
                pass

            def test_unread(self) -> None:
                pass

        def key(klass: type, name: str) -> tuple[str, str]:
            return klass.__module__, f'{klass.__qualname__}.{name}'

        def kept() -> list[str]:
            return [name for name in names if may_read(Probe(name), functions)]

        functions = {key(Base, 'setUpClass'): False, key(Base, 'setUp'): False, key(Base, 'asyncSetUp'): False,
                     key(Base, 'test_inherited'): False, key(Base, 'test_overridden'): True,
                     key(Base, 'test_overridden_unread'): False, key(Probe, 'setUp'): False,
                     key(Probe, 'test_overridden'): False, key(Probe, 'test_reads'): True,
                     key(Probe, 'test_reads_not'): False}
        names = ('test_inherited', 'test_overridden', 'test_overridden_unread', 'test_reads', 'test_reads_not',
                 'test_unread')
        self.assertEqual(kept(), ['test_overridden', 'test_overridden_unread', 'test_reads', 'test_unread'])
        functions[key(Base, 'setUp')] = True
        self.assertEqual(kept(), list(names))
        functions[key(Base, 'setUp')], functions[key(Base, 'setUpClass')] = False, True
        self.assertEqual(kept(), list(names))
        functions[key(Base, 'setUpClass')], functions[key(Base, 'asyncSetUp')] = False, True
        self.assertEqual(kept(), list(names))

    def test_every_module_reading_inside_one_is_listed(self) -> None:
        """Found in the files, so a module :data:`READERS` leaves out is not left unchecked.

        Each module under :file:`tests` that :func:`subtest_readers` finds is listed. One
        that reads only before its first ``subTest``, in ``setUp`` or above the loop,
        skips the whole test there and need not be; one already listed stays allowed.

        """
        self.assertEqual(sorted(subtest_readers(parse_tests()) - set(READERS)), [], 'reads .github/ inside a subTest')

    def test_the_scan_sees_each_form(self) -> None:
        """Each read :func:`subtest_readers` counts inside a ``subTest``, and what it passes over."""
        helpers = ast.parse(pathlib.Path(_workflows.__file__).read_text(encoding='utf-8'))
        for setup, before, inside, reads in (('pass', 'pass', 'load(name)', True),
                                             ('pass', 'pass', "_workflows.job(name, 'test')", True),
                                             ('pass', 'pass', "_workflows.versions(name, 'actions/checkout')", True),
                                             ('pass', 'pass', 'WORKFLOWS.is_dir()', True),
                                             ('pass', 'pass', '_workflows.WORKFLOWS / name', True),
                                             ('pass', 'pass', 'UNIT.read_text()', True),
                                             ('pass', 'pass', 'helper.UNIT.is_file()', True),
                                             ('pass', 'pass', 'workflow()', True),
                                             ('pass', 'pass', 'self.jobs()', True),
                                             ('pass', 'pass', 'spec(name)', True),
                                             ('pass', 'pass', 'flows.load(name)', True),
                                             ('pass', 'pass', 'HELD.is_file()', True),
                                             ('pass', 'pass', 'LINT.read_text()', True),
                                             ('pass', 'pass', 'os.listdir(JOINED)', True),
                                             ('pass', 'pass', 'cls.jobs()', True),
                                             ('pass', 'pass', 'pass; workflow()', True),
                                             ('workflow()', 'pass', 'pass', False),
                                             ('pass', 'workflow()', 'pass', False),
                                             ('pass', 'pass', 'parsed(name)', False),
                                             ('pass', 'pass', 'text(name)', False),
                                             ('pass', 'pass', 'json.load(name)', False),
                                             ('pass', 'pass', 'DOCS.is_dir()', False),
                                             ('pass', 'pass', 'os.listdir(ELSEWHERE)', False),
                                             ('pass', 'pass', '_workflows.loads(name)', False),
                                             ('pass', 'pass', "for workflow in ('a',): workflow.upper()", False)):
            with self.subTest(setup=setup, before=before, inside=inside):
                probe = ast.parse(PROBE.format(setup=setup, before=before, inside=inside))
                found = subtest_readers({_workflows.__name__: helpers, 'tests.helper': ast.parse(HELPER),
                                         'tests.probe': probe})
                self.assertEqual(found, {'tests.probe'} if reads else set())


if __name__ == '__main__':
    unittest.main()
