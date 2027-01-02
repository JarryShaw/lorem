# -*- coding: utf-8 -*-
"""The util/ scripts the workflows of #137 run, on what each one decides.

util/_actions.py, util/leg_summary.py and util/python_floor.py run on a KTLO leg's
own interpreter, so their tests run on every leg; each other script's skip below the
oldest supported CPython, whose grammar it keeps to (#182). A tree that ships no
util/ skips them all.

"""

#: Test tier (#172): util/_actions.py, util/leg_summary.py and util/python_floor.py run on each KTLO leg's own
#: interpreter.
__tier__ = 'ALL'

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from tests._util_floors import SUPPORTED_FLOOR

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UTIL = os.path.join(ROOT, 'util')
TEMPLATE = os.path.join(ROOT, '.github', 'PULL_REQUEST_TEMPLATE.md')


def load(name):
    """The script :file:`util/<name>.py`, loaded by path."""
    spec = importlib.util.spec_from_file_location(name, os.path.join(UTIL, name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def needs(name, version=(3,)):
    """Skip :file:`util/<name>.py`'s tests where the tree ships no util/, or this Python is older than ``version``."""
    if not os.path.isdir(UTIL):
        return unittest.skip(f'this tree ships no util/, so no util/{name}.py')
    return unittest.skipUnless(sys.version_info >= version, 'util/{}.py keeps to Python {}'.format(
        name, '.'.join(map(str, version))))


@needs('_actions')
class ActionsTest(unittest.TestCase):
    """util/_actions.py: GitHub's escaping, and the multiline output form."""

    def setUp(self):
        self.actions = load('_actions')

    def test_annotation(self):
        self.assertEqual(self.actions.annotation('warning', '50%\nmore', title='a, b: c'),
                         '::warning title=a%2C b%3A c::50%25%0Amore')

    def test_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'output')
            environ = {'GITHUB_OUTPUT': path}
            self.assertTrue(self.actions.set_output('one', 'line', environ=environ))
            self.assertTrue(self.actions.set_output('two', 'a\nb', environ=environ))
            self.assertFalse(self.actions.set_output('three', 'x', required=False, environ={}))
            with open(path, encoding='utf-8') as file:
                lines = file.read().splitlines()
        self.assertEqual(lines[0], 'one=line')
        self.assertTrue(lines[1].startswith('two<<EOF_'))
        self.assertEqual(lines[2:], ['a', 'b', lines[1][len('two<<'):]])


@needs('leg_summary')
class LegSummaryTest(unittest.TestCase):
    """util/leg_summary.py: one warning per failed step, a retried step's first attempt left out."""

    def run_summary(self, steps):
        with tempfile.TemporaryDirectory() as tmp:
            page = os.path.join(tmp, 'summary.md')
            environ = {'LEG': 'Python 3.5 (KTLO, non-blocking)', 'STEPS': json.dumps(steps),
                       'GITHUB_STEP_SUMMARY': page}
            out = io.StringIO()
            with mock.patch.dict(os.environ, environ), contextlib.redirect_stdout(out):
                status = load('leg_summary').main(['ktlo'])
            with open(page, 'a+', encoding='utf-8') as file:
                file.seek(0)
                written = file.read()
        return status, out.getvalue(), written

    def test_failures(self):
        steps = json.loads('{"checkout": {"outcome": "failure"}, "checkout-retry": {"outcome": "success"},'
                           ' "setup": {"outcome": "success"}, "tests": {"outcome": "failure"}}')
        status, out, written = self.run_summary(steps)
        self.assertEqual(status, 0)
        self.assertEqual(out, '::warning title=tests failed on Python 3.5 (KTLO%2C non-blocking)::KTLO legs never '
                              "block (#132), so this job still succeeds; see the tests step's log.\n")
        self.assertEqual(written, '- Python 3.5 (KTLO, non-blocking): step `tests` failed; non-blocking, so this '
                                  'job still succeeds.\n')

    def test_none_failed(self):
        status, out, written = self.run_summary({'tests': {'outcome': 'success'}})
        self.assertEqual((status, out, written), (0, 'Python 3.5 (KTLO, non-blocking): no step failed.\n', ''))


#: Floors of ``>=3.12`` after a string holding an escaped or a closing quote, or a quoted key holding a dot, and one
#: under a literal key: each reads as :mod:`tomllib` reads it.
QUOTED = ('[project]\ndescription = "a \\"[\\" b"\nrequires-python = ">=3.12"\n',
          '[project]\ndescription = """a \\""" [ b"""\nrequires-python = ">=3.12"\n',
          '[project]\ndescription = """a "quoted""""\nrequires-python = ">=3.12"\n',
          '[project]\n"a.b" = 1\nrequires-python = ">=3.12"\n', "[project]\n'requires-python' = '>=3.12'\n")


@needs('python_floor')
class PythonFloorTest(unittest.TestCase):
    """util/python_floor.py (#225): a leg below the tree's ``requires-python`` is named and skipped, and a floor it
    cannot read fails open."""

    LEG = 'Python 3.7 (KTLO, non-blocking)'

    def setUp(self):
        self.floor = load('python_floor')

    def run_floor(self, pyproject, *argv):
        """``main``'s status, what it prints, its ``below`` output, and its summary and the job's copy of it; a
        ``pyproject`` of :class:`bytes` is written as it is."""
        with tempfile.TemporaryDirectory() as tmp:
            paths = {name: os.path.join(tmp, name) for name in ('pyproject.toml', 'output', 'summary', 'copy')}
            if isinstance(pyproject, bytes):
                with open(paths['pyproject.toml'], 'wb') as file:
                    file.write(pyproject)
            elif pyproject is not None:
                with open(paths['pyproject.toml'], 'w', encoding='utf-8') as file:
                    file.write(pyproject)
            environ = {'LEG': self.LEG, 'GITHUB_OUTPUT': paths['output'], 'GITHUB_STEP_SUMMARY': paths['summary'],
                       'JOB_SUMMARY_COPY': paths['copy']}
            out = io.StringIO()
            with mock.patch.dict(os.environ, environ), contextlib.redirect_stdout(out):
                status = self.floor.main(['--pyproject', paths['pyproject.toml']] + list(argv))
            written = []
            for name in ('output', 'summary', 'copy'):
                with open(paths[name], 'a+', encoding='utf-8') as file:
                    file.seek(0)
                    written.append(file.read())
        return (status, out.getvalue().replace(paths['pyproject.toml'], 'PATH')) + tuple(written)

    def test_below_at_and_above_the_floor(self):
        below = self.floor.below_floor
        for spec, version, expected in (
                ('>=3.7', '3.6.15', True), ('>=3.7', '3.7.0', False), ('>=3.7', '3.15.3', False),
                ('>=3.11', '3.10.16', True), ('>=3.11', '3.11', False), ('>= 3.11', '3.12.1', False),
                # A minor-only leg, as conda-test passes ``matrix.python-version``, is its ``.0``.
                ('>=3.11.1', '3.11', True),
                # A pre-release or a ``-dev`` leg is its release's, as pip reads ``sys.version_info[:3]``.
                ('>=3.11', '3.11.0b2', False), ('>=3.11', '3.10-dev', True),
                ('>=3.7,<4', '4.0.0', True), ('>=3.7, !=3.9.*', '3.9.18', True), ('>=3.7, !=3.9.*', '3.10.0', False),
                ('~=3.7', '3.15.0', False), ('~=3.7', '4.0', True), ('~=3.7.1', '3.8.0', True),
                ('==3.*', '3.5.10', False), ('==3.10.*', '3.11.0', True), ('>3.10', '3.10.0', True),
                ('<=3.10', '3.10.16', True), ('==3.10', '3.10.0', False), (None, '2.7.18', False)):
            with self.subTest(spec=spec, version=version):
                self.assertIs(below(spec, version), expected)

    def test_the_floor_is_read_from_the_project_table(self):
        read = self.floor.requires_python
        with open(os.path.join(ROOT, 'pyproject.toml'), encoding='utf-8') as file:
            self.assertEqual(read(file.read()), '>=3.7')
        for text, expected in (
                ('[project]\nrequires-python = " >=3.11 "\n', '>=3.11'),
                ('project.requires-python = ">=3.9"\n', '>=3.9'),
                ('[ project ]\n"requires-python" = \'>=3.8\'  # a comment\n', '>=3.8'),
                ('[project]\nrequires-python = "\\u003e=3.10"\n', '>=3.10'),
                ('[tool.a]\nx = """\n[project]\nrequires-python = ">=99"\n"""\n[project]\nrequires-python = ">=3.6"\n',
                 '>=3.6'),
                ('[project]\nclassifiers = [\n  "a [b]",  # ]\n  "c",\n]\nrequires-python = ">=3.5"\n'
                 '[project.urls]\nrequires-python = "x"\n', '>=3.5'),
                ('[[tool.y]]\nrequires-python = ">=99"\n[project]\nname = "n"\n', None),
                ('[tool.x]\nrequires-python = ">=3.11"\n', None),
                ('[project]\nname = "lorem"\n', None), ('[project]\nrequires-python = ""\n', None),
                ('[project]\nrequires-python = 3\n', None), ('', None)) + tuple((text, '>=3.12') for text in QUOTED):
            with self.subTest(text=text):
                self.assertEqual(read(text), expected)

    def test_an_odd_floor_is_unreadable(self):
        for text in ('[project]\nrequires-python = """>=3.11"""\n', 'project = { requires-python = ">=3.11" }\n',
                     '[project]\nrequires-python = ">=3.7"\nrequires-python = ">=3.8"\n',
                     '[project]\nrequires-python = ">=3.7\n', '[project]\nx = [1,\n', '[project\n',
                     '[project]\nrequires-python = ">=3.7" ">=3.8"\n', '[project]\nrequires-python\n'):
            with self.subTest(text=text), self.assertRaises(self.floor.Unreadable):
                self.floor.requires_python(text)
        for spec in ('banana', '=>3.11', '>=3.7.*', '~=3', '===3.11', '>=3.11a1', '>=3.7,,<4 x'):
            with self.subTest(spec=spec), self.assertRaises(self.floor.Unreadable):
                self.floor.below_floor(spec, '3.10.0')
        for version in ('pypy3.10', '3.x', ''):
            with self.subTest(version=version), self.assertRaises(self.floor.Unreadable):
                self.floor.below_floor('>=3.11', version)

    def test_a_leg_below_the_floor_is_named_and_skipped(self):
        status, out, output, summary, copy = self.run_floor('[project]\nrequires-python = ">=3.11"\n',
                                                            '--python-version', '3.7.16')
        self.assertEqual((status, output), (0, 'below=true\n'))
        self.assertEqual(out, "::notice title=Python 3.7 (KTLO%2C non-blocking) is below the tree's Python floor::"
                              'Python 3.7.16 is below requires-python ">=3.11" in the checked-out pyproject.toml, '
                              'so the leg skips its install and its tests (#225).\n')
        line = ('- Python 3.7 (KTLO, non-blocking): install and tests skipped, as Python 3.7.16 is below '
                'requires-python `>=3.11` (#225).\n')
        self.assertEqual((summary, copy), (line, line))

    def test_a_leg_at_or_above_the_floor_runs(self):
        for pyproject, version, printed in (
                ('[project]\nrequires-python = ">=3.11"\n', '3.11.0', "Python 3.11.0 meets requires-python '>=3.11'."),
                ('[project]\nrequires-python = ">=3.7"\n', '3.15.3', "Python 3.15.3 meets requires-python '>=3.7'."),
                ('[project]\nname = "lorem"\n', '3.5.10', 'the tree declares no requires-python.')):
            with self.subTest(pyproject=pyproject, version=version):
                self.assertEqual(self.run_floor(pyproject, '--python-version', version),
                                 (0, '{}: {}\n'.format(self.LEG, printed), 'below=false\n', '', ''))

    def test_a_floor_it_cannot_read_fails_open(self):
        title = "::warning title=Python 3.7 (KTLO%2C non-blocking)%3A the tree's Python floor could not be read::"
        for pyproject, argv, message in (
                (None, [], 'PATH could not be read: '),
                ('[project]\nrequires-python = """>=3.7"""\n', [], 'requires-python in PATH is a multi-line string'),
                ('[project]\nrequires-python = "banana"\n', [], "requires-python 'banana' is not a version specifier"),
                ('[project]\nrequires-python = ">=3.7"\n', ['--python-version', '3.x'],
                 "Python '3.x' is not a version"),
                (b'[project]\nname = "caf\xe9"\nrequires-python = ">=3.7"\n', [], 'PATH could not be read: ')):
            with self.subTest(pyproject=pyproject, argv=argv):
                status, out, output, summary, copy = self.run_floor(pyproject, *argv)
                self.assertEqual((status, output, summary, copy), (0, 'below=false\n', '', ''))
                self.assertTrue(out.startswith(title + message), out)
                self.assertTrue(out.endswith('; the install runs as if the tree had no floor (#225).\n'), out)

    def test_it_runs_as_the_workflows_run_it(self):
        """``python util/python_floor.py`` from the root, on this interpreter, with no ``PYTHONPATH``: it finds
        util/_actions.py beside it, and reads the tree's own floor."""
        with tempfile.TemporaryDirectory() as tmp:
            output = os.path.join(tmp, 'output')
            environ = dict(os.environ, LEG='Python X', GITHUB_OUTPUT=output)
            for name in ('JOB_SUMMARY_COPY', 'PYTHONPATH', 'PYTHONHOME'):
                environ.pop(name, None)
            done = subprocess.run([sys.executable, os.path.join('util', 'python_floor.py')], cwd=ROOT,
                                  env=environ, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  universal_newlines=True, timeout=60)
            with open(output, encoding='utf-8') as file:
                written = file.read()
        self.assertEqual((done.returncode, written), (0, 'below=false\n'), done.stdout)
        self.assertEqual(done.stdout, "Python X: Python {} meets requires-python '>=3.7'.\n".format(
            '.'.join(map(str, sys.version_info[:3]))))


@needs('python_floor')
@unittest.skipUnless(importlib.util.find_spec('tomllib') and importlib.util.find_spec('packaging'),
                     'the cross-check reads with tomllib and packaging')
class PythonFloorParityTest(unittest.TestCase):
    """util/python_floor.py's reader and verdict agree with :mod:`tomllib` and ``packaging``, which it cannot
    import on the oldest matrix Python (#225)."""

    def test_the_verdict_is_packagings(self):
        from packaging.specifiers import SpecifierSet
        from packaging.version import Version
        below = load('python_floor').below_floor
        specs = ('>=3.7', '>=3.11', '>=3.8,<4', '~=3.7', '~=3.7.1', '==3.*', '!=3.9.*', '>3.10', '<3.12', '<=3.10',
                 '==3.10', '!=3.10.0', '>=3.7,!=3.9.*,<3.14', '==3.10.*', '>3.10.0', '~=3.10.0', '>=3,', '==3.10.0.*',
                 '>=3.10.1')
        versions = ('3.5.10', '3.7.0', '3.9.1', '3.10.0', '3.10.16', '3.11.0', '3.15.0', '4.0.0', '3.10.0rc1', '3.10')
        for spec in specs:
            for version in versions:
                release = Version('.'.join(map(str, Version(version).release[:3])))
                with self.subTest(spec=spec, version=version):
                    self.assertIs(below(spec, version), not SpecifierSet(spec).contains(release, prereleases=True))

    def test_the_reader_is_tomllibs(self):
        import tomllib  # novm: the class skips where tomllib is missing, below 3.11
        read = load('python_floor').requires_python
        with open(os.path.join(ROOT, 'pyproject.toml'), encoding='utf-8') as file:
            texts = [file.read()]
        texts += ['[project]\nrequires-python = " >=3.11 "\n', 'project.requires-python = ">=3.9"\n',
                  "[project]\nx = '''it's'''\nrequires-python = '>=3.7'\n",
                  '[project]\r\nrequires-python = ">=3.10"\r\n', '[project]\nrequires-python = ">=3.7" # a "c"\n']
        texts += QUOTED
        for text in texts:
            spec = tomllib.loads(text).get('project', {}).get('requires-python')
            with self.subTest(text=text[:40]):
                self.assertEqual(read(text), spec.strip() or None)


@needs('classify_changes', SUPPORTED_FLOOR)
class ClassifyChangesTest(unittest.TestCase):
    """util/classify_changes.py: lorem/ is code, and tests/ is tests."""

    def test_kind(self):
        kind = load('classify_changes').kind
        found = {path: kind(path) for path in ('lorem/__init__.py', 'lorem/py.typed', 'tests/test_lorem.py',
                                               'tests/README.md', 'docs/source/index.rst', 'README.md',
                                               '.github/workflows/lint.yml', 'util/milestone.py', 'pyproject.toml')}
        self.assertEqual(found, {'lorem/__init__.py': 'code', 'lorem/py.typed': 'code', 'tests/test_lorem.py': 'test',
                                 'tests/README.md': 'test', 'docs/source/index.rst': 'docs', 'README.md': 'docs',
                                 '.github/workflows/lint.yml': 'code', 'util/milestone.py': 'code',
                                 'pyproject.toml': 'code'})


@needs('check_suite_report', SUPPORTED_FLOOR)
class CheckSuiteReportTest(unittest.TestCase):
    """util/check_suite_report.py: on a push, a KTLO leg's warning counts and a gating leg's does not."""

    def node(self, name, title):
        return {'name': name, 'conclusion': 'success',
                'annotations': {'nodes': [{'annotationLevel': 'WARNING', 'title': title}]}}

    def test_push(self):
        report = load('check_suite_report')
        ktlo = self.node('Compat Python 3.5 (KTLO)', 'Verify package failed on Python 3.5 (KTLO, non-blocking)')
        gating = self.node('Compat Python 3.12', 'setup-python cache warning')
        self.assertEqual(report.assess([gating], 'success', 'push').status, 'success')
        self.assertEqual(report.assess([gating, ktlo], 'success', 'push').status, 'warning')
        self.assertTrue(report.nonblocking('Python 3.8 (KTLO)', {}))
        self.assertFalse(report.nonblocking('Python 3.8', {'title': 'something else'}))


@needs('coverage_report', SUPPORTED_FLOOR)
class CoverageReportTest(unittest.TestCase):
    """util/coverage_report.py measures the suite the coverage leg runs."""

    def test_command(self):
        report = load('coverage_report')
        self.assertEqual(report.TESTS, ('-m', 'unittest', 'discover', '-s', 'tests', '-t', '.'))
        self.assertTrue(report.measures_coverage(ROOT) is os.path.isdir(os.path.join(ROOT, 'tests')))
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(report.measures_coverage(tmp))


@needs('sync_develop', SUPPORTED_FLOOR)
@unittest.skipUnless(os.path.isfile(TEMPLATE), 'the sdist ships no .github/')
class SyncDevelopTest(unittest.TestCase):
    """util/sync_develop.py fills in this repository's pull request template."""

    def test_body(self):
        body = load('sync_develop').body(3, 'a' * 40, '')
        self.assertIn('- [x] `chore`', body)
        self.assertIn("passes, and a test case covers the change -- not run here; this pull request's checks run it",
                      body)
        self.assertIn('if the change is user-visible: N/A — centralised', body)
        self.assertIn('Merges `main` at `aaaaaaaaa` into `develop`, which lacks 3 of its commits (#137).', body)


@needs('project_status', SUPPORTED_FLOOR)
class ProjectStatusTest(unittest.TestCase):
    """util/project_status.py targets the lorem board."""

    def test_board(self):
        status = load('project_status')
        self.assertEqual((status.OWNER, status.PROJECT_NUMBER), ('JarryShaw', 4))
        self.assertEqual(status.EXPECTED_PROJECT_ID, 'PVT_kwHOAO8M8c4Bxquo')
        self.assertEqual(status.MILESTONE_TITLE.fullmatch('lorem v1.4').groups(), ('1', '4'))


@needs('milestone', SUPPORTED_FLOOR)
class MilestoneTest(unittest.TestCase):
    """util/milestone.py names the milestone of a version's line, from lorem/__init__.py."""

    def test_title(self):
        milestone = load('milestone')
        self.assertEqual(milestone.milestone_title('1.4.0'), 'lorem v1.4')
        self.assertEqual(milestone.VERSION_FILE, os.path.join('lorem', '__init__.py'))
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, '__init__.py')
            with open(path, 'w', encoding='utf-8') as file:
                file.write("__version__ = '1.4.0'\n")
            self.assertEqual(milestone.read_version(path), '1.4.0')


if __name__ == '__main__':
    unittest.main()
