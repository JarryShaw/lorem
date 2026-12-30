# -*- coding: utf-8 -*-
"""The workflows of #137: their pins, the test command, the KTLO legs, and the jobs holding a token.

The pins on the text run on every leg; the rest read the workflows with PyYAML.
create-release.yml, the release pipeline, is the release work's (#138) and is
left out. An sdist ships no ``.github/``, so every test here skips there.

"""

import os
import re
import unittest

try:
    import yaml
except ImportError:  # the test legs install nothing
    yaml = None

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WORKFLOWS = os.path.join(ROOT, '.github', 'workflows')
#: Left to the release work (#138).
RELEASE = 'create-release.yml'
TEST = 'python -m unittest discover -s tests -t . -v'
COVERAGE = 'python -m coverage run --parallel-mode -m unittest discover -s tests -t .'
USES = re.compile(r'^\s*(?:-\s+)?uses:\s*(?P<ref>\S+)(?P<rest>.*)$')
PINNED = re.compile(r'^[\w.-]+/[\w./-]+@[0-9a-f]{40}$')

needs_tree = unittest.skipUnless(os.path.isdir(WORKFLOWS), 'the sdist ships no .github/')
needs_yaml = unittest.skipUnless(yaml is not None, 'reading the workflows needs PyYAML')


def names():
    return sorted(name for name in os.listdir(WORKFLOWS) if name.endswith('.yml') and name != RELEASE)


def text(name):
    with open(os.path.join(WORKFLOWS, name), encoding='utf-8') as file:
        return file.read()


def workflow(name):
    spec = yaml.safe_load(text(name))
    return {('on' if key is True else key): value for key, value in spec.items()}


def steps(job):
    return job.get('steps') or []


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
        sdist = next(step for step in steps(self.jobs['sdist-tests']) if step.get('run') == TEST)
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
        self.assertEqual(job['needs'], ['changes', 'test', 'coverage', 'project-tests', 'docs', 'sdist-tests'])
        self.assertEqual(job['if'], '${{ always() && inputs.gate-only != true }}')
        for need in job['needs']:
            self.assertIn('needs.{}.result'.format(need), str(job['steps'][0]['env']), need)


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
        for step in steps(self.job):
            if step.get('id') in ('checkout', 'setup', 'python', 'download', 'install', 'verify', 'compile-util'):
                self.assertEqual(step['continue-on-error'], '${{ matrix.ktlo == true }}', step['id'])

    def test_installs_the_wheel(self):
        install = next(step for step in steps(self.job) if step.get('id') == 'install')
        self.assertEqual(install['run'], 'python -m pip install --no-index --no-deps "$RUNNER_TEMP"/wheel/*.whl')


@needs_tree
@needs_yaml
class LintTest(unittest.TestCase):
    """lint.yml: pycodestyle and actionlint block, the rest advise."""

    def test_blocking(self):
        job = workflow('lint.yml')['jobs']['lint']
        found = {step.get('id'): step for step in steps(job)}
        self.assertIn('pycodestyle --max-line-length=120 lorem', found['pycodestyle']['run'])
        for name in ('pycodestyle', 'actionlint'):
            self.assertNotIn('continue-on-error', found[name], name)
        for name in ('bandit', 'mypy', 'vermin', 'pylint'):
            self.assertIs(found[name]['continue-on-error'], True, name)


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
