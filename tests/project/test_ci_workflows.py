# -*- coding: utf-8 -*-
"""The workflows of #137: their pins, the test command, the gate, the KTLO legs, and the jobs holding a token.

The pins on the text need nothing installed; the rest read the workflows with PyYAML,
and ``Required checks passed``'s step runs under ``bash``. An sdist ships no
``.github/``, so every test here skips there.

"""

#: Test tier (#172): reads the workflows, a question about the tree.
__tier__ = 'LATEST'

import os
import re
import shutil
import subprocess
import tempfile
import unittest

from tests._bash import bash_argv
from tests._util_floors import UTIL_FLOOR, UTIL_FLOOR_SCRIPTS
# The readers, kept to Python 3.11 for the ALL modules, and re-exported for the modules importing them from here.
from tests._workflow_files import (ROOT, WORKFLOWS, names, needs_tree, needs_yaml, steps, text,
                                   workflow, yaml)
from tests.project.test_ci_python_versions import read_tiers

TEST = 'python -m unittest discover -s tests -t . -v'
COVERAGE = 'python -m coverage run --parallel-mode -m unittest discover -s tests -t .'
USES = re.compile(r'^\s*(?:-\s+)?uses:\s*(?P<ref>\S+)(?P<rest>.*)$')
PINNED = re.compile(r'^[\w.-]+/[\w./-]+@[0-9a-f]{40}$')
BASH = shutil.which('bash')
#: The jobs ``required-checks`` needs after ``changes``, each with the step variable its result is read into.
GATING = (('test', 'TEST'), ('coverage', 'COVERAGE'), ('project-tests', 'PROJECT_TESTS'), ('docs', 'DOCS'),
          ('sdist-tests', 'SDIST_TESTS'), ('installed-package', 'INSTALLED_PACKAGE'), ('changelog', 'CHANGELOG'))
#: Every job succeeded, on a code diff.
GREEN = dict([('CHANGES', 'success'), ('CODE', 'true'), ('TEST_ONLY', 'false')]
             + [(variable, 'success') for _, variable in GATING])
#: What continues on error in unit-tests.yml, by job and step name, or id where it has none:
#: ``python-versions``' first checkout attempt, whose retry fails the job where it fails too; the
#: KTLO job and each of its steps (#132); the best-effort steps copying ``coverage``'s job summary;
#: and ``platforms``. No job ``required-checks`` needs continues on error.
CONTINUING = (('python-versions', 'checkout'), ('test-ktlo', ''), ('test-ktlo', 'checkout'), ('test-ktlo', 'setup'),
              ('test-ktlo', 'Run unit tests'), ('test-ktlo', 'KTLO summary'), ('test-ktlo', 'Name the job summary'),
              ('test-ktlo', 'Upload the job summary'), ('coverage', 'Name the job summary'),
              ('coverage', 'Upload the job summary'), ('platforms', ''))


def runs(job):
    return '\n'.join(str(step.get('run', '')) for step in steps(job))


@needs_tree
class PinTest(unittest.TestCase):
    """Every action is pinned to a commit, with the release it is beside it."""

    def test_pinned(self):
        for name in names():
            for number, line in enumerate(text(name).splitlines(), 1):
                found = USES.match(line)
                if found is None or found.group('ref').startswith('./'):
                    continue
                where = '{}:{}'.format(name, number)
                self.assertRegex(found.group('ref'), PINNED, where)
                self.assertRegex(found.group('rest'), r'^ # v\d', where)


@needs_tree
@needs_yaml
class WorkflowTest(unittest.TestCase):
    """Every workflow parses, declares its token's scopes, and caps every job."""

    def test_parse(self):
        for name in names():
            spec = workflow(name)
            self.assertTrue({'name', 'on', 'jobs', 'permissions'} <= set(spec), name)
            for job_id, job in spec['jobs'].items():
                where = '{} {}'.format(name, job_id)
                if 'uses' in job:  # a called workflow caps its own jobs
                    continue
                self.assertIsInstance(job.get('timeout-minutes'), int, where)
                for step in steps(job):
                    if str(step.get('uses', '')).startswith('actions/checkout@'):
                        self.assertIs(step['with']['persist-credentials'], False, where)

    def test_workflow_run_names(self):
        known = {workflow(name)['name'] for name in names()}
        for name in names():
            listened = (workflow(name)['on'].get('workflow_run') or {}).get('workflows', [])
            self.assertLessEqual(set(listened), known, name)


@needs_tree
@needs_yaml
class UnitTestsTest(unittest.TestCase):
    """unit-tests.yml: the test command on every leg, and the tiers' jobs (#132)."""

    def setUp(self):
        self.jobs = workflow('unit-tests.yml')['jobs']

    def test_command(self):
        test = runs(self.jobs['test'])
        self.assertIn(TEST, test)
        self.assertIn(COVERAGE, test)
        for job_id in ('test-ktlo', 'platforms', 'gate'):
            self.assertIn(TEST, runs(self.jobs[job_id]), job_id)
        self.assertIn('python -m unittest discover -s tests/project -t . -v', runs(self.jobs['project-tests']))
        sdist = next(step for step in steps(self.jobs['sdist-tests'])
                     if step.get('run') == 'python util/cap_file_size.py ' + TEST)
        self.assertEqual(sdist['working-directory'], '${{ runner.temp }}/sdist')

    def test_ktlo_never_blocks(self):
        job = self.jobs['test-ktlo']
        self.assertTrue(job['name'].endswith(' (KTLO)'))
        self.assertIs(job['continue-on-error'], True)
        self.assertEqual(job['container'], '${{ matrix.container }}')
        self.assertEqual(job['runs-on'], "${{ matrix.os || 'ubuntu-latest' }}")
        for step in steps(job):
            self.assertIs(step.get('continue-on-error'), True, step.get('name') or step.get('uses'))
        summary = next(step for step in steps(job) if step.get('name') == 'KTLO summary')
        self.assertEqual(summary['run'], 'python3 util/leg_summary.py ktlo')
        self.assertEqual(summary['env']['STEPS'], '${{ toJSON(steps) }}')

    def test_required_checks(self):
        job = self.jobs['required-checks']
        self.assertEqual(job['name'], 'Required checks passed')
        self.assertEqual(job['if'], '${{ always() && inputs.gate-only != true }}')

    def test_only_what_gates_nothing_continues_on_error(self):
        """Continuing on error reports a failure as a success, which ``required-checks`` would pass to the ruleset.

        :data:`CONTINUING` gates nothing, or is backed by a step that fails its job.

        """
        found = {}
        for job_id, job in self.jobs.items():
            if 'continue-on-error' in job:
                found[job_id, ''] = job['continue-on-error']
            for step in steps(job):
                if 'continue-on-error' in step:
                    found[job_id, step.get('name', step.get('id', step.get('uses')))] = step['continue-on-error']
        self.assertEqual(found, dict.fromkeys(CONTINUING, True))
        needed = set(self.jobs['required-checks']['needs'])
        self.assertFalse(needed & {job_id for job_id, step in CONTINUING if not step})


@needs_tree
@needs_yaml
@unittest.skipIf(BASH is None, 'the step runs under bash')
class TestTheRequiredChecksStep(unittest.TestCase):
    """``Required checks passed``'s step, run as ``bash -e`` runs it, on each kind of diff.

    A docs-only diff (``code: false``) may skip ``test`` and ``coverage`` alone; any
    other passes only when every job the aggregate needs succeeded; and a
    ``changes`` that did not classify the diff lets nothing skip.

    """

    def setUp(self):
        self.job = workflow('unit-tests.yml')['jobs']['required-checks']
        (self.step,) = steps(self.job)
        tmp = tempfile.TemporaryDirectory(prefix='lorem-137-')
        self.addCleanup(tmp.cleanup)
        self.script = os.path.join(tmp.name, 'step.sh')
        with open(self.script, 'w', encoding='utf-8') as file:
            file.write(self.step['run'])

    def run_step(self, **results):
        """The step's exit status and output, with :data:`GREEN` overridden by ``results``."""
        env = dict(GREEN, PATH=os.environ.get('PATH', ''), LC_ALL='C')
        env.update(results)
        # As a runner's `shell: bash` step runs it, with no startup files.
        result = subprocess.run(bash_argv('-e', self.script, executable=BASH), env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, universal_newlines=True, timeout=30)
        return result.returncode, result.stdout

    def assertPasses(self, **results):
        status, output = self.run_step(**results)
        self.assertEqual(status, 0, output)
        self.assertNotIn('::error', output)

    def assertFails(self, job, **results):
        status, output = self.run_step(**results)
        self.assertEqual(status, 1, output)
        self.assertIn('::error title={}'.format(job), output)

    def test_its_variables_are_the_needed_jobs_results(self):
        expected = {'CHANGES': '${{ needs.changes.result }}', 'CODE': '${{ needs.changes.outputs.code }}',
                    'TEST_ONLY': '${{ needs.changes.outputs.test-only }}'}
        expected.update((variable, '${{ needs.%s.result }}' % name) for name, variable in GATING)
        self.assertEqual(self.step['env'], expected)
        self.assertEqual(self.job['needs'], ['changes'] + [name for name, _ in GATING])

    def test_a_code_diff_passes_only_when_every_job_succeeded(self):
        self.assertPasses()
        for name, variable in GATING:
            for result in ('failure', 'skipped', 'cancelled', ''):
                with self.subTest(job=name, result=result):
                    self.assertFails(name, **{variable: result})

    def test_a_docs_only_diff_may_skip_test_and_coverage_alone(self):
        docs = {'CODE': 'false', 'TEST': 'skipped', 'COVERAGE': 'skipped'}
        self.assertPasses(**docs)
        self.assertPasses(**dict(docs, TEST='success', COVERAGE='success'))
        for name, variable in GATING:
            with self.subTest(job=name):
                if variable in ('TEST', 'COVERAGE'):
                    self.assertFails(name, **dict(docs, **{variable: 'cancelled'}))
                    self.assertFails(name, **dict(docs, **{variable: 'failure'}))
                else:
                    self.assertFails(name, **dict(docs, **{variable: 'skipped'}))

    def test_a_test_only_diff_skips_nothing(self):
        self.assertPasses(TEST_ONLY='true')
        for variable in ('TEST', 'COVERAGE'):
            with self.subTest(variable=variable):
                self.assertFails(variable.lower(), TEST_ONLY='true', **{variable: 'skipped'})

    def test_an_unclassified_diff_skips_nothing(self):
        skipped = {'TEST': 'skipped', 'COVERAGE': 'skipped'}
        for label, changes in (('changes failed', {'CHANGES': 'failure', 'CODE': '', 'TEST_ONLY': ''}),
                               ('changes was cancelled', {'CHANGES': 'cancelled', 'CODE': 'false'}),
                               ('code is garbled', {'CODE': 'maybe'}),
                               ('test-only is garbled', {'CODE': 'false', 'TEST_ONLY': ''}),
                               ('docs-only and test-only', {'CODE': 'false', 'TEST_ONLY': 'true'})):
            with self.subTest(case=label):
                status, output = self.run_step(**dict(changes, **skipped))
                self.assertEqual(status, 1, output)
                self.assertIn('::error title=changes did not classify the diff::', output)
                self.assertIn('::error title=test did not succeed::', output)


@needs_tree
@needs_yaml
class CompatibilityTest(unittest.TestCase):
    """python-compatibility.yml: blocking supported legs, non-blocking KTLO ones, the wheel on each."""

    def setUp(self):
        self.job = workflow('python-compatibility.yml')['jobs']['compatibility']

    def test_names(self):
        self.assertEqual(self.job['name'],
                         "Compat Python ${{ matrix.python-version }}${{ matrix.ktlo && ' (KTLO)' || '' }}")
        self.assertNotIn('continue-on-error', self.job)
        self.assertEqual(self.job['container'], '${{ matrix.container }}')

    def test_ktlo_steps(self):
        ktlo = ('checkout', 'setup', 'python', 'download', 'pick', 'install', 'verify', 'compile-util')
        found = [step for step in steps(self.job) if step.get('id') in ktlo]
        # Each once, so a missing or renamed id fails rather than going unchecked.
        self.assertEqual(sorted(step['id'] for step in found), sorted(ktlo))
        for step in found:
            self.assertEqual(step['continue-on-error'], '${{ matrix.ktlo == true }}', step['id'])

    def test_installs_the_wheel(self):
        install = next(step for step in steps(self.job) if step.get('id') == 'install')
        self.assertEqual(install.get('if'), "${{ steps.pick.outcome == 'success' }}")
        pick = next(step for step in steps(self.job) if step.get('id') == 'pick')
        self.assertEqual(pick.get('if'), "${{ steps.download.outcome == 'success' }}")
        wheel = workflow('python-compatibility.yml')['jobs']['wheel']
        upload = next(step for step in steps(wheel) if step.get('name') == 'Upload the wheel')
        self.assertEqual(upload['with']['retention-days'], 7)
        self.assertEqual(install['run'], 'python -m pip install --no-index --no-deps "$RUNNER_TEMP"/wheel/*.whl')

    def test_ktlo_compiles_the_floor_scripts(self):
        """A KTLO leg compiles :data:`~tests._util_floors.UTIL_FLOOR_SCRIPTS`, and a supported leg all of util/."""
        compile_util = next(step for step in steps(self.job) if step.get('id') == 'compile-util')
        self.assertEqual(compile_util['run'].splitlines()[:5],
                         ['if [ "$KTLO" = true ]; then', '  set -- ' + ' '.join(sorted(UTIL_FLOOR_SCRIPTS)), 'else',
                          '  set -- util', 'fi'])
        for script in UTIL_FLOOR_SCRIPTS:
            self.assertTrue(os.path.isfile(os.path.join(ROOT, script)), script)

    def test_the_floor_is_the_oldest_version(self):
        """:data:`~tests._util_floors.UTIL_FLOOR` is the oldest CPython of .github/python-versions.toml."""
        oldest = min(tuple(map(int, version.split('.'))) for version in read_tiers()[1]['cpython'])
        self.assertEqual(UTIL_FLOOR, oldest)


@needs_tree
@needs_yaml
class TokenTest(unittest.TestCase):
    """The ``pull_request_target`` workflows run nothing a pull request supplies."""

    def test_milestone(self):
        spec = workflow('milestone.yml')
        self.assertIn('pull_request_target', spec['on'])
        job = spec['jobs']['milestone']
        for step in steps(job):
            if 'uses' in step:
                self.assertTrue(step['uses'].startswith('actions/checkout@'), step)
                self.assertEqual(step['with']['ref'], '${{ github.sha }}')
                self.assertEqual(step['with']['sparse-checkout'].split(),
                                 ['lorem/__init__.py', 'util/_actions.py', 'util/milestone.py'])
        run = runs(job)
        self.assertNotIn('${{', run)
        self.assertEqual(sorted(job['steps'][-1]['env']), ['DRY_RUN', 'GH_TOKEN', 'ITEM'])

    def test_project_status(self):
        spec = workflow('project-status.yml')
        self.assertIn('pull_request_target', spec['on'])
        self.assertEqual(spec['permissions'], {})
        for job_id, job in spec['jobs'].items():
            self.assertFalse([step for step in steps(job) if 'uses' in step], job_id)
            self.assertNotIn('${{', runs(job), job_id)

    def test_project_status_on_release(self):
        spec = workflow('project-status-on-release.yml')
        self.assertEqual(list(spec['on']), ['release'])
        job = spec['jobs']['dispatch']
        self.assertEqual(job['permissions'], {'actions': 'write'})
        self.assertEqual([step['run'] for step in steps(job)],
                         ['gh api -X POST "repos/${GITHUB_REPOSITORY}/actions/workflows/project-status.yml/'
                          'dispatches" -f ref=main'])


if __name__ == '__main__':
    unittest.main()
