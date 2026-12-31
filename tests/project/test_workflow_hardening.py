# -*- coding: utf-8 -*-
"""#137: every workflow holds the least token it needs, runs nothing it is handed, and runs where it must.

Each test reads every file under :file:`.github/workflows`, as :func:`paths` lists
them, so a workflow added there is held to them all.

* :class:`TestPermissions`: each declares top-level ``permissions:``, so no job
  inherits the repository default. Unit Tests is a reusable workflow whose
  callers grant ``contents: read``, so no job of it asks for more, and each call
  of a workflow here grants every scope a job of it asks, as GitHub refuses a
  called job asking more (#203). Coverage Comment grants nothing at the top and
  its job only ``actions: read`` and ``pull-requests: write``.
* :class:`TestUntrustedInput`: no ``run:`` splices an expression into its shell
  text, which a branch name or an artifact could turn into code; values reach
  scripts through ``env:``. No checkout keeps its token in the repository's git
  config, and none but Milestone and Project Status run on
  ``pull_request_target``, whose own pins are ``TokenTest`` in
  :mod:`tests.project.test_ci_workflows` and :mod:`tests.project.test_project_status`.
  Coverage Comment checks out nothing, stops on a head sha or run attempt of
  another shape before its first ``gh`` call, and renders its comment from the
  artifact's numbers alone. Run against a
  stand-in ``gh`` applying its ``--jq`` with ``jq``, it comments on the open pull
  request whose head is the run's, by number, and on no other, editing the
  comment it posted for an earlier run.
* :class:`TestConcurrencyAndCaps`: Unit Tests', Python Compatibility's and
  Coverage Comment's runs supersede each other only on a pull request, and
  every job has a ``timeout-minutes`` but a call of a reusable workflow, which
  cannot take one, so it calls a workflow file here, held to the same test.
* :class:`TestNoThirdPartyCodeAfterTheDeployKey`: ``webfactory/ssh-agent``
  leaves the deploy key's agent to every later step of its job, so no step after
  one loading the key runs an action from outside ``actions/``, ``github/`` or
  this repository. Sync Develop's check that the key is set reads a comparison,
  a boolean, so that step alone loads nothing.
* :class:`TestPathFilters`: a workflow a path filter skips leaves its checks
  pending, so no workflow emitting a check the rulesets require has one, and a
  filter elsewhere gates a pull request alone.
* :class:`TestBranchFiltersAndDispatch`: Unit Tests and Python Compatibility run
  on the pushes and pull requests of ``main`` and ``develop``, and Lint on their
  pull requests. A scheduled workflow can be started by hand, but CodeQL and
  Python Compatibility, which run on every push and pull request.

The deploy key's, the path filters' and the branch filters' checks each read every
workflow through a function their fault rows break. The source distribution ships no
:file:`.github/`, so each test reading it skips there, as it does without PyYAML.

"""

from __future__ import annotations

#: Test tier (#172): reads every workflow and runs Coverage Comment's step under bash, a question about the tree.
__tier__ = 'LATEST'

import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess  # nosec: B404
import sys
import tempfile
import unittest
from typing import TYPE_CHECKING

from tests import _workflows
from tests._bash import FAKE_GH, bash_argv
from tests.project.test_sync_develop import DEPLOY_CHECK, DEPLOY_CHECK_ENV, KEY_STEP

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from typing import Any

#: Each workflow's top-level ``permissions``.
TOP_LEVEL = {
    'ci-reports.yml': {},
    'codeql-analysis.yml': {},
    'conda-dry-run.yml': {},
    'coverage-comment.yml': {},
    'create-release.yml': {},
    'cron-issue-pr-kinds.yml': {},
    'cron-python-versions.yml': {},
    'deploy-pages.yml': {},
    'lint.yml': {},
    'milestone.yml': {},
    'project-status-on-release.yml': {},
    'project-status.yml': {},
    'python-compatibility.yml': {'contents': 'read'},
    'stable-branch.yml': {},
    'sync-develop.yml': {},
    'unit-tests-rerun.yml': {},
    'unit-tests.yml': {'contents': 'read'},
}
#: The workflows that run on ``pull_request_target``, each pinned by its own tests.
PULL_REQUEST_TARGET = frozenset({'milestone.yml', 'project-status.yml'})
#: How a job-level ``uses:`` names a workflow of this repository.
LOCAL = './.github/workflows/'
#: An expression, ``${{ ... }}``.
EXPRESSION = re.compile(r'\$\{\{')
#: Each level a scope takes, from the least.
LEVELS = ('none', 'read', 'write')
#: The marker Coverage Comment finds its own comment by.
MARKER = '<!-- lorem-coverage-report -->'
#: The action that loads the deploy key into an agent the rest of its job shares.
DEPLOY_KEY_ACTION = 'webfactory/ssh-agent@'
#: A read of the maintenance deploy key, as :func:`tests._workflows.reads` names it.
DEPLOY_KEY = 'secrets.LOREM_ACTIONS_DEPLOY_KEY'
#: Owners whose actions may run with the deploy key loaded: GitHub's own, and ``./`` for one here.
FIRST_PARTY = ('actions/', 'github/', './')
#: The jobs that load the deploy key, to push with it, each with the steps before the one loading it:
#: Sync Develop's check that the key is set, whose ``env:`` alone reads it, as
#: :data:`tests.project.test_sync_develop.DEPLOY_CHECK_ENV`, a comparison and no key.
KEYED = {('create-release.yml', 'tag'): [], ('sync-develop.yml', 'merge'): [DEPLOY_CHECK]}
#: The workflows emitting a check the rulesets require, each with the job that does and
#: that check's name, or its start for a matrix leg's, as *Required Status Checks* in
#: ``workflows.rst`` lists them.
REQUIRED = {'lint.yml': ('lint', 'Lint'), 'python-compatibility.yml': ('compatibility', 'Compat Python '),
            'unit-tests.yml': ('required-checks', 'Required checks passed')}
#: The keys that filter an event by the paths a change touches.
PATH_FILTERS = frozenset({'paths', 'paths-ignore'})
#: The workflows a pull request's path filter gates.
FILTERED = ('codeql-analysis.yml', 'conda-dry-run.yml', 'deploy-pages.yml')
#: The branches CI runs on, and the required workflows that run on their pushes as
#: well as their pull requests. Lint runs on pull requests alone.
BRANCHES = ['main', 'develop']
PUSHED = ('python-compatibility.yml', 'unit-tests.yml')
#: The scheduled workflows with no manual run, each with why it needs none.
EXEMPT = {
    'codeql-analysis.yml': 'runs on every push to main or develop and every pull request its filter lets through',
    'python-compatibility.yml': 'runs on every push to main or develop and every pull request into them',
}


def paths() -> list[pathlib.Path]:
    """Every workflow file, of either suffix GitHub reads, or the caller skipped where :file:`.github/` is missing."""
    if not _workflows.WORKFLOWS.is_dir():
        raise unittest.SkipTest('.github/ is not shipped in the source distribution')
    return sorted([*_workflows.WORKFLOWS.glob('*.yml'), *_workflows.WORKFLOWS.glob('*.yaml')])


def names() -> list[str]:
    """The file name of each of :func:`paths`."""
    return [path.name for path in paths()]


def workflow(name: str) -> dict[str, Any]:
    if not _workflows.WORKFLOWS.is_dir():
        raise unittest.SkipTest('.github/ is not shipped in the source distribution')
    return _workflows.load(name)


def uncapped(jobs: dict[str, Any]) -> list[str]:
    """The jobs with no ``timeout-minutes``, bar a call of a reusable workflow (a job-level ``uses:``)."""
    return [job_id for job_id, job in jobs.items()
            if 'uses' not in job and not isinstance(job.get('timeout-minutes'), int)]


def all_steps() -> Iterator[tuple[str, str, dict[str, Any]]]:
    """``(workflow, job, step)`` for every step of every workflow, each once."""
    for name in names():
        for job_id, job in workflow(name)['jobs'].items():
            for step in job.get('steps') or []:
                yield name, job_id, step


def specs() -> dict[str, dict[str, Any]]:
    """Every workflow, parsed, by file name: fresh copies a test may edit."""
    return {name: workflow(name) for name in names()}


def triggers(spec: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The events ``spec`` runs on, each with its filters, empty where it takes none."""
    on = spec.get('on') or {}
    if not isinstance(on, dict):
        on = dict.fromkeys([on] if isinstance(on, str) else on)
    return {event: body if isinstance(body, dict) else {} for event, body in on.items()}


def presence_check(step: dict[str, Any]) -> bool:
    """Whether ``step`` reads the deploy key only through :data:`DEPLOY_CHECK_ENV`, a comparison with ``''``."""
    rest = {key: value for key, value in step.items() if key != 'env'}
    return step.get('env') == DEPLOY_CHECK_ENV and not {DEPLOY_KEY, 'secrets'} & _workflows.reads(rest)


def keyed(found: dict[str, dict[str, Any]]) -> dict[tuple[str, str], int]:
    """Each ``(workflow, job)`` of ``found`` loading the deploy key, with the index of its first step that does.

    A step loads it through :data:`DEPLOY_KEY_ACTION`, or by reading the key or every secret, bar a
    :func:`presence_check`.
    """
    loads: dict[tuple[str, str], int] = {}
    for name, spec in sorted(found.items()):
        for job_id, job in (spec.get('jobs') or {}).items():
            for index, step in enumerate(job.get('steps') or []):
                if (str(step.get('uses', '')).startswith(DEPLOY_KEY_ACTION)
                        or {DEPLOY_KEY, 'secrets'} & _workflows.reads(step) and not presence_check(step)):
                    loads[(name, job_id)] = index
                    break
    return loads


def key_problems(found: dict[str, dict[str, Any]]) -> list[str]:
    """Each action from outside :data:`FIRST_PARTY` that ``found`` runs after its job loads the deploy key."""
    bad = []
    for (name, job_id), first in sorted(keyed(found).items()):
        for step in found[name]['jobs'][job_id]['steps'][first + 1:]:
            uses = str(step.get('uses', ''))
            if uses and not uses.startswith(FIRST_PARTY):
                bad.append(f"{name}'s {job_id} runs {uses} with the deploy key loaded")
    return bad


def filter_problems(found: dict[str, dict[str, Any]]) -> list[str]:
    """Each path filter of ``found`` in a workflow of :data:`REQUIRED`, or on an event but ``pull_request``."""
    bad = []
    for name, spec in sorted(found.items()):
        for event, body in sorted(triggers(spec).items()):
            keys = sorted(PATH_FILTERS & set(body))
            if keys and name in REQUIRED:
                bad.append(f'{name}, which the rulesets require, filters {event} by {keys}')
            elif keys and event != 'pull_request':
                bad.append(f'{name} filters {event} by {keys}, not a pull request')
    return bad


def branch_problems(found: dict[str, dict[str, Any]]) -> list[str]:
    """Each way the branch filters of :data:`REQUIRED` in ``found`` differ from :data:`BRANCHES`."""
    bad = []
    for name in sorted(REQUIRED):
        events = triggers(found[name])
        for event in ('pull_request', 'push'):
            wanted = event == 'pull_request' or name in PUSHED
            if event not in events:
                bad += [f'{name} does not run on {event}'] if wanted else []
            elif not wanted:
                bad.append(f'{name} runs on {event}')
            elif events[event].get('branches') != BRANCHES or 'branches-ignore' in events[event]:
                bad.append(f"{name}'s {event} names {events[event]!r}, not the branches {BRANCHES}")
    return bad


def dispatch_problems(found: dict[str, dict[str, Any]]) -> list[str]:
    """Each scheduled workflow of ``found`` with no manual run but :data:`EXEMPT`, and each lapsed exemption."""
    bad = [f'{name} is exempt from a manual run, but is no workflow' for name in sorted(set(EXEMPT) - set(found))]
    for name, spec in sorted(found.items()):
        events = triggers(spec)
        if name in EXEMPT:
            missing = sorted({'pull_request', 'push', 'schedule'} - set(events))
            bad += [f'{name} is exempt from a manual run, but does not run on {missing}'] if missing else []
        elif 'schedule' in events and 'workflow_dispatch' not in events:
            bad.append(f'{name} runs on a schedule and cannot be started by hand')
    return bad


def scopes(spec: dict[str, Any], job: dict[str, Any]) -> dict[str, str]:
    """The scopes ``job`` of ``spec`` declares, or ``spec``'s own where it declares none."""
    return dict(job.get('permissions', spec.get('permissions')) or {})


def ungranted(found: dict[str, dict[str, Any]]) -> list[str]:
    """Each scope a called job of ``found`` asks for above what its caller's job grants."""
    bad = []
    for name, spec in sorted(found.items()):
        for job_id, job in (spec.get('jobs') or {}).items():
            target = str(job.get('uses', ''))
            if not target.startswith(LOCAL):
                continue
            granted, callee = scopes(spec, job), found[target.removeprefix(LOCAL)]
            for called_id, called in (callee.get('jobs') or {}).items():
                for scope, level in sorted(scopes(callee, called).items()):
                    if LEVELS.index(level) > LEVELS.index(granted.get(scope, 'none')):
                        bad.append(f"{name}'s {job_id} grants {scope}: {granted.get(scope, 'none')}, and "
                                   f"{target.removeprefix(LOCAL)}'s {called_id} asks {level}")
    return bad


def setting(name: str, *path: str | int, value: Any) -> Callable[[dict[str, dict[str, Any]]], None]:
    """A fault: set ``path`` of workflow ``name``, keys and list indices, to ``value``, or delete it where ``value``
    is :data:`None`."""
    def mutate(found: dict[str, dict[str, Any]]) -> None:
        node = found[name]
        for key in path[:-1]:
            node = node[key]
        if value is None:
            del node[path[-1]]
        else:
            node[path[-1]] = value
    return mutate


def caught(case: unittest.TestCase, check: Callable[[dict[str, dict[str, Any]]], list[str]],
           mutations: dict[str, Callable[[dict[str, dict[str, Any]]], None]]) -> None:
    """Assert ``check`` finds something in every workflow, parsed afresh, that each of ``mutations`` breaks."""
    for label, mutate in sorted(mutations.items()):
        with case.subTest(mutation=label):
            found = specs()
            mutate(found)
            case.assertTrue(check(found), label)


class TestPermissions(unittest.TestCase):
    """The token each job holds."""

    def setUp(self) -> None:
        workflow('unit-tests.yml')  # skips the test, not each subtest, without .github/

    def test_each_workflow_declares_them_at_the_top(self) -> None:
        self.assertEqual(set(TOP_LEVEL), set(names()))
        for name, expected in TOP_LEVEL.items():
            with self.subTest(workflow=name):
                self.assertEqual(workflow(name)['permissions'], expected)

    def test_no_job_of_the_test_workflows_writes(self) -> None:
        """A called workflow can only narrow its caller's token, so a write scope here breaks every caller."""
        for name in ('unit-tests.yml', 'python-compatibility.yml'):
            for job_id, job in workflow(name)['jobs'].items():
                with self.subTest(workflow=name, job=job_id):
                    scopes = job.get('permissions', workflow(name)['permissions'])
                    self.assertNotIn('write', dict(scopes).values())

    def test_each_call_grants_what_its_called_jobs_ask(self) -> None:
        self.assertEqual(ungranted(specs()), [])

    def test_the_scan_finds_each_call_and_its_faults(self) -> None:
        """Not vacuous: Create Release calls Unit Tests and Conda Dry Run, and GitHub Pages Unit Tests."""
        calls = sorted((name, job['uses'].removeprefix(LOCAL)) for name, spec in specs().items()
                       for job in spec['jobs'].values() if str(job.get('uses', '')).startswith(LOCAL))
        self.assertEqual(calls, [('create-release.yml', 'conda-dry-run.yml'), ('create-release.yml', 'unit-tests.yml'),
                                 ('deploy-pages.yml', 'unit-tests.yml')])
        caught(self, ungranted, {
            "Create Release's conda-dry-run granting nothing": setting(
                'create-release.yml', 'jobs', 'conda-dry-run', 'permissions', value={}),
            "Create Release's conda-dry-run granting no scope of its own": setting(
                'create-release.yml', 'jobs', 'conda-dry-run', 'permissions', value=None),
            "Conda Dry Run's conda-test asking a write": setting(
                'conda-dry-run.yml', 'jobs', 'conda-test', 'permissions', value={'contents': 'write'}),
            "Conda Dry Run's conda-build asking another scope": setting(
                'conda-dry-run.yml', 'jobs', 'conda-build', 'permissions', 'actions', value='read'),
            "Create Release's gate granting nothing": setting(
                'create-release.yml', 'jobs', 'unit-tests', 'permissions', value={'contents': 'none'}),
        })

    def test_the_coverage_comment_job_writes_pull_requests_alone(self) -> None:
        jobs = workflow('coverage-comment.yml')['jobs']
        self.assertEqual(set(jobs), {'comment'})
        self.assertEqual(jobs['comment']['permissions'], {'actions': 'read', 'pull-requests': 'write'})


class TestUntrustedInput(unittest.TestCase):
    """What a pull request supplies stays data."""

    def setUp(self) -> None:
        workflow('unit-tests.yml')  # skips the test, not each subtest, without .github/

    def test_no_run_splices_an_expression(self) -> None:
        for name, job_id, step in all_steps():
            if 'run' in step:
                with self.subTest(workflow=name, job=job_id, step=step.get('name') or step['run'][:40]):
                    self.assertIsNone(EXPRESSION.search(step['run']))

    def test_no_checkout_persists_its_token(self) -> None:
        found = 0
        for name, job_id, step in all_steps():
            if str(step.get('uses', '')).startswith('actions/checkout@'):
                found += 1
                with self.subTest(workflow=name, job=job_id):
                    self.assertIs(step.get('with', {}).get('persist-credentials'), False)
        self.assertTrue(found)

    def test_only_the_listed_ones_run_on_pull_request_target(self) -> None:
        for name in names():
            with self.subTest(workflow=name):
                self.assertIs('pull_request_target' in workflow(name)['on'], name in PULL_REQUEST_TARGET)

    def test_coverage_comment_runs_after_unit_tests_and_checks_out_nothing(self) -> None:
        spec = workflow('coverage-comment.yml')
        self.assertEqual(spec['on'], {'workflow_run': {'workflows': ['Unit Tests'], 'types': ['completed']}})
        self.assertEqual(workflow('unit-tests.yml')['name'], 'Unit Tests')
        (step,) = spec['jobs']['comment']['steps']
        self.assertNotIn('uses', step)
        self.assertEqual(spec['jobs']['comment']['if'], "${{ github.event.workflow_run.event == 'pull_request' "
                                                        "&& github.event.workflow_run.conclusion != 'cancelled' }}")

    def test_coverage_comment_takes_the_pr_from_the_api_and_edits_its_own_comment(self) -> None:
        (step,) = workflow('coverage-comment.yml')['jobs']['comment']['steps']
        run = step['run']
        self.assertTrue(run.startswith('set -eu\n'))
        self.assertIn('*[!0-9]*|\'\') echo "::notice::No open PR', run)
        # A run whose coverage job uploaded nothing posts nothing, and stays green.
        self.assertIn('if ! gh run download "$RUN_ID" --repo "$REPO" --pattern \'coverage-summary-*\' --dir "$dir"; '
                      'then\n  echo "::notice::Run $RUN_ID uploaded no coverage-summary artifact (the coverage job did '
                      'not get that far)."\n  exit 0\nfi\n', run)
        # Once in the rendered body and once in the lookup that finds it again.
        self.assertEqual(run.count(MARKER), 2)
        self.assertIn('select(.user.login == "github-actions[bot]"', run)

    @unittest.skipIf(shutil.which('bash') is None or os.name == 'nt', 'needs bash and a POSIX shell')
    def test_coverage_comment_stops_on_a_head_sha_or_run_attempt_of_another_shape(self) -> None:
        """Each guard reads its own variable, before the first ``gh`` call puts either in a query."""
        (step,) = workflow('coverage-comment.yml')['jobs']['comment']['steps']
        first = re.search(r'^[^#\n]*\bgh ', step['run'], re.MULTILINE)
        self.assertIsNotNone(first)
        guards = step['run'][:first.start()]
        # The step's other variables are set too, as the runner sets them.
        env = {'PATH': os.environ.get('PATH', ''), 'LC_ALL': 'C', **{name: 'x' for name in step['env']},
               'RUN_ID': '7', 'RUN_ATTEMPT': '2', 'HEAD_SHA': '0123456789abcdef' * 2 + '01234567'}
        cases = [({}, 0, '')]
        cases += [({'HEAD_SHA': sha}, 1, '::error::unexpected head sha\n') for sha in ('', 'zz', 'ABCDEF', '"; id')]
        cases += [({'RUN_ATTEMPT': attempt}, 1, '::error::unexpected run attempt\n') for attempt in ('', '1x', '-1')]
        for change, status, output in cases:
            with self.subTest(**change):
                done = subprocess.run(bash_argv('-e', '-c', guards), env={**env, **change},  # nosec: B603 B607
                                      capture_output=True, text=True, check=False, timeout=30)
                self.assertEqual((done.returncode, done.stdout), (status, output), done.stderr)

    @unittest.skipIf(shutil.which('jq') is None or shutil.which('bash') is None or os.name == 'nt',
                     'needs jq, bash and a POSIX shell')
    def test_coverage_comment_comments_on_the_open_pr_whose_head_is_the_runs(self) -> None:
        """The step under ``bash -e``, as a step with no ``shell:`` runs, against :data:`tests._bash.FAKE_GH`.

        The API lists the open pull requests from the run's head branch, and the step takes the number of the one at
        the run's head sha. It edits the comment it posted for an earlier run rather than posting another.
        """
        (step,) = workflow('coverage-comment.yml')['jobs']['comment']['steps']
        self.assertNotIn('shell', step)
        repo, head, older = 'JarryShaw/lorem', '0123456789abcdef' * 2 + '01234567', 'fedcba98' * 5
        tmp = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(prefix='lorem-137-')))
        (tmp / 'bin').mkdir()
        for name, source in (('gh', FAKE_GH), ('python3', f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -B "$@"\n')):
            (tmp / 'bin' / name).write_text(source, encoding='utf-8')
            (tmp / 'bin' / name).chmod(0o755)
        summary = tmp / 'artifacts' / 'coverage-summary-1' / 'coverage-summary.json'
        summary.parent.mkdir(parents=True)
        summary.write_text(json.dumps({'tests': 'success', 'total': 100.0, 'python': '3.15',
                                       'modules': [['lorem/__init__.py', 10, 0, 4, 0, 100.0]]}), encoding='utf-8')
        replies, runner, calls = tmp / 'replies', tmp / 'runner', tmp / 'calls'
        replies.mkdir()
        runner.mkdir()
        prefix = f'repos_{repo.replace("/", "_")}'
        (replies / f'POST-{prefix}_issues_7_comments.json').write_text('{}', encoding='utf-8')
        (replies / f'PATCH-{prefix}_issues_comments_2718281828.json').write_text('{}', encoding='utf-8')
        jq = os.path.dirname(shutil.which('jq') or '')
        env = {**{name: 'x' for name in step['env']}, 'PATH': f'{tmp / "bin"}:{jq}:/usr/bin:/bin', 'LC_ALL': 'C',
               'REPO': repo, 'RUN_ID': '51336728506', 'RUN_ATTEMPT': '1', 'RUN_CONCLUSION': 'success',
               'HEAD_SHA': head, 'HEAD_OWNER': 'octo', 'HEAD_BRANCH': 'feature', 'RUNNER_TEMP': str(runner),
               'CALLS': str(calls), 'REPLIES': str(replies), 'ARTIFACTS': str(tmp / 'artifacts')}
        pull = {'number': 7, 'id': 3141592653, 'state': 'open', 'head': {'label': 'octo:feature', 'sha': head}}
        lookup = f'api -X GET repos/{repo}/pulls -f state=open -f head=octo:feature'
        commented = [lookup,
                     f'run download 51336728506 --repo {repo} --pattern coverage-summary-* --dir {runner}/coverage',
                     f'api --paginate repos/{repo}/issues/7/comments',
                     f'api -X POST repos/{repo}/issues/7/comments -F body=@{runner}/body.md']
        edited = [*commented[:3], f'api -X PATCH repos/{repo}/issues/comments/2718281828 -F body=@{runner}/body.md']
        # For `None`, the comments are built from the body the case before posted: a reader's quote of it, another
        # bot report and the bot's own.
        for case, pulls, comments, made in (
                ('at the head', [pull], [], commented),
                ('commented before', [pull], None, edited),
                ('at an older sha', [{**pull, 'head': {**pull['head'], 'sha': older}}], [], [lookup]),
                ('none open', [], [], [lookup])):
            with self.subTest(case=case):
                if comments is None:
                    body = (runner / 'body.md').read_text(encoding='utf-8')
                    comments = [{'id': 1, 'user': {'login': 'octo'}, 'body': f'> {body}'},
                                {'id': 2, 'user': {'login': 'github-actions[bot]'}, 'body': 'Another report'},
                                {'id': 2718281828, 'user': {'login': 'github-actions[bot]'}, 'body': body}]
                (replies / f'GET-{prefix}_issues_7_comments.json').write_text(json.dumps(comments), encoding='utf-8')
                (replies / f'GET-{prefix}_pulls.json').write_text(json.dumps(pulls), encoding='utf-8')
                calls.write_text('', encoding='utf-8')
                argv = bash_argv('-e', '-c', step['run'], executable=str(shutil.which('bash')))
                done = subprocess.run(argv, env=env, capture_output=True, text=True, check=False,  # nosec: B603
                                      timeout=60)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                # Each call's --jq is the step's own, which the stand-in applies.
                lines = calls.read_text(encoding='utf-8').splitlines()
                self.assertEqual([call.partition(' --jq ')[0] for call in lines], made)
                notice = f'::notice::No open PR has {head} as its head; nothing to comment on.\n'
                self.assertEqual(done.stdout, '' if len(made) > 1 else notice)
        # A run whose coverage job uploaded nothing: the download fails, and the step posts nothing.
        del env['ARTIFACTS']
        calls.write_text('', encoding='utf-8')
        (replies / f'GET-{prefix}_pulls.json').write_text(json.dumps([pull]), encoding='utf-8')
        argv = bash_argv('-e', '-c', step['run'], executable=str(shutil.which('bash')))
        done = subprocess.run(argv, env=env, capture_output=True, text=True, check=False, timeout=60)  # nosec: B603
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual([call.partition(' --jq ')[0] for call in calls.read_text(encoding='utf-8').splitlines()],
                         commented[:2])
        self.assertEqual(done.stdout, '::notice::Run 51336728506 uploaded no coverage-summary artifact '
                                      '(the coverage job did not get that far).\n')

    def test_the_artifacts_reach_coverage_comment_by_name(self) -> None:
        steps = workflow('unit-tests.yml')['jobs']['coverage']['steps']
        uploads = {step['with']['name']: step['with']['path'] for step in steps
                   if str(step.get('uses', '')).startswith('actions/upload-artifact@')}
        self.assertEqual(uploads['coverage-summary-${{ github.run_attempt }}'],
                         'coverage-comment/coverage-summary.json')
        self.assertIn('coverage-html', uploads)


class TestConcurrencyAndCaps(unittest.TestCase):
    """Unit Tests', Python Compatibility's and Coverage Comment's runs supersede each other only
    on a pull request, and no job runs uncapped."""

    def test_only_a_pull_requests_runs_are_superseded(self) -> None:
        """GitHub cancels a *pending* run whenever a newer one joins its group, so a push keys on its run."""
        group = workflow('coverage-comment.yml')['concurrency']
        self.assertIs(group['cancel-in-progress'], False)
        self.assertTrue(group['group'].rstrip().endswith('github.event.workflow_run.id }}'))
        for name, prefix in (('unit-tests.yml', 'unit-tests-${{ github.workflow }}-'),
                             ('python-compatibility.yml', 'python-compatibility-')):
            with self.subTest(workflow=name):
                self.assertEqual(workflow(name)['concurrency'], {
                    'group': prefix + "${{ github.event_name == 'pull_request' && github.ref || github.run_id }}",
                    'cancel-in-progress': "${{ github.event_name == 'pull_request' }}",
                })

    def test_every_job_is_capped(self) -> None:
        """A call of a reusable workflow cannot take ``timeout-minutes``, so it calls a file here held to this test."""
        found, calls = names(), 0
        for name in found:
            jobs = workflow(name)['jobs']
            with self.subTest(workflow=name):
                self.assertEqual(uncapped(jobs), [])
            for job_id, job in jobs.items():
                if 'uses' in job:
                    calls += 1
                    with self.subTest(workflow=name, job=job_id):
                        self.assertTrue(job['uses'].startswith(LOCAL), job['uses'])
                        self.assertIn(job['uses'].removeprefix(LOCAL), found, 'the called workflow file does not exist')
        self.assertTrue(calls)

    def test_the_cap_check_exempts_a_call_alone(self) -> None:
        jobs = {
            'call': {'uses': f'{LOCAL}unit-tests.yml', 'with': {'gate-only': True}},
            'capped': {'runs-on': 'ubuntu-latest', 'timeout-minutes': 5, 'steps': [{'run': 'true'}]},
            'uncapped': {'runs-on': 'ubuntu-latest', 'steps': [{'run': 'true'}]},
            'gate': {'runs-on': 'ubuntu-latest', 'steps': [{'run': 'true'}]},
            'quoted-cap': {'runs-on': 'ubuntu-latest', 'timeout-minutes': '5', 'steps': [{'run': 'true'}]},
        }
        self.assertEqual(uncapped(jobs), ['uncapped', 'gate', 'quoted-cap'])


class TestNoThirdPartyCodeAfterTheDeployKey(unittest.TestCase):
    """Every step after one loading the deploy key runs a first-party action, or none."""

    def setUp(self) -> None:
        workflow('unit-tests.yml')  # skips the test, not each subtest, without .github/

    def test_the_rule_holds(self) -> None:
        self.assertEqual(key_problems(specs()), [])

    def test_the_scan_finds_the_jobs_that_push_with_the_key(self) -> None:
        """Not vacuous: Create Release's ``tag`` and Sync Develop's ``merge`` load it, at the step that does."""
        found = specs()
        loads = keyed(found)
        self.assertLessEqual(set(KEYED), set(loads))
        for (name, job_id), before in KEYED.items():
            with self.subTest(workflow=name, job=job_id):
                steps, first = found[name]['jobs'][job_id]['steps'], loads[(name, job_id)]
                self.assertEqual([step.get('name') for step in steps[:first + 1]], [*before, KEY_STEP])
                self.assertTrue(steps[first]['uses'].startswith(DEPLOY_KEY_ACTION))
                self.assertEqual([step['env'] for step in steps[:len(before)]], [DEPLOY_CHECK_ENV] * len(before))

    def test_a_presence_check_alone_loads_nothing(self) -> None:
        """Its ``env:`` exactly :data:`DEPLOY_CHECK_ENV`, and nothing else in the step reading the key."""
        self.assertTrue(presence_check({'name': DEPLOY_CHECK, 'id': 'key', 'env': DEPLOY_CHECK_ENV, 'run': 'true'}))
        key = '${{ secrets.LOREM_ACTIONS_DEPLOY_KEY }}'
        for label, step in (
                ('the key itself', {'env': {'KEY_SET': key}}),
                ('another variable beside it', {'env': {**DEPLOY_CHECK_ENV, 'KEY': key}}),
                ('the key in its run', {'env': DEPLOY_CHECK_ENV, 'run': f'echo "{key}"'}),
                ('every secret in its with', {'env': DEPLOY_CHECK_ENV, 'with': {'all': '${{ toJSON(secrets) }}'}}),
                ('no env', {'run': 'true'})):
            with self.subTest(step=label):
                self.assertFalse(presence_check(step))

    def test_first_party_actions_and_scripts_may_follow_the_key(self) -> None:
        found = specs()
        found['create-release.yml']['jobs']['tag']['steps'] += [
            {'uses': f'actions/cache@{"0" * 40}'}, {'uses': './.github/actions/local'}, {'run': 'git push'}]
        self.assertEqual(key_problems(found), [])

    def test_each_fault_is_caught(self) -> None:
        def after(name: str, job_id: str, uses: str, index: int = -1) -> Callable[[dict[str, dict[str, Any]]], None]:
            """A step running ``uses`` at ``index`` of the job's steps, or last."""
            def mutate(found: dict[str, dict[str, Any]]) -> None:
                steps = found[name]['jobs'][job_id]['steps']
                steps.insert(len(steps) if index < 0 else index, {'uses': uses})
            return mutate

        def loaded(load: dict[str, Any]) -> Callable[[dict[str, dict[str, Any]]], None]:
            """A job of Lint loading the key in ``load``, then running a third-party action."""
            return setting('lint.yml', 'jobs', 'probe', value={'runs-on': 'ubuntu-latest', 'steps': [
                {'uses': f'actions/checkout@{"0" * 40}'}, load, {'uses': f'some/action@{"0" * 40}'}]})

        caught(self, key_problems, {
            "a third-party action after Create Release's key": after(
                'create-release.yml', 'tag', f'tj-actions/verify-changed-files@{"0" * 40}'),
            "a container image after Sync Develop's key": after('sync-develop.yml', 'merge', 'docker://alpine:3.20'),
            'the key loaded by the agent elsewhere': loaded({'uses': f'{DEPLOY_KEY_ACTION}{"0" * 40}'}),
            'the key read by a script': loaded({'run': 'ssh-add -', 'env': {
                'KEY': '${{ secrets.LOREM_ACTIONS_DEPLOY_KEY }}'}}),
            'the key read by index in lower case': loaded({'run': 'ssh-add -', 'env': {
                'KEY': "${{ secrets['lorem_actions_deploy_key'] }}"}}),
            'every secret read by a script': loaded({'run': 'true', 'env': {'ALL': '${{ toJSON(secrets) }}'}}),
            "Sync Develop's check reading the key itself": setting(
                'sync-develop.yml', 'jobs', 'merge', 'steps', 0, 'env', 'KEY_SET',
                value='${{ secrets.LOREM_ACTIONS_DEPLOY_KEY }}'),
            "Sync Develop's check reading the key beside the comparison": setting(
                'sync-develop.yml', 'jobs', 'merge', 'steps', 0, 'env', 'KEY',
                value='${{ secrets.LOREM_ACTIONS_DEPLOY_KEY }}'),
            "a third-party action next after Sync Develop's agent": after(
                'sync-develop.yml', 'merge', f'some/action@{"0" * 40}', 2),
        })


class TestPathFilters(unittest.TestCase):
    """docs.github.com, "Handling skipped but required checks": a workflow a path filter skips leaves its
    checks pending, so a pull request that requires them cannot merge."""

    def setUp(self) -> None:
        workflow('unit-tests.yml')  # skips the test, not each subtest, without .github/

    def test_the_rule_holds(self) -> None:
        self.assertEqual(filter_problems(specs()), [])

    def test_the_required_workflows_emit_the_rulesets_checks(self) -> None:
        for name, (job_id, check) in REQUIRED.items():
            with self.subTest(workflow=name):
                self.assertTrue(workflow(name)['jobs'][job_id]['name'].startswith(check))

    def test_the_scan_finds_the_filtered_workflows(self) -> None:
        """Not vacuous: each of :data:`FILTERED` filters its pull requests, and none is required."""
        found = specs()
        for name in FILTERED:
            with self.subTest(workflow=name):
                self.assertNotIn(name, REQUIRED)
                self.assertTrue(PATH_FILTERS & set(triggers(found[name])['pull_request']))

    def test_each_fault_is_caught(self) -> None:
        caught(self, filter_problems, {
            "Unit Tests' pull requests skipping docs": setting(
                'unit-tests.yml', 'on', 'pull_request', 'paths-ignore', value=['docs/**']),
            "Python Compatibility's pushes filtered": setting(
                'python-compatibility.yml', 'on', 'push', 'paths', value=['lorem/**']),
            "Lint's pull requests filtered": setting('lint.yml', 'on', 'pull_request', 'paths', value=['**.py']),
            "CodeQL's pushes filtered": setting('codeql-analysis.yml', 'on', 'push', 'paths-ignore', value=['docs/**']),
            "Sync Develop's push filtered": setting('sync-develop.yml', 'on', 'push', 'paths', value=['lorem/**']),
        })


class TestBranchFiltersAndDispatch(unittest.TestCase):
    """Where the required workflows run, and that a scheduled one can be started by hand."""

    def setUp(self) -> None:
        workflow('unit-tests.yml')  # skips the test, not each subtest, without .github/

    def test_the_branch_filters_hold(self) -> None:
        self.assertEqual(branch_problems(specs()), [])

    def test_each_scheduled_workflow_can_be_started_by_hand(self) -> None:
        self.assertEqual(dispatch_problems(specs()), [])

    def test_the_scan_finds_the_scheduled_workflows(self) -> None:
        found = specs()
        scheduled = {name for name, spec in found.items() if 'schedule' in triggers(spec)}
        self.assertLessEqual({*EXEMPT, 'cron-issue-pr-kinds.yml', 'cron-python-versions.yml', 'deploy-pages.yml',
                              'lint.yml', 'project-status.yml'}, scheduled)

    def test_each_branch_fault_is_caught(self) -> None:
        caught(self, branch_problems, {
            "Unit Tests' pushes to main alone": setting('unit-tests.yml', 'on', 'push', 'branches', value=['main']),
            "Unit Tests' pull requests by branches-ignore": setting(
                'unit-tests.yml', 'on', 'pull_request', value={'branches-ignore': ['gh-pages']}),
            "Python Compatibility's pull requests into any branch": setting(
                'python-compatibility.yml', 'on', 'pull_request', 'branches', value=None),
            'Python Compatibility off pushes': setting('python-compatibility.yml', 'on', 'push', value=None),
            'Lint on pushes as well': setting('lint.yml', 'on', 'push', value={'branches': BRANCHES}),
            "Lint's pull requests into a third branch": setting(
                'lint.yml', 'on', 'pull_request', 'branches', value=[*BRANCHES, 'stable']),
        })

    def test_each_dispatch_fault_is_caught(self) -> None:
        caught(self, dispatch_problems, {
            "Lint's manual run dropped": setting('lint.yml', 'on', 'workflow_dispatch', value=None),
            "Project Status' manual run dropped": setting('project-status.yml', 'on', 'workflow_dispatch', value=None),
            'a scheduled workflow added with no manual run': lambda found: found.update(
                {'late.yml': {'on': {'schedule': [{'cron': '0 0 * * 0'}]}, 'jobs': {}}}),
            'CodeQL exempt but off pull requests': setting('codeql-analysis.yml', 'on', 'pull_request', value=None),
            'Python Compatibility exempt but gone': lambda found: found.pop('python-compatibility.yml'),
        })


if __name__ == '__main__':
    unittest.main()
