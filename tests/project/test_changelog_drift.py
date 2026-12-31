# -*- coding: utf-8 -*-
"""#166: Unit Tests' ``changelog`` job fails when :file:`CHANGELOG.md` has drifted.

Ported from DictDumper#194. ``Changelog drift`` runs ``util/changelog_md.py
--check`` as a job of its own, so a drifted :file:`CHANGELOG.md` shows as its own
red check and gates through ``required-checks``:

* :class:`TestTheJob`: it runs once, on ``latest``, on every path but
  ``gate-only``, installs nothing, and ``required-checks`` needs it. Under
  ``gate-only``, ``gate``'s full suite makes the same comparison.
* :class:`TestTheStep`: its check, as ``bash -e`` runs it from a checkout holding
  the script and a changelog, passes while :file:`CHANGELOG.md` is in step, and
  fails, naming the drift and writing nothing, once the file is edited or missing.

The source distribution does not ship :file:`.github/`, so these skip there, as
they do without PyYAML.

"""

import os
import pathlib
import shlex
import shutil
import subprocess  # nosec B404
import sys
import tempfile
import unittest

from tests._bash import bash_argv
from tests.project import test_changelog_md as changelog_tests
from tests.project.test_ci_workflows import BASH, needs_tree, needs_yaml, steps, workflow

WORKFLOW = 'unit-tests.yml'
JOB = 'changelog'
#: The job's one step after setup-python.
STEP = 'Check CHANGELOG.md is in step with its source entry'
#: The annotation the step writes on drift.
ERROR = '::error title=CHANGELOG.md has drifted::'


@needs_tree
@needs_yaml
class TestTheJob(unittest.TestCase):
    """Where ``changelog`` runs, and what it gates."""

    def setUp(self):
        self.jobs = workflow(WORKFLOW)['jobs']
        self.job = self.jobs[JOB]

    def test_it_is_named_for_its_check(self):
        self.assertEqual(self.job['name'], 'Changelog drift')

    def test_it_runs_on_every_path_but_gate_only_and_gates(self):
        self.assertEqual(self.job['if'], '${{ inputs.gate-only != true }}')
        self.assertNotIn('needs', self.job)
        self.assertIn(JOB, self.jobs['required-checks']['needs'])

    def test_it_runs_once_on_latest_and_installs_nothing(self):
        self.assertNotIn('strategy', self.job)
        entries = steps(self.job)
        [setup] = [entry for entry in entries if str(entry.get('uses', '')).startswith('actions/setup-python@')]
        self.assertEqual(setup['with'], {'python-version': '${{ steps.python-versions.outputs.latest }}'})
        self.assertEqual([entry.get('name') for entry in entries[entries.index(setup) + 1:]], [STEP])
        for entry in entries:
            with self.subTest(step=entry.get('name', entry.get('uses'))):
                self.assertNotIn('pip', entry.get('run', ''))

    def test_under_gate_only_the_full_suite_checks_the_same(self):
        """``gate`` runs :file:`tests/project` too, whose repository test makes the same comparison."""
        run = steps(self.jobs['gate'])[-1]['run']
        self.assertEqual(shlex.split(run)[:8], ['python', 'util/cap_file_size.py', 'python', '-m', 'unittest',
                                                'discover', '-s', 'tests'])
        self.assertTrue(callable(getattr(changelog_tests.RepositoryStateTests,
                                         'test_the_committed_changelog_is_in_step_with_the_newest_entry', None)))


@needs_tree
@needs_yaml
@unittest.skipIf(os.name == 'nt' or BASH is None, 'needs bash and a POSIX shell')
class TestTheStep(unittest.TestCase):
    """The check step, as ``bash -e`` runs it from a checkout, with ``python`` this interpreter."""

    def setUp(self):
        [self.step] = [entry for entry in steps(workflow(WORKFLOW)['jobs'][JOB]) if entry.get('name') == STEP]
        tmp = tempfile.TemporaryDirectory(prefix='lorem-166-')
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        (self.root / 'bin').mkdir()
        launcher = self.root / 'bin' / 'python'
        launcher.write_text('#!/bin/sh\nexec {} -B "$@"\n'.format(shlex.quote(sys.executable)), encoding='utf-8')
        launcher.chmod(0o755)

        # The script, a changelog of one entry, and CHANGELOG.md as the script generates it.
        self.checkout = self.root / 'checkout'
        (self.checkout / 'util').mkdir(parents=True)
        shutil.copy(str(changelog_tests.SCRIPT), str(self.checkout / 'util'))
        source = self.checkout / 'docs' / 'source'
        (source / 'changelog').mkdir(parents=True)
        (source / 'changelog.rst').write_text(changelog_tests.INDEX.format(version='9.9.9'), encoding='utf-8')
        (source / 'changelog' / '9.9.9.rst').write_text(changelog_tests.ENTRY, encoding='utf-8')
        subprocess.run([sys.executable, '-B', 'util/changelog_md.py'], cwd=str(self.checkout),  # nosec B603
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=60)
        self.output = self.checkout / 'CHANGELOG.md'
        self.generated = self.output.read_text(encoding='utf-8')

    def run_step(self):
        """The step's exit status and output."""
        script = self.root / 'step.sh'
        script.write_text(self.step['run'], encoding='utf-8')
        env = {'PATH': '{}{}{}'.format(self.root / 'bin', os.pathsep, os.environ.get('PATH', '')), 'LC_ALL': 'C'}
        # As a runner's `shell: bash` step runs it, with no startup files.
        done = subprocess.run(bash_argv('-e', str(script), executable=BASH),  # nosec B603
                              cwd=str(self.checkout), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              universal_newlines=True, timeout=60)
        return done.returncode, done.stdout

    def test_an_in_step_file_passes(self):
        status, output = self.run_step()
        self.assertEqual(status, 0, output)
        self.assertIn('is in step with', output)
        self.assertNotIn('::error', output)

    def test_an_edited_file_fails_with_the_diff_and_is_left_as_it_was(self):
        drifted = self.generated.replace('across lines', 'across lineS', 1)
        self.assertNotEqual(drifted, self.generated)
        self.output.write_text(drifted, encoding='utf-8')

        status, output = self.run_step()

        self.assertEqual(status, 1, output)
        self.assertIn(ERROR, output)
        self.assertIn('-- **Fixed** -- `word()` keeps `count` across lineS.', output)
        self.assertIn('+- **Fixed** -- `word()` keeps `count` across lines.', output)
        self.assertEqual(self.output.read_text(encoding='utf-8'), drifted)

    def test_a_missing_file_fails(self):
        self.output.unlink()

        status, output = self.run_step()

        self.assertEqual(status, 1, output)
        self.assertIn(ERROR, output)
        self.assertFalse(self.output.exists())


if __name__ == '__main__':
    unittest.main()
