# -*- coding: utf-8 -*-
"""#137: which of Unit Tests' jobs gate through ``Required checks passed``, and which run on which diff.

:class:`~tests.project.test_ci_workflows.TestTheRequiredChecksStep` runs the
aggregate's step on each kind of diff, and
:class:`~tests.project.test_ci_workflows.UnitTestsTest` pins what continues on
error. Pinned here: the aggregate ``needs:`` every job but ``python-versions``,
whose result it reads none of, ``gate``, which only ``gate-only`` runs, and
``platforms`` and ``test-ktlo``, which never block (#132); ``gate`` alone runs
under ``gate-only``; a docs-only diff skips ``test``, ``coverage``, ``platforms``
and ``test-ktlo`` alone, and a test-only one ``test-ktlo``; ``project-tests`` runs
what ``test`` leaves out; ``changes`` classifies each workflow's own pull
requests; Python Compatibility's required legs report on a light diff, their
steps skipped; and no unit test outside :file:`tests/project` reads what a
docs-only diff changes, so skipping ``test`` there skips nothing that diff can
break.

The workflow tests skip without PyYAML, and in the source distribution, which
ships no :file:`.github/`.

"""

from __future__ import annotations

#: Test tier (#172): reads Unit Tests', Python Compatibility's and the tests' sources, a question about the tree.
__tier__ = 'LATEST'

import re
import unittest
from typing import TYPE_CHECKING

from tests import _workflows
from tests.project.test_classify_changes import classify_changes

if TYPE_CHECKING:
    from typing import Any

ROOT = _workflows.ROOT
#: The jobs the aggregate does not need: the one whose result it reads none of, the one only ``gate-only`` runs,
#: and those that never block (#132).
UNGATED = ('python-versions', 'gate', 'platforms', 'test-ktlo')
#: What a test outside :file:`tests/project` could read that a docs-only diff changes.
DOCS_READ = re.compile(r'''\.md\b|['"]docs/|['"]docs['"]|README''')
#: The steps of a Python Compatibility leg that report rather than check, by name.
NOTICE = 'Skip on a docs-only or test-only diff'
REPORTING = ('KTLO summary', 'Name the job summary', 'Upload the job summary')


def workflow(name: str) -> dict[str, Any]:
    if not _workflows.WORKFLOWS.is_dir():
        raise unittest.SkipTest('.github/ is not shipped in the source distribution')
    return _workflows.load(name)


def unit_tests() -> dict[str, Any]:
    return workflow('unit-tests.yml')


def walk(job: dict[str, Any], light: str, matrix: dict[str, Any]) -> list[str]:
    """The steps of ``job``, a Python Compatibility leg, that run where ``changes`` handed on ``light``, by name or
    id, each skipped one recorded as ``skipped`` for the ``if:`` of the steps after it and each run one as
    ``success``."""
    context: dict[str, Any] = {
        'needs': {'changes': {'outputs': {'light': light}}, 'python-versions': {'result': 'success'}},
        'matrix': matrix, 'steps': {}, _workflows.STATUS: {'cancelled': False, 'success': True, 'failure': False}}
    if not _workflows.evaluate_condition(job['if'], context):
        raise AssertionError(f'the leg {matrix} does not run on light={light!r}')
    ran = []
    for step in job['steps']:
        runs = _workflows.evaluate_condition(step['if'], context)
        if 'id' in step:
            context['steps'][step['id']] = {'outcome': 'success' if runs else 'skipped'}
        if runs:
            ran.append(step.get('name', step.get('id')))
    return ran


class TestTheWorkflowShape(unittest.TestCase):
    """Which job runs on which path."""

    def setUp(self) -> None:
        self.spec = unit_tests()
        self.jobs = self.spec['jobs']

    def test_the_aggregate_needs_every_job_but_the_ungated(self) -> None:
        needs = set(self.jobs['required-checks']['needs'])
        self.assertEqual(needs | set(UNGATED) | {'required-checks'}, set(self.jobs))
        self.assertFalse(needs & set(UNGATED))

    def test_gate_only_runs_the_gate_alone(self) -> None:
        """Every job but ``gate`` and the ``python-versions`` it needs skips under ``gate-only``."""
        inputs = self.spec['on']['workflow_call']['inputs']
        self.assertEqual(inputs, {'gate-only': {
            'description': inputs['gate-only']['description'], 'type': 'boolean', 'required': False,
            'default': False}})
        self.assertEqual(self.jobs['gate']['if'], '${{ inputs.gate-only == true }}')
        self.assertEqual(self.jobs['gate']['needs'], ['python-versions'])
        self.assertNotIn('if', self.jobs['python-versions'])
        for job_id, job in self.jobs.items():
            if job_id not in ('gate', 'python-versions'):
                with self.subTest(job=job_id):
                    state = {'inputs': {'gate-only': True}, 'needs': {}, _workflows.STATUS: {'cancelled': False}}
                    self.assertIs(_workflows.evaluate_condition(job['if'], state), False)

    def test_the_test_legs_skip_on_a_docs_only_diff_alone(self) -> None:
        """``test``, ``coverage`` and ``platforms`` skip a docs-only diff, and ``test-ktlo`` a test-only one too,
        as :file:`docs/source/contributing/workflows.rst` has it; ``project-tests`` and ``docs`` run on every
        diff."""
        self.assertEqual(self.jobs['test']['if'],
                         "${{ inputs.gate-only != true && needs.changes.outputs.code != 'false' }}")
        self.assertEqual(self.jobs['coverage']['if'], "${{ !cancelled() && inputs.gate-only != true "
                                                      "&& needs.changes.outputs.code != 'false' }}")
        self.assertEqual(self.jobs['platforms']['if'], self.jobs['test']['if'])
        self.assertEqual(self.jobs['test-ktlo']['if'], "${{ inputs.gate-only != true && needs.changes.outputs.code "
                                                       "!= 'false' && needs.changes.outputs.test-only != 'true' }}")
        for job_id in ('project-tests', 'docs'):
            with self.subTest(job=job_id):
                self.assertEqual(self.jobs[job_id]['if'], '${{ inputs.gate-only != true }}')

    def test_project_tests_runs_what_test_leaves_out(self) -> None:
        """``test`` installs no PyYAML, so a module reading a workflow skips there; ``project-tests`` installs it,
        with coverage, and runs :file:`tests/project`, on every diff, and ``gate`` runs the whole suite."""
        self.assertEqual([step['run'] for step in self.jobs['test']['steps'] if 'pip' in step.get('run', '')],
                         ['python -m pip install coverage'])
        project = self.jobs['project-tests']
        self.assertEqual(project['needs'], ['changes'])
        install, tests = project['steps'][-2:]
        self.assertEqual(install['run'],
                         'python -m pip install PyYAML packaging isort coverage -r docs/requirements.txt')
        self.assertEqual(tests['run'],
                         'python util/cap_file_size.py python -m unittest discover -s tests/project -t . -v')
        self.assertEqual(self.jobs['gate']['steps'][-2]['run'], install['run'])
        self.assertEqual(self.jobs['gate']['steps'][-1]['run'],
                         'python util/cap_file_size.py python -m unittest discover -s tests -t . -v')

    def test_the_changes_job_classifies_this_workflows_own_pull_requests(self) -> None:
        """A called Unit Tests runs under its caller's event and workflow name, so both are checked; Python
        Compatibility is never called, and hands on ``light`` for a docs-only or test-only diff."""
        (_, step) = self.jobs['changes']['steps']
        self.assertEqual(step['run'], 'python3 util/classify_changes.py')
        self.assertEqual(step['env'], {
            'OWN_PR': "${{ github.event_name == 'pull_request' && github.workflow == 'Unit Tests' }}"})
        self.assertEqual(self.spec['name'], 'Unit Tests')
        compat = workflow('python-compatibility.yml')
        self.assertNotIn('workflow_call', compat['on'])
        changes = compat['jobs']['changes']
        (_, step) = changes['steps']
        self.assertEqual(step['run'], 'python3 util/classify_changes.py')
        self.assertEqual(step['env'], {'OWN_PR': "${{ github.event_name == 'pull_request' }}"})
        self.assertEqual(changes['outputs'], {'light': "${{ steps.classify.outputs.code == 'false' "
                                                       "|| steps.classify.outputs.test-only == 'true' }}"})

    def test_the_compat_legs_report_on_a_light_diff(self) -> None:
        """A required context must report, so its legs run on a light diff and skip their steps.

        The steps that check are guarded by ``light``, or chained on an earlier one's ``outcome``; the notice runs
        on a light diff alone, and the job summary on every run. Walked through: a supported leg, which alone a
        light diff's matrix holds, on a light diff, on any other, and where a failed ``changes`` left ``light``
        empty; and a KTLO container leg, whose image is its interpreter.

        """
        job = workflow('python-compatibility.yml')['jobs']['compatibility']
        self.assertTrue(job['if'].startswith('${{ !cancelled() && '))
        notice, checkout, setup, python, *chained, ktlo, name, upload = job['steps']
        self.assertEqual((notice['name'], notice['if']), (NOTICE, "${{ needs.changes.outputs.light == 'true' }}"))
        self.assertEqual((checkout['id'], checkout['if']), ('checkout', "${{ needs.changes.outputs.light != 'true' }}"))
        self.assertEqual((setup['id'], setup['if']),
                         ('setup', "${{ needs.changes.outputs.light != 'true' && !matrix.container }}"))
        self.assertEqual((python['id'], python['if']), ('python', "${{ needs.changes.outputs.light != 'true' "
                                                                  "&& steps.checkout.outcome == 'success' "
                                                                  "&& (matrix.container || steps.setup.outcome == "
                                                                  "'success') }}"))
        self.assertEqual({step['id']: step['if'] for step in chained}, dict({
            name: "${{ steps.%s.outcome == 'success' }}" % gate for name, gate in
            (('floor', 'python'), ('pick', 'download'), ('install', 'pick'), ('verify', 'install'),
             ('compile-util', 'python'))},
            download="${{ steps.python.outcome == 'success' && steps.floor.outputs.below != 'true' }}"))
        self.assertEqual([step['name'] for step in (ktlo, name, upload)], list(REPORTING))
        self.assertEqual(ktlo['if'], '${{ !cancelled() && matrix.ktlo == true }}')
        for step in (name, upload):
            with self.subTest(step=step['name']):
                self.assertEqual(step['if'], '${{ always() }}')
        checks = [step.get('name', step.get('id')) for step in job['steps'][1:-len(REPORTING)]]
        supported = {'python-version': '3.12'}
        for light, ran in (('true', [NOTICE, *REPORTING[1:]]), ('false', [*checks, *REPORTING[1:]]),
                           ('', [*checks, *REPORTING[1:]])):
            with self.subTest(light=light):
                self.assertEqual(walk(job, light, supported), ran)
        container = {'python-version': '3.5', 'ktlo': True, 'container': 'python:3.5'}
        self.assertEqual(walk(job, 'false', container),
                         [entry for entry in checks if entry != 'setup'] + list(REPORTING))


class TestTheUnitTests(unittest.TestCase):
    """What a docs-only diff leaves the unit tests outside :file:`tests/project`."""

    def test_no_unit_test_reads_what_a_docs_only_diff_changes(self) -> None:
        found = []
        for path in sorted((ROOT / 'tests').rglob('*.py')):
            if (ROOT / 'tests' / 'project') in path.parents:
                continue
            if DOCS_READ.search(path.read_text(encoding='utf-8')):
                found.append(str(path.relative_to(ROOT)))
        self.assertEqual(found, [], 'a docs-only diff skips `test`: run these in `project-tests` instead')

    def test_it_looks_for_the_docs_the_classifier_names(self) -> None:
        """A move of the Sphinx sources has to move :data:`DOCS_READ` with ``DOCS_DIR``."""
        for literal in (repr(classify_changes.DOCS_DIR), repr(classify_changes.DOCS_DIR.rstrip('/'))):
            with self.subTest(literal=literal):
                self.assertRegex(literal, DOCS_READ)


if __name__ == '__main__':
    unittest.main()
