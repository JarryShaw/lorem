# -*- coding: utf-8 -*-
"""The workflows of #137: their pins, the test command, the gate, the KTLO legs, and the jobs holding a token.

The KTLO legs (#225) gate nothing and stay green, and each job installing or testing on a matrix Python checks the
tree's floor first, so that a leg below it installs and tests nothing.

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

from tests import _workflows
from tests._bash import bash_argv
from tests._util_floors import UTIL_FLOOR, UTIL_FLOOR_SCRIPTS
# The readers, kept to Python 3.7 for the ALL modules, and re-exported for the modules importing them from here.
from tests._workflow_files import (ROOT, WORKFLOWS, names, needs_tree, needs_yaml, steps, text,
                                   workflow, yaml)
from tests.project.test_ci_python_versions import expand, matrix, read_tiers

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
#: KTLO job and each of its steps (#132); the best-effort steps copying ``test``'s and ``coverage``'s
#: job summaries; and ``platforms``. No job ``required-checks`` needs continues on error.
CONTINUING = (('python-versions', 'checkout'), ('test', 'Name the job summary'), ('test', 'Upload the job summary'),
              ('test-ktlo', ''), ('test-ktlo', 'checkout'), ('test-ktlo', 'setup'),
              ('test-ktlo', "Check the tree's Python floor"), ('test-ktlo', 'Run unit tests'),
              ('test-ktlo', 'KTLO summary'), ('test-ktlo', 'Name the job summary'),
              ('test-ktlo', 'Upload the job summary'), ('coverage', 'Name the job summary'),
              ('coverage', 'Upload the job summary'), ('platforms', ''))


#: The step naming a leg below the tree's floor (#225), and what it runs: on the leg's Python, or, in the jobs of
#: :data:`CONDA_FLOOR_JOBS`, whose install creates the leg's interpreter, on conda's base Python for the leg's version.
FLOOR_STEP = "Check the tree's Python floor"
FLOOR_RUN = 'python util/python_floor.py'
CONDA_FLOOR_RUN = 'python util/python_floor.py --python-version "$LOREM_PYTHON_VERSION"'
CONDA_FLOOR_JOBS = {('create-release.yml', 'conda-test'), ('conda-dry-run.yml', 'conda-test')}
#: A step that installs on a matrix Python, or tests or imports lorem there.
INSTALLS = re.compile(r'\bpip install\b|\bconda create\b|\bunittest discover\b|\bimport lorem\b')
#: Each job whose matrix names a Python, by workflow.
MATRIX_PYTHON = {('unit-tests.yml', 'test'), ('unit-tests.yml', 'test-ktlo'),
                 ('python-compatibility.yml', 'compatibility'), ('create-release.yml', 'pypi-ktlo'),
                 ('create-release.yml', 'conda-test'), ('conda-dry-run.yml', 'conda-test')}
#: The jobs holding KTLO legs alone, by workflow: a job holding supported legs too is Python Compatibility's alone.
KTLO_JOBS = {('unit-tests.yml', 'test-ktlo'), ('create-release.yml', 'pypi-ktlo')}
#: Python Compatibility's one step without ``continue-on-error``, which only a light diff's matrix runs.
NOTICE = 'Skip on a docs-only or test-only diff'


def runs(job):
    return '\n'.join(str(step.get('run', '')) for step in steps(job))


def walk(job, leg, below):
    """The steps of ``job`` that run on its matrix leg ``leg``, by name or id, where each step run succeeds and the
    floor check outputs ``below``, on a push: ``changes`` finds code."""
    context = {'needs': {'changes': {'outputs': {'light': 'false', 'code': 'true', 'test-only': 'false'}}},
               'matrix': leg, 'steps': {}, _workflows.STATUS: {'cancelled': False, 'success': True, 'failure': False}}
    ran = []
    for step in steps(job):
        holds = 'if' not in step or _workflows.evaluate_condition(str(step['if']), context)
        if 'id' in step:
            outputs = {'below': below} if step['id'] == 'floor' and holds else {}
            context['steps'][step['id']] = {'outcome': 'success' if holds else 'skipped', 'outputs': outputs}
        if holds:
            ran.append(step.get('name') or step.get('id') or step.get('uses'))
    return ran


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
        ktlo = ('checkout', 'setup', 'python', 'floor', 'download', 'pick', 'install', 'verify', 'compile-util')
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
class FloorCheckTest(unittest.TestCase):
    """#225: each job installing or testing on a matrix Python checks the tree's floor first; a leg below it installs
    and tests nothing, and one at or above it runs as before."""

    def test_the_matrix_python_jobs_are_known(self):
        found = {(name, job_id) for name in names() for job_id, job in workflow(name)['jobs'].items()
                 if 'matrix' in job.get('strategy', {}) and 'matrix.python-version' in str(job)}
        self.assertEqual(found, MATRIX_PYTHON)

    def test_each_checks_the_floor_before_it_installs(self):
        for name, job_id in sorted(MATRIX_PYTHON):
            job = workflow(name)['jobs'][job_id]
            with self.subTest(workflow=name, job=job_id):
                found = [step.get('name') for step in steps(job)]
                self.assertEqual(found.count(FLOOR_STEP), 1)
                floor = steps(job)[found.index(FLOOR_STEP)]
                self.assertEqual(floor['id'], 'floor')
                self.assertIn('LEG', floor['env'])
                if (name, job_id) in CONDA_FLOOR_JOBS:
                    self.assertEqual(floor['run'], CONDA_FLOOR_RUN)
                    self.assertEqual(floor['env'].get('LOREM_PYTHON_VERSION'), '${{ matrix.python-version }}')
                else:
                    self.assertEqual(floor['run'], FLOOR_RUN)
                installs = [index for index, step in enumerate(steps(job)) if INSTALLS.search(str(step.get('run', '')))]
                self.assertTrue(installs)
                self.assertLess(found.index(FLOOR_STEP), min(installs))

    def test_a_leg_below_the_floor_installs_and_tests_nothing(self):
        """Walked on every leg each matrix expands to from the tier file, below the floor and at it."""
        for name, job_id in sorted(MATRIX_PYTHON):
            job = workflow(name)['jobs'][job_id]
            installing = {step.get('name') or step.get('id') for step in steps(job)
                          if INSTALLS.search(str(step.get('run', '')))}
            legs = expand(matrix(name, job_id))
            self.assertTrue(legs, (name, job_id))
            for leg in legs:
                with self.subTest(workflow=name, job=job_id, leg=leg):
                    below, meets = walk(job, leg, 'true'), walk(job, leg, 'false')
                    self.assertIn(FLOOR_STEP, below)
                    self.assertEqual(sorted(installing & set(below)), [])
                    self.assertTrue(installing & set(meets))

    def test_a_dropped_gate_is_caught(self):
        """The mutant: an install that no longer waits on the floor check runs below it."""
        job = workflow('python-compatibility.yml')['jobs']['compatibility']
        leg = {'python-version': '3.7', 'ktlo': True, 'os': 'ubuntu-22.04'}
        self.assertNotIn('Install the wheel', walk(job, leg, 'true'))
        download = next(step for step in steps(job) if step.get('id') == 'download')
        download['if'] = "${{ steps.python.outcome == 'success' }}"
        self.assertIn('Install the wheel', walk(job, leg, 'true'))


@needs_tree
@needs_yaml
class KtloTest(unittest.TestCase):
    """#225, DictDumper#638's option B: the KTLO legs, the end-of-life versions at or above the floor, gate nothing
    and stay green."""

    def test_the_ktlo_jobs_are_known(self):
        found = {(name, job_id) for name in names() for job_id, job in workflow(name)['jobs'].items()
                 if str(job.get('name', '')).endswith('(KTLO)')}
        self.assertEqual(found, KTLO_JOBS)

    def test_no_job_needs_a_ktlo_job(self):
        """So neither ``required-checks`` nor any release step waits on one, directly or through another job."""
        for name in names():
            jobs = workflow(name)['jobs']
            ktlo = {job_id for stem, job_id in KTLO_JOBS if stem == name}
            waiting = {job_id for job_id, job in jobs.items()
                       if ktlo & set([job['needs']] if isinstance(job.get('needs'), str) else job.get('needs', []))}
            with self.subTest(workflow=name):
                self.assertEqual(sorted(waiting), [])

    def test_every_ktlo_leg_continues_on_error(self):
        """On the job and on each step, so a failed leg is a warning on a green run; in Python Compatibility, each
        step on a KTLO leg but the light diff's notice, whose matrix holds no KTLO leg."""
        for name, job_id in sorted(KTLO_JOBS):
            job = workflow(name)['jobs'][job_id]
            with self.subTest(workflow=name, job=job_id):
                self.assertIs(job.get('continue-on-error'), True)
                self.assertEqual([step.get('name') or step.get('id') for step in steps(job)
                                  if step.get('continue-on-error') is not True], [])
        job = workflow('python-compatibility.yml')['jobs']['compatibility']
        on_ktlo = (True, '${{ matrix.ktlo == true }}')
        self.assertEqual([step.get('name') or step.get('id') for step in steps(job)
                          if step.get('continue-on-error') not in on_ktlo], [NOTICE])
        light = expand(matrix('python-compatibility.yml', 'compatibility', light=True))
        self.assertEqual([leg for leg in light if leg.get('ktlo')], [])
        self.assertTrue([leg for leg in expand(matrix('python-compatibility.yml', 'compatibility'))
                         if leg.get('ktlo')])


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
