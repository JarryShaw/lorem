# -*- coding: utf-8 -*-
"""#166: Unit Tests' ``platforms`` job runs the suite on Windows and macOS.

Ported from DictDumper#434. The job is pinned: one leg a system on a literal
``os`` axis; ``latest`` from :file:`.github/python-versions.toml`; LF line endings
set before the checkout, as the Windows image's Git checks text out with CRLF,
which :file:`.gitattributes`' ``* text=auto`` leaves to it, and every ``run:`` in
bash, Windows' default being PowerShell; the suite as ``test`` runs it, on the
diffs ``test`` runs on; a cap on each step that can run long, under the job's,
since a job past its cap is cancelled, which ``continue-on-error`` is not
documented to contain; and no gate: ``required-checks`` does not need it, and the
job, not a step, continues on error, so Python Versions reads none of its labels.
Which of its lines run under the file-size cap is
:mod:`tests.project.test_file_size_caps`'s.

The source distribution does not ship :file:`.github/`, so these skip there, as
they do without PyYAML.

"""

#: Test tier (#172): reads the workflows and drives util/update_python_versions.py, a question about the tree.
__tier__ = 'LATEST'

import pathlib
import unittest

from tests.project.test_ci_python_versions import load, setups
from tests.project.test_ci_workflows import ROOT, TEST, needs_tree, needs_yaml, steps, workflow

WORKFLOW = 'unit-tests.yml'
JOB = 'platforms'
#: The steps that can run long, by name or action, each with a cap of its own.
LONG = ('actions/setup-python', 'Run unit tests')
#: The fewest minutes the job may keep beside the capped steps', for the other steps, as PyPCAPKit's
#: Windows leg keeps.
REST = 5


@needs_tree
@needs_yaml
class TestTheJob(unittest.TestCase):
    """The ``platforms`` job of :file:`.github/workflows/unit-tests.yml`."""

    def setUp(self):
        self.jobs = workflow(WORKFLOW)['jobs']
        self.job = self.jobs[JOB]
        self.steps = steps(self.job)

    def test_one_leg_a_system_on_latest(self):
        """setup-python caches nothing, as the job installs nothing."""
        self.assertEqual(self.job['name'], 'Python ${{ needs.python-versions.outputs.latest }} on ${{ matrix.system }}')
        self.assertEqual(self.job['runs-on'], '${{ matrix.os }}')
        self.assertEqual(self.job['strategy'], {'fail-fast': False, 'matrix': {
            'os': ['windows-latest', 'macos-latest'],
            'include': [{'os': 'windows-latest', 'system': 'Windows'}, {'os': 'macos-latest', 'system': 'macOS'}]}})
        self.assertEqual(self.job['needs'], ['changes', 'python-versions'])
        [setup] = setups(self.job)
        self.assertEqual(setup['with'], {'python-version': '${{ needs.python-versions.outputs.latest }}'})

    def test_python_versions_reads_none_of_its_labels(self):
        """A failing step there fails no run, so the weekly job holds no version to its builds; without
        ``continue-on-error``, it would install ``latest`` on an ``os`` axis, which the weekly job refuses to read."""
        upv = load('update_python_versions')
        mine = set(self.job['strategy']['matrix']['os'])
        workflows = upv.load_workflows(pathlib.Path(ROOT))
        labels = upv.workflow_labels(workflows)
        self.assertEqual(mine & {*labels['supported'], *labels['latest']}, set())
        del workflows[WORKFLOW]['jobs'][JOB]['continue-on-error']
        with self.assertRaisesRegex(ValueError, r"^unit-tests\.yml platforms installs latest on "
                                                r"'\$\{\{ matrix\.os \}\}', which this cannot read$"):
            upv.workflow_labels(workflows)

    def test_lf_line_endings_come_before_the_checkout(self):
        eol, checkout = self.steps[:2]
        self.assertEqual(eol['name'], 'Keep LF line endings')
        self.assertEqual(eol['run'].splitlines(), ['git config --global core.autocrlf false',
                                                   'git config --global core.eol lf'])
        self.assertTrue(checkout['uses'].startswith('actions/checkout@'), checkout)
        self.assertEqual(checkout['with'], {'persist-credentials': False})

    def test_every_run_is_bash(self):
        runs = [step for step in self.steps if 'run' in step]
        self.assertEqual([step['name'] for step in runs], ['Keep LF line endings', 'Run unit tests'])
        for step in runs:
            with self.subTest(step=step['name']):
                self.assertEqual(step.get('shell'), 'bash')

    def test_it_runs_the_unit_suite_where_test_does(self):
        """The whole suite, from the checkout with nothing installed, as ``test``'s ``latest`` leg runs it; under
        the file-size cap but on Windows, which has no ``RLIMIT_FSIZE``."""
        self.assertEqual(self.job['if'], self.jobs['test']['if'])
        tests = self.steps[-1]
        self.assertEqual(tests['name'], 'Run unit tests')
        self.assertEqual(tests['run'].splitlines(), ['if [ "$RUNNER_OS" = "Windows" ]; then', '  ' + TEST, 'else',
                                                     '  python util/cap_file_size.py ' + TEST, 'fi'])
        self.assertNotIn('env', tests)

    def test_a_hang_fails_a_step_before_the_job_is_cancelled(self):
        """A job past its cap is cancelled, which ``continue-on-error`` is not documented to contain, and a
        step past its own fails, which it does: so each step that can run long has a cap, and the caps leave at
        least :data:`REST` of the job's minutes."""
        caps = {step.get('name') or step['uses'].partition('@')[0]: step['timeout-minutes']
                for step in self.steps if 'timeout-minutes' in step}
        self.assertEqual(sorted(caps), sorted(LONG))
        for name, cap in caps.items():
            with self.subTest(step=name):
                self.assertIsInstance(cap, int)
                self.assertGreater(cap, 0, 'a cap of 0 caps nothing')
        self.assertLessEqual(sum(caps.values()) + REST, self.job['timeout-minutes'])

    def test_it_gates_nothing(self):
        """The job continues on error, so a red leg fails no run, which Pages waits on; no step does, so the
        leg's check run reads red."""
        self.assertNotIn(JOB, self.jobs['required-checks']['needs'])
        self.assertIs(self.job['continue-on-error'], True)
        for step in self.steps:
            with self.subTest(step=step.get('name') or step.get('uses')):
                self.assertNotIn('continue-on-error', step)


if __name__ == '__main__':
    unittest.main()
