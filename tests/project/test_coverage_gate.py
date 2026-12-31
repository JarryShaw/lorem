# -*- coding: utf-8 -*-
"""#166: the coverage floor, and the gate that fails a pull request below its base.

Ported from DictDumper#150.

* :class:`TestTheConfiguredFloor`: :file:`.coveragerc`, which coverage reads, sets
  ``fail_under`` to :data:`FLOOR`, over every line and branch of :mod:`lorem` but
  :data:`EXCLUDED`'s, and no option but :data:`OPTIONS`.
* :class:`TestTheFloor`: :file:`util/coverage_report.py` still writes the summary
  the comment renders when a total is under the coverage configuration's
  ``fail_under``, then fails.
* :class:`TestTheBaseGate`: ``coverage_report.py --base`` measures a scratch base
  checkout as the coverage leg measures the head, and compares ``TOTAL`` with it.
* :class:`TestTheGateInTheWorkflow`: the ``coverage`` job runs it on its own pull
  request against the merge commit's first parent, with the leg's own command.

The script needs Python 3.7, and the two classes running it need coverage, which
only the coverage leg installs, so they skip elsewhere. The source distribution
ships neither :file:`.coveragerc` nor :file:`.github/`, so
:class:`TestTheConfiguredFloor` and :class:`TestTheGateInTheWorkflow` skip there,
the second without PyYAML too.

"""

#: Test tier (#172): drives util/coverage_report.py, which runs on latest alone.
__tier__ = 'LATEST'

import configparser
import importlib.util
import os
import pathlib
import shutil
import subprocess  # nosec B404
import sys
import tempfile
import unittest

from tests.project.test_ci_workflows import ROOT, needs_tree, needs_yaml, steps, workflow

SCRIPT = os.path.join(ROOT, 'util', 'coverage_report.py')
#: ``fail_under``: lorem/ measured 100.00% on CPython 3.11 and 3.15 (#166).
FLOOR = 100
#: ``exclude_lines``: a broader pattern would keep the total while measuring less.
EXCLUDED = ['if self.debug:', 'pragma: no cover', 'raise NotImplementedError', 'if __name__ == .__main__.:']
#: Every option by section: another, such as ``exclude_also`` or ``skip_covered``, could measure or show less.
OPTIONS = {'run': ['branch', 'source'], 'report': ['exclude_lines', 'fail_under', 'ignore_errors', 'omit']}
#: The commit the coverage leg measured, and its base's, reversed.
SHA = '1234567890abcdef1234567890abcdef12345678'
BASE_SHA = SHA[::-1]
#: A scratch package, measured as the coverage leg measures lorem, and a run of it that takes one branch of ``pick``.
PACKAGE = {
    '.coveragerc': '[run]\nbranch = True\nsource = lorem\n',
    'lorem/__init__.py': 'from lorem.mod import pick\n',
    'lorem/mod.py': 'def pick(flag):\n    if flag:\n        return 1\n    return 2\n',
    'run.py': 'import lorem\n\nlorem.pick(True)\n',
}
#: A scratch base: :data:`PACKAGE`'s, with a floor of its own, under a test that takes the same branch.
BASE = {
    '.coveragerc': PACKAGE['.coveragerc'] + '[report]\nfail_under = 100\n',
    'lorem/__init__.py': PACKAGE['lorem/__init__.py'],
    'lorem/mod.py': PACKAGE['lorem/mod.py'],
    'tests/__init__.py': '',
    'tests/test_mod.py': ('import unittest\n\nimport lorem\n\n\nclass TestPick(unittest.TestCase):\n'
                          '    def test_pick(self):\n        self.assertEqual(lorem.pick(True), 1)\n'),
}
#: :data:`BASE`'s total, and :data:`PACKAGE`'s: 4 of 5 statements and 1 of 2 branches.
BASE_TOTAL = '71.43'


def script():
    """:file:`util/coverage_report.py`, loaded by path from the repository root."""
    spec = importlib.util.spec_from_file_location('coverage_report_166', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestTheConfiguredFloor(unittest.TestCase):
    """:file:`.coveragerc`, the configuration coverage reads first."""

    def test_the_coveragerc_sets_the_floor(self):
        path = os.path.join(ROOT, '.coveragerc')
        if not os.path.isfile(path):
            if os.path.isfile(os.path.join(ROOT, 'PKG-INFO')):
                self.skipTest('.coveragerc is not shipped in the source distribution')
            self.fail('.coveragerc is missing')
        config = configparser.ConfigParser(interpolation=None)
        with open(path, encoding='utf-8') as file:
            config.read_file(file)
        self.assertEqual(config.getint('report', 'fail_under'), FLOOR)
        self.assertIs(config.getboolean('run', 'branch'), True)
        self.assertEqual(config.get('run', 'source'), 'lorem')
        self.assertEqual(config.get('report', 'exclude_lines').strip().splitlines(), EXCLUDED)
        self.assertEqual(config.get('report', 'omit').split(), ['.venv/*'])
        self.assertEqual({section: sorted(config[section]) for section in config.sections()}, OPTIONS)


@unittest.skipIf(sys.version_info < (3, 7), 'util/coverage_report.py needs Python 3.7')
@unittest.skipIf(importlib.util.find_spec('coverage') is None, 'the script runs coverage, which is not installed')
class _Scratch(unittest.TestCase):
    """A scratch directory, and the script run in it with a job's environment."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='lorem-166-')
        self.addCleanup(tmp.cleanup)
        self.work = pathlib.Path(tmp.name)
        self.page = self.work / 'step-summary.md'
        self.outputs = self.work / 'outputs'
        self.page.write_text('', encoding='utf-8')
        self.outputs.write_text('', encoding='utf-8')
        self.env = {'PATH': os.environ.get('PATH', ''), 'GITHUB_STEP_SUMMARY': str(self.page),
                    'GITHUB_OUTPUT': str(self.outputs), 'PYTHON': '3.15', 'SHA': SHA, 'BASE_SHA': BASE_SHA,
                    'LC_ALL': 'C'}

    def write(self, files, into):
        for path, text in files.items():
            (into / path).parent.mkdir(parents=True, exist_ok=True)
            (into / path).write_text(text, encoding='utf-8')

    def run_script(self, *argv, **env):
        done = subprocess.run([sys.executable, '-B', SCRIPT] + list(argv), cwd=str(self.work),  # nosec B603
                              env=dict(self.env, **env), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              universal_newlines=True, timeout=120)
        return done.returncode, done.stdout


class TestTheFloor(_Scratch):
    """``fail_under``, as coverage and the ``Report coverage`` step apply it."""

    def report(self, fail_under):
        """The ``coverage`` job's report on :data:`PACKAGE`, measured below 100, under ``fail_under``."""
        files = dict(PACKAGE)
        files['.coveragerc'] += '[report]\nfail_under = {}\n'.format(fail_under)
        self.write(files, self.work)
        part = self.work / 'coverage-data'
        part.mkdir()
        measured = subprocess.run([sys.executable, '-m', 'coverage', 'run', '--parallel-mode', 'run.py'],  # nosec
                                  cwd=str(self.work), env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  universal_newlines=True, timeout=60)
        self.assertEqual(measured.returncode, 0, measured.stdout)
        for path in self.work.glob('.coverage.*'):
            shutil.move(str(path), str(part / path.name))
        (part / 'coverage-tests-outcome').write_text('success\n', encoding='utf-8')
        return self.run_script('coverage-data')

    def total(self):
        lines = self.outputs.read_text(encoding='utf-8').splitlines()
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith('total='), lines)
        return lines[0].partition('=')[2]

    def test_a_total_under_the_floor_is_reported_then_fails(self):
        status, output = self.report(100)
        self.assertEqual(status, 2, output)
        total = self.total()
        self.assertEqual(total, BASE_TOTAL)
        # What the comment and the HTML artifact need is still written.
        self.assertTrue((self.work / 'coverage-comment' / 'coverage-summary.json').is_file())
        self.assertTrue((self.work / 'coverage-html' / 'index.html').is_file())
        # An annotation escapes `%` as `%25`.
        self.assertIn("::error::Coverage {}%25 is below the coverage configuration's fail_under.".format(total), output)
        page = self.page.read_text(encoding='utf-8')
        self.assertIn('**Coverage: {}%**'.format(total), page)
        self.assertIn("\n\n**Coverage below the floor:** {}% is under the coverage configuration's `fail_under`.\n"
                      .format(total), page)

    def test_a_total_at_the_floor_passes(self):
        status, output = self.report(50)
        self.assertEqual(status, 0, output)
        self.assertEqual(self.total(), BASE_TOTAL)
        self.assertNotIn('::error', output)
        self.assertNotIn('below the floor', self.page.read_text(encoding='utf-8'))


class TestTheBaseGate(_Scratch):
    """``coverage_report.py --base``, on a scratch base checkout."""

    def setUp(self):
        super().setUp()
        self.base = self.work / 'base'
        self.write(BASE, self.base)

    def compare(self, total):
        return self.run_script('--base', str(self.base), TOTAL=total)

    def test_a_total_at_or_above_the_base_passes(self):
        for total in (BASE_TOTAL, '80.00', '100.00'):
            with self.subTest(total=total):
                status, output = self.compare(total)
                self.assertEqual(status, 0, output)
                self.assertNotIn('::error', output)
                self.assertNotIn('::warning', output)
                # The base's own floor is not the gate's to apply.
                self.assertIn("**No coverage drop:** {}% against the base's {}% (`{}`).".format(
                    total, BASE_TOTAL, BASE_SHA[:9]), self.page.read_text(encoding='utf-8'))

    def test_a_total_below_the_base_fails(self):
        status, output = self.compare('71.42')
        self.assertEqual(status, 1, output)
        self.assertIn("::error::Coverage 71.42%25 is below the base's {}%25 ({}).".format(BASE_TOTAL, BASE_SHA[:9]),
                      output)
        self.assertIn("**Coverage dropped:** 71.42%, below the base's {}% (`{}`).".format(BASE_TOTAL, BASE_SHA[:9]),
                      self.page.read_text(encoding='utf-8'))

    def test_a_base_that_rounds_down_is_compared_rounded(self):
        # 5 of 5 statements and 1 of 2 branches: 6/7 is 85.714...%, which rounds down.
        self.write({'lorem/mod.py': 'def pick(flag):\n    if flag:\n        pass\n    return 1\n'}, self.base)
        status, output = self.compare('85.71')
        self.assertEqual(status, 0, output)
        self.assertNotIn('::error', output)
        self.assertIn("**No coverage drop:** 85.71% against the base's 85.71% (`{}`).".format(BASE_SHA[:9]),
                      self.page.read_text(encoding='utf-8'))

    def test_a_base_whose_tests_fail_is_compared_as_partial(self):
        self.write({'tests/test_broken.py': ('import unittest\n\n\nclass TestBroken(unittest.TestCase):\n'
                                             '    def test_broken(self):\n        raise AssertionError\n')},
                   self.base)
        status, output = self.compare(BASE_TOTAL)
        self.assertEqual(status, 0, output)
        self.assertIn('::warning::The base, {}, failed its tests, so its total is partial.'.format(BASE_SHA[:9]),
                      output)
        self.assertIn(', partial as its tests failed).', self.page.read_text(encoding='utf-8'))
        self.assertEqual(self.compare('70.00')[0], 1)

    def test_no_total_for_either_side_fails_closed(self):
        # The base's tests import nothing of lorem, so nothing is measured.
        os.remove(str(self.base / 'tests' / 'test_mod.py'))
        self.write({'tests/test_other.py': ('import unittest\n\n\nclass TestOther(unittest.TestCase):\n'
                                            '    def test_other(self):\n        pass\n')}, self.base)
        status, output = self.compare('100.00')
        self.assertEqual(status, 1, output)
        self.assertIn('::error::Coverage not compared with the base: nothing of the base, {}, was measured.'.format(
            BASE_SHA[:9]), output)
        self.assertIn('**Coverage not compared with the base:** nothing of the base, {}, was measured.'.format(
            BASE_SHA[:9]), self.page.read_text(encoding='utf-8'))
        # coverage cannot read the base's configuration, so writes no data.
        self.write({'.coveragerc': 'not [ini\n'}, self.base)
        status, output = self.compare('100.00')
        self.assertEqual(status, 1, output)
        self.assertIn('::error::Coverage not compared with the base: `coverage combine` exited 1 on the base, '
                      '{}.'.format(BASE_SHA[:9]), output)
        for total in ('', 'n/a'):
            with self.subTest(total=total):
                status, output = self.compare(total)
                self.assertEqual(status, 1, output)
                self.assertIn('::error::Coverage not compared with the base: TOTAL is {!r}'.format(total), output)

    def test_a_base_without_the_tests_passes_with_a_notice(self):
        """A base without :file:`tests/` predates the suite's layout, as 1.3.0.post3 does."""
        shutil.rmtree(str(self.base / 'tests'))
        why = 'the base, {}, has no tests/ to run, so it has no total to drop from'.format(BASE_SHA[:9])
        status, output = self.compare('0.00')
        self.assertEqual(status, 0, output)
        self.assertIn('::notice::Coverage not compared with the base: {}.'.format(why), output)
        self.assertNotIn('::error', output)
        self.assertNotIn('::group::', output)  # the base's tests never ran
        self.assertEqual(self.page.read_text(encoding='utf-8').strip(),
                         '**Coverage not compared with the base:** {}.'.format(why))
        # Without a total of its own, the pull request fails closed.
        status, output = self.compare('')
        self.assertEqual(status, 1, output)
        self.assertIn("::error::Coverage not compared with the base: TOTAL is ''", output)

    def test_it_takes_either_a_part_or_a_base(self):
        for argv in ((), ('coverage-data', '--base', str(self.base))):
            with self.subTest(argv=argv):
                status, output = self.run_script(*argv)
                self.assertEqual(status, 2, output)
                self.assertIn('give either PART or --base', output)


@needs_tree
@needs_yaml
class TestTheGateInTheWorkflow(unittest.TestCase):
    """The ``coverage`` job's ``Compare with the base`` step."""

    def setUp(self):
        self.jobs = workflow('unit-tests.yml')['jobs']
        self.steps = steps(self.jobs['coverage'])
        self.names = [step.get('name') for step in self.steps]

    def test_the_checkout_fetches_the_merge_commits_parent(self):
        self.assertEqual(self.steps[0]['with'], {'fetch-depth': 2, 'persist-credentials': False})

    def test_it_compares_the_reported_total_on_its_own_pull_request(self):
        report = self.steps[self.names.index('Report coverage')]
        self.assertEqual((report['id'], report['run']), ('report', 'python util/coverage_report.py "$DATA"'))
        step = self.steps[self.names.index('Compare with the base')]
        self.assertGreater(self.steps.index(step), self.steps.index(report))
        self.assertEqual(step['if'], "${{ !cancelled() && steps.report.outputs.total != '' && "
                                     "github.event_name == 'pull_request' && github.workflow == 'Unit Tests' }}")
        self.assertEqual(step['env'], {'TOTAL': '${{ steps.report.outputs.total }}'})
        self.assertEqual(step['run'].splitlines(), [
            'base=$(git rev-parse HEAD^1)',
            'git worktree add --detach "$RUNNER_TEMP/base" "$base"',
            'BASE_SHA="$base" python util/cap_file_size.py python util/coverage_report.py --base "$RUNNER_TEMP/base"',
        ])

    @unittest.skipIf(sys.version_info < (3, 7), 'util/coverage_report.py needs Python 3.7')
    def test_the_base_is_measured_as_the_coverage_leg_measures_the_head(self):
        run = next(step['run'] for step in steps(self.jobs['test']) if step.get('id') == 'tests')
        module = script()
        self.assertIn('python -m coverage run --parallel-mode ' + ' '.join(module.TESTS) + '\n', run)
        self.assertEqual(module.BASE_COMMANDS[0], ('run', '--parallel-mode') + module.TESTS)


if __name__ == '__main__':
    unittest.main()
