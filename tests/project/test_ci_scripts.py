# -*- coding: utf-8 -*-
"""The util/ scripts the workflows of #137 run, on what each one decides.

util/_actions.py and util/leg_summary.py run on a KTLO leg's own interpreter, so
their tests run on every leg; each other script's skip below the oldest supported
CPython, whose grammar it keeps to (#182). A tree that ships no util/ skips them all.

"""

#: Test tier (#172): util/_actions.py and util/leg_summary.py run on each KTLO leg's own interpreter.
__tier__ = 'ALL'

import contextlib
import importlib.util
import io
import json
import os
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
