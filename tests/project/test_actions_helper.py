# -*- coding: utf-8 -*-
"""#137: :file:`util/_actions.py`, the GitHub Actions plumbing the :file:`util/` scripts share.

* :class:`TestStandardLibraryOnly` holds the helper to the standard library, since a
  step may run a script on the image's ``python3`` before anything is installed, and
  to what :data:`~tests._util_floors.UTIL_FLOOR` parses and runs, as one of
  :data:`~tests._util_floors.UTIL_FLOOR_SCRIPTS`: :file:`util/leg_summary.py` imports
  it on a KTLO leg's own interpreter.
* :class:`TestCommands`, :class:`TestFiles` and :class:`TestTheSummaryCopy` pin each
  function's exact output, GitHub's escaping included.
* :class:`TestFilesWithWindowsLineEnds` runs :class:`TestFiles` again where text
  files end their lines in ``\\r\\n``, as on Windows.
* :class:`TestExitStatus` pins the ``exit_status`` each release script keeps.
* :class:`TestScriptsImportIt` imports each script that imports the helper as a
  package module and by path, and runs it as the steps do.
* :class:`TestTheStepsCheckItOut` holds every sparse checkout of such a script to
  listing the helper too.

Only :class:`TestTheStepsCheckItOut` reads :file:`.github/`, with PyYAML, so it skips
without either, as in the source distribution. Ported from DictDumper's.

"""

from __future__ import annotations

#: Test tier (#172): reads util/ and the workflows and runs the scripts, a question about the tree.
__tier__ = 'LATEST'

import ast
import contextlib
import io
import json
import os
import pathlib
import re
import shutil
import subprocess  # nosec: B404
import sys
import tempfile
import types
import unittest
from typing import TYPE_CHECKING
from unittest import mock

from tests import _workflows
from tests._util_floors import UTIL_FLOOR, UTIL_FLOOR_SCRIPTS
from tests._workflows import HAS_YAML, NO_YAML
from tests.project.test_sync_develop import load_script
from util import _actions

if TYPE_CHECKING:
    from collections.abc import Iterator
    from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
HELPER = ROOT / 'util' / '_actions.py'
#: The top-level modules the helper imports, each in the standard library of every
#: Python from :data:`~tests._util_floors.UTIL_FLOOR`: the running interpreter's
#: :data:`sys.stdlib_module_names` would pass a newer one, such as ``annotationlib``.
#: No ``__future__``, since ``from __future__ import annotations`` needs 3.7.
STDLIB = frozenset({'contextlib', 'io', 'os', 'sys', 'uuid'})
#: Each script that imports the helper, sorted, with a trivial run of it that gets
#: past its imports: ``(arguments, environment)``.
RUNS = {
    'util/check_suite_report.py': (['--help'], {}),
    'util/classify_changes.py': ([], {'OWN_PR': 'false'}),
    'util/codeql_report.py': (['--help'], {}),
    'util/coverage_report.py': (['--help'], {}),
    'util/discussion_report.py': (['--help'], {}),
    'util/index_listed.py': (['--help'], {}),
    'util/installed_package.py': (['--help'], {}),
    'util/issue_pr_kinds.py': (['--help'], {}),
    'util/leg_summary.py': (['--help'], {}),
    'util/milestone.py': (['--help'], {}),
    'util/project_status.py': (['--help'], {}),
    'util/python_versions.py': (['--help'], {}),
    'util/release_conda.py': (['--help'], {}),
    'util/release_status.py': (['--help'], {}),
    'util/release_tags.py': (['--help'], {}),
    'util/release_upload.py': (['--help'], {}),
    'util/stable_branch.py': (['--help'], {}),
    'util/sync_develop.py': (['--help'], {}),
    'util/update_python_versions.py': (['--help'], {}),
}
#: The release scripts, each keeping its own ``exit_status``.
EXIT_STATUS = ('release_conda', 'release_tags', 'release_upload')
#: A child's script, run from the root: for each script path after the mode, the
#: name and file of the helper it imports, ``package`` imported as
#: ``util.<script>`` and ``path`` loaded by path; an error as its ``repr``.
IMPORTS = '''\
import importlib, importlib.util, json, pathlib, sys
found = {}
for path in sys.argv[2:]:
    try:
        if sys.argv[1] == 'package':
            module = importlib.import_module(path[:-len('.py')].replace('/', '.'))
        else:
            spec = importlib.util.spec_from_file_location('loaded_' + pathlib.Path(path).stem, path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        found[path] = [module._actions.__name__, module._actions.__file__]
    except Exception as error:
        found[path] = [repr(error), '']
print(json.dumps(found))
'''
#: Appended to a copy of the helper: it names itself on import, and at exit every
#: ``util`` module loaded, where ``-X importtime`` would print nothing on PyPy.
PROBE = ('\nimport atexit as _atexit, sys as _sys\n'
         "print('probe:', __name__, __file__, file=_sys.stderr)\n"
         "_atexit.register(lambda: print('probe-util:', sorted(m for m in _sys.modules if m.split('.')[0] == 'util'),\n"
         '                               file=_sys.stderr))\n')


@contextlib.contextmanager
def captured() -> Iterator[io.BytesIO]:
    """Standard output, as the bytes written to it, :attr:`~io.TextIOWrapper.buffer` included."""
    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding='utf-8', newline='\n', write_through=True)
    try:
        with mock.patch.object(sys, 'stdout', stream):
            yield raw
    finally:
        stream.detach()  # so the wrapper, once collected, leaves ``raw`` open to read


def imported(source: str) -> set[str]:
    """The top-level module of each import in ``source``, a relative one as ``.``."""
    names = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(alias.name.split('.')[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.add('.' if node.level else str(node.module).split('.')[0])
    return names


def newer_syntax(source: str) -> list[tuple[int, str]]:
    """Each f-string and each annotation that is no string literal in ``source``, by line: what 3.5 cannot parse
    or would evaluate, and ``feature_version`` cannot see on an interpreter whose floor for it is 3.7."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.JoinedStr):
            found.append((node.lineno, 'f-string'))
        annotations: list[ast.expr | None] = []
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            arguments = node.args
            annotations.append(node.returns)
            annotations.extend(arg.annotation for arg in (*arguments.posonlyargs, *arguments.args,
                                                          *arguments.kwonlyargs, arguments.vararg, arguments.kwarg)
                               if arg is not None)
        elif isinstance(node, ast.AnnAssign):
            annotations.append(node.annotation)
        for annotation in annotations:
            if annotation is not None and not (isinstance(annotation, ast.Constant)
                                               and isinstance(annotation.value, str)):
                found.append((annotation.lineno, 'annotation ' + ast.unparse(annotation)))
    return sorted(found)


def imports_the_helper(source: str) -> bool:
    """Whether ``source`` imports the helper, as ``_actions`` or as ``util._actions``."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import) and {alias.name for alias in node.names} & {'_actions', 'util._actions'}:
            return True
        if isinstance(node, ast.ImportFrom) and not node.level and (
                node.module in ('_actions', 'util._actions')
                or (node.module == 'util' and '_actions' in {alias.name for alias in node.names})):
            return True
    return False


def child_environ(**extra: str) -> dict[str, str]:
    """This process's environment for a child, less what a step's would not hold, with ``extra``."""
    env = {key: value for key, value in os.environ.items() if not key.startswith(('GITHUB_', 'PYTHON'))}
    env.update(extra)
    return env


class TestStandardLibraryOnly(unittest.TestCase):
    """The helper imports nothing but the standard library of every Python from
    :data:`~tests._util_floors.UTIL_FLOOR`, and is written in that floor's syntax."""

    def setUp(self) -> None:
        self.source = HELPER.read_text(encoding='utf-8')

    def test_it_parses_at_the_floor(self) -> None:
        """Best-effort on a newer interpreter, as ``feature_version`` is."""
        self.assertIn('util/_actions.py', UTIL_FLOOR_SCRIPTS)
        ast.parse(self.source, filename=str(HELPER), feature_version=UTIL_FLOOR)

    def test_it_holds_no_f_string_and_only_string_annotations(self) -> None:
        """What ``feature_version`` misses below 3.7: an f-string 3.5 cannot parse, and an annotation it would
        evaluate, such as ``str | None``."""
        self.assertEqual(UTIL_FLOOR, (3, 5))
        self.assertEqual(newer_syntax(self.source), [])

    def test_the_syntax_check_sees_each_form(self) -> None:
        self.assertEqual(newer_syntax("x = f'{1}'\n"), [(1, 'f-string')])
        self.assertEqual(newer_syntax('def f(a: int, *b: str, c: "str", **d) -> bool:\n    e: list = []\n'),
                         [(1, 'annotation bool'), (1, 'annotation int'), (1, 'annotation str'), (2, 'annotation list')])
        self.assertEqual(newer_syntax("def f(a: 'int', *, b: 'str' = '') -> 'None':\n    pass\n"), [])

    def test_it_imports_only_what_the_floor_has(self) -> None:
        extra = sorted(imported(self.source) - STDLIB)
        self.assertEqual(extra, [], f'util/_actions.py imports {extra}: check that each is in the standard '
                                    'library of every Python from UTIL_FLOOR, then add it to STDLIB in this test')
        self.assertEqual(sorted(STDLIB - imported(self.source)), [], 'STDLIB allows a module the helper does not '
                                                                     'import: drop it from STDLIB')

    def test_each_module_allowed_is_in_the_standard_library(self) -> None:
        self.assertEqual(sorted(STDLIB - sys.stdlib_module_names), [])

    def test_the_import_check_sees_a_newer_module(self) -> None:
        self.assertEqual(sorted(imported('import annotationlib\nfrom os import path\n') - STDLIB), ['annotationlib'])
        self.assertEqual(sorted(imported('def f():\n    from . import x\n') - STDLIB), ['.'])
        self.assertEqual(sorted(imported('from __future__ import annotations\n') - STDLIB), ['__future__'])


class TestCommands(unittest.TestCase):
    """Workflow commands, escaped as GitHub's reference and ``@actions/core`` escape them."""

    def test_a_message_escapes_percent_and_line_breaks(self) -> None:
        self.assertEqual(_actions.escape_data('100% a\r\nb: c, d'), '100%25 a%0D%0Ab: c, d')

    def test_a_property_escapes_colon_and_comma_too(self) -> None:
        self.assertEqual(_actions.escape_property('100% a\r\nb: c, d'), '100%25 a%0D%0Ab%3A c%2C d')

    def test_percent_is_escaped_first(self) -> None:
        """An escape already in the text is the text, so its ``%`` is escaped once."""
        self.assertEqual(_actions.escape_data('%0A'), '%250A')
        self.assertEqual(_actions.escape_property('%2C,'), '%252C%2C')

    def test_an_annotation_without_properties(self) -> None:
        self.assertEqual(_actions.annotation('error', 'it failed: 1, 2'), '::error::it failed: 1, 2')

    def test_an_annotation_with_properties_in_order(self) -> None:
        self.assertEqual(_actions.annotation('notice', 'a\nb', line=3, file='x,y.py', title='T: 1, 2'),
                         '::notice title=T%3A 1%2C 2,file=x%2Cy.py,line=3::a%0Ab')
        self.assertEqual(_actions.annotation('warning', 'm', file='f.py'), '::warning file=f.py::m')

    def test_an_annotation_unescaped(self) -> None:
        self.assertEqual(_actions.annotation('warning', '100%\nraw', title='a%2Cb: c', escape=False),
                         '::warning title=a%2Cb: c::100%\nraw')

    def test_an_annotation_names_a_level(self) -> None:
        with self.assertRaises(ValueError):
            _actions.annotation('debug', 'm')

    def test_annotate_prints_the_line(self) -> None:
        stream = io.StringIO()
        _actions.annotate('warning', 'a\rb', title='t', stream=stream)
        self.assertEqual(stream.getvalue(), '::warning title=t::a%0Db\n')
        with captured() as raw:
            _actions.annotate('error', 'm')
        self.assertEqual(raw.getvalue(), b'::error::m\n')

    def test_a_group_ends_however_its_block_does(self) -> None:
        with captured() as raw:
            with self.assertRaises(KeyError):
                with _actions.group('a\nb'):
                    print('inside')
                    raise KeyError
        self.assertEqual(raw.getvalue(), b'::group::a%0Ab\ninside\n::endgroup::\n')


class TestExitStatus(unittest.TestCase):
    """Each release script's ``exit_status``, the code its command ended with as the shell reports it."""

    def test_exit_status_is_the_shells(self) -> None:
        for name in EXIT_STATUS:
            with self.subTest(script=name):
                script = load_script(name)
                self.assertEqual([script.exit_status(code) for code in (0, 1, 2, -9, -15)], [0, 1, 2, 137, 143])


class TestFiles(unittest.TestCase):
    """``$GITHUB_OUTPUT`` and ``$GITHUB_STEP_SUMMARY``, appended to in UTF-8."""

    def setUp(self) -> None:
        self.path = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(prefix='lorem-137-'))) / 'file'
        self.path.write_bytes(b'before\n')

    def read(self) -> bytes:
        return self.path.read_bytes()

    def test_an_output(self) -> None:
        env = {'GITHUB_OUTPUT': str(self.path)}
        self.assertTrue(_actions.set_output('code', 'true', environ=env))
        self.assertTrue(_actions.set_output('key', 'a=b é', environ=env))
        self.assertEqual(self.read(), 'before\ncode=true\nkey=a=b é\n'.encode('utf-8'))

    def test_a_multiline_output_has_a_fresh_delimiter(self) -> None:
        env = {'GITHUB_OUTPUT': str(self.path)}
        _actions.set_output('list', 'a\nb', environ=env)
        _actions.set_output('list', 'c\n', environ=env)
        text = self.read().decode('utf-8')
        found = re.fullmatch(r'before\nlist<<(EOF_[0-9a-f]{32})\na\nb\n\1\nlist<<(EOF_[0-9a-f]{32})\nc\n\n\2\n', text)
        self.assertIsNotNone(found, text)
        assert found is not None  # nosec: B101
        self.assertNotEqual(found.group(1), found.group(2))

    def test_a_carriage_return_takes_the_multiline_form_too(self) -> None:
        _actions.set_output('cr', 'a\rb', environ={'GITHUB_OUTPUT': str(self.path)})
        text = self.read()
        found = re.fullmatch(rb'before\ncr<<(EOF_[0-9a-f]{32})\na\rb\n\1\n', text)
        self.assertIsNotNone(found, text)

    def test_an_unset_file(self) -> None:
        """A ``required`` write raises :exc:`KeyError`, as ``os.environ[...]`` does; any other writes nothing."""
        for env in ({}, {'GITHUB_OUTPUT': '', 'GITHUB_STEP_SUMMARY': ''}):
            with self.subTest(env=env):
                self.assertIs(_actions.set_output('code', 'true', required=False, environ=env), False)
                self.assertIs(_actions.summary('line', required=False, environ=env), False)
        with self.assertRaises(KeyError):
            _actions.set_output('code', 'true', environ={})
        with self.assertRaises(KeyError):
            _actions.summary('line', environ={})
        with self.assertRaises(KeyError):
            _actions.open_summary(environ={})

    def test_it_reads_the_environment_by_default(self) -> None:
        with mock.patch.dict(os.environ, {'GITHUB_OUTPUT': str(self.path), 'GITHUB_STEP_SUMMARY': str(self.path)}):
            _actions.set_output('a', '1')
            _actions.summary('- one', '- two')
            with _actions.open_summary() as page:
                print('| table |', file=page)
        self.assertEqual(self.read(), b'before\na=1\n- one\n- two\n| table |\n')

    def test_the_job_summary_copy(self) -> None:
        copy = self.path.with_name('copy')
        env = {'GITHUB_STEP_SUMMARY': str(self.path), _actions.SUMMARY_COPY: str(copy)}
        _actions.summary('- one', environ=env)
        self.assertEqual(copy.read_bytes(), b'- one\n')


class TestFilesWithWindowsLineEnds(TestFiles):
    """:class:`TestFiles` again where text files end their lines in ``\\r\\n``, as on Windows.

    :mod:`_pyio` stands in for :func:`io.open`, since it reads :data:`os.linesep` and
    the C implementation fixes the line end when CPython is built.

    """

    def setUp(self) -> None:
        super().setUp()
        try:
            import _pyio  # pylint: disable=import-outside-toplevel
        except ImportError:  # pragma: no cover
            self.skipTest('no _pyio')
        self.enterContext(mock.patch.object(_actions, 'io', types.SimpleNamespace(open=_pyio.open)))
        self.enterContext(mock.patch.object(os, 'linesep', '\r\n'))


class TestTheSummaryCopy(unittest.TestCase):
    """The helper writes the job's copy of its summary where ``JOB_SUMMARY_COPY`` names one."""

    def setUp(self) -> None:
        tmp = self.enterContext(tempfile.TemporaryDirectory(prefix='lorem-137-'))
        self.page = pathlib.Path(tmp) / 'summary'
        self.copy = pathlib.Path(tmp) / 'job-summary.md'
        self.copy.write_text('earlier step\n', encoding='utf-8')

    def test_both_writers_copy(self) -> None:
        env = {'GITHUB_STEP_SUMMARY': str(self.page), _actions.SUMMARY_COPY: str(self.copy)}
        self.assertEqual(_actions.SUMMARY_COPY, 'JOB_SUMMARY_COPY')
        self.assertTrue(_actions.summary('- one', environ=env))
        with _actions.open_summary(environ=env) as page:
            print('| table |', file=page)
            page.write('tail\n')
        self.assertEqual(self.page.read_text(encoding='utf-8'), '- one\n| table |\ntail\n')
        self.assertEqual(self.copy.read_text(encoding='utf-8'), 'earlier step\n- one\n| table |\ntail\n')

    def test_without_it_nothing_is_copied(self) -> None:
        env = {'GITHUB_STEP_SUMMARY': str(self.page), _actions.SUMMARY_COPY: ''}
        _actions.summary('- one', environ=env)
        with _actions.open_summary(environ={'GITHUB_STEP_SUMMARY': str(self.page)}) as page:
            print('two', file=page)
        self.assertEqual(self.page.read_text(encoding='utf-8'), '- one\ntwo\n')
        self.assertEqual(self.copy.read_text(encoding='utf-8'), 'earlier step\n')

    def test_a_copy_whose_write_fails_is_dropped_and_the_summary_kept(self) -> None:
        """Closed and left behind after the write that failed, and the summary written all the same."""
        copy = mock.Mock(write=mock.Mock(side_effect=OSError('disk full')))
        # Closing it afterwards closes the summary alone.
        with _actions._Teed(self.page.open('a', encoding='utf-8'), copy) as teed:  # pylint: disable=protected-access
            teed.write('one\n')
            teed.write('two\n')
            teed.flush()
        self.assertEqual(self.page.read_text(encoding='utf-8'), 'one\ntwo\n')
        copy.write.assert_called_once_with('one\n')
        copy.close.assert_called_once_with()

    def test_a_copy_whose_flush_fails_is_dropped_and_the_summary_flushed(self) -> None:
        """As a failed write drops the copy, a failed flush does; a write gives the characters the summary took."""
        copy = mock.Mock(flush=mock.Mock(side_effect=OSError('disk full')))
        with self.page.open('a', encoding='utf-8') as file:
            teed = _actions._Teed(file, copy)  # pylint: disable=protected-access
            self.assertEqual(teed.write('one\n'), 4)
            teed.flush()
            self.assertEqual(self.page.read_text(encoding='utf-8'), 'one\n')
            teed.write('two\n')
        copy.write.assert_called_once_with('one\n')
        copy.flush.assert_called_once_with()
        copy.close.assert_called_once_with()

    def test_a_copy_that_cannot_open_is_left_out(self) -> None:
        env = {'GITHUB_STEP_SUMMARY': str(self.page), _actions.SUMMARY_COPY: str(self.copy.parent / 'no' / 'file')}
        self.assertTrue(_actions.summary('- one', environ=env))
        self.assertEqual(self.page.read_text(encoding='utf-8'), '- one\n')


class TestScriptsImportIt(unittest.TestCase):
    """Each script finds the helper as a package module, loaded by path, and run as a step runs it."""

    def imports(self, mode: str) -> dict[str, list[str]]:
        """What :data:`IMPORTS` finds of each script in ``mode``, in a fresh interpreter at the root.

        Not this one, where a script loaded with :file:`util/` on :data:`sys.path` may have left
        ``_actions`` imported, for the first branch to find.

        """
        result = subprocess.run([sys.executable, '-B', '-c', IMPORTS, mode, *RUNS], cwd=ROOT,  # nosec: B603
                                env=child_environ(), capture_output=True, text=True, check=False, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        return json.loads(result.stdout)

    def test_the_runs_name_every_script_that_imports_it(self) -> None:
        found = [f'util/{path.name}' for path in sorted((ROOT / 'util').glob('*.py'))
                 if path != HELPER and imports_the_helper(path.read_text(encoding='utf-8'))]
        self.assertEqual(list(RUNS), found)

    def test_the_scan_sees_each_form_of_import(self) -> None:
        for source in ('import _actions\n', 'from util import _actions\n', 'from util import x, _actions\n',
                       'import util._actions\n', 'from util._actions import say\n',
                       'try:\n    import _actions\nexcept ImportError:\n    pass\n'):
            with self.subTest(source=source):
                self.assertIs(imports_the_helper(source), True)
        for source in ('import actions\n', 'from util import python_versions\n', 'ACTIONS = "util/_actions.py"\n'):
            with self.subTest(source=source):
                self.assertIs(imports_the_helper(source), False)

    def test_as_a_package_module(self) -> None:
        """Imported as ``util.<script>`` from the root, as ``index_listed`` imports ``util.release_upload``."""
        found = self.imports('package')
        for path in RUNS:
            with self.subTest(script=path):
                name, file = found[path]
                self.assertEqual(name, 'util._actions')
                self.assertEqual((ROOT / file).resolve(), HELPER)

    def test_loaded_by_path(self) -> None:
        found = self.imports('path')
        for path in RUNS:
            with self.subTest(script=path):
                name, file = found[path]
                self.assertEqual(name, 'util._actions')
                self.assertEqual((ROOT / file).resolve(), HELPER)

    def test_run_as_the_steps_run_it(self) -> None:
        """``python util/<script>.py`` imports the helper beside it as ``_actions``, the first branch, and no
        ``util`` module: run from a copy of :file:`util/` whose helper holds :data:`PROBE`."""
        with tempfile.TemporaryDirectory(prefix='lorem-137-') as tmp:
            tree = pathlib.Path(tmp).resolve() / 'tree'
            # copyfile, not copy2: a file copied is writable whatever the checkout's mode, for PROBE to go in.
            shutil.copytree(ROOT / 'util', tree / 'util', ignore=shutil.ignore_patterns('__pycache__'),
                            copy_function=shutil.copyfile)
            helper = tree / 'util' / '_actions.py'
            with helper.open('a', encoding='utf-8') as file:
                file.write(PROBE)
            output = tree / 'output'
            for path, (args, extra) in RUNS.items():
                with self.subTest(script=path):
                    output.unlink(missing_ok=True)
                    env = child_environ(GITHUB_OUTPUT=str(output), GITHUB_STEP_SUMMARY=str(tree / 'summary'), **extra)
                    result = subprocess.run([sys.executable, '-B', path, *args], cwd=tree, env=env,  # nosec: B603
                                            capture_output=True, text=True, check=False, timeout=60)
                    self.assertEqual(result.returncode, 0, result.stderr[-2000:])
                    probed = [(name, pathlib.Path(file).resolve())
                              for name, file in re.findall(r'^probe: (\S+) (.+)$', result.stderr, re.M)]
                    self.assertEqual(probed, [('_actions', helper)])
                    self.assertEqual(re.findall(r'^probe-util: (.*)$', result.stderr, re.M), ['[]'])
                    if args == ['--help']:
                        # And past them, into main.
                        self.assertTrue(result.stdout.startswith('usage: '), result.stdout[:200])
                    if path == 'util/classify_changes.py':
                        self.assertEqual(output.read_text(encoding='utf-8'), 'code=true\ntest-only=false\n')


def sparse_checkouts_missing_the_helper(spec: Any) -> list[tuple[str, list[str]]]:
    """Each job of the workflow ``spec`` whose sparse checkout lists a script of :data:`RUNS` but not the helper."""
    found = []
    for job_id, job in (spec.get('jobs') or {}).items():
        for step in job.get('steps') or []:
            listed = str((step.get('with') or {}).get('sparse-checkout') or '').split()
            scripts = [path for path in listed if path in RUNS]
            if scripts and 'util/_actions.py' not in listed:
                found.append((job_id, scripts))
    return found


class TestTheStepsCheckItOut(unittest.TestCase):
    """A sparse checkout of a script that imports the helper holds the helper too, or the import fails."""

    @unittest.skipUnless(HAS_YAML, NO_YAML)
    def test_every_sparse_checkout_of_a_script_lists_the_helper(self) -> None:
        if not _workflows.WORKFLOWS.is_dir():
            self.skipTest('.github/ is not shipped in the source distribution')
        # Every file read before the first subTest, so a read that skips skips them all.
        specs = {path.name: _workflows.load(path.name) for path in sorted(_workflows.WORKFLOWS.glob('*.yml'))}
        checked = 0
        for name, spec in specs.items():
            with self.subTest(workflow=name):
                self.assertEqual(sparse_checkouts_missing_the_helper(spec), [])
                checked += sum('sparse-checkout' in (step.get('with') or {}) for job in spec['jobs'].values()
                               for step in job.get('steps') or [])
        self.assertGreater(checked, 0, 'no sparse checkout was found to check')

    def test_the_check_sees_a_missing_helper(self) -> None:
        def spec(*listed: str) -> Any:
            return {'jobs': {'j': {'steps': [{'with': {'sparse-checkout': ''.join(f'{p}\n' for p in listed)}}]}}}

        self.assertEqual(sparse_checkouts_missing_the_helper(spec('.github/python-versions.toml',
                                                                  'util/python_versions.py')),
                         [('j', ['util/python_versions.py'])])
        self.assertEqual(sparse_checkouts_missing_the_helper(spec('util/_actions.py', 'util/python_versions.py')), [])
        self.assertEqual(sparse_checkouts_missing_the_helper(spec('util/no_helper_here.py')), [])


if __name__ == '__main__':
    unittest.main()
