# -*- coding: utf-8 -*-
"""#137: a published release dispatches Project Status's reconcile.

A release can start the next line, but neither it nor its tag fires an ``issues``
event, and :file:`.github/workflows/project-status.yml` may run only on the events
its repository Actions policy lists (#131), which ``release`` is not.
So :file:`.github/workflows/project-status-on-release.yml` takes the ``release``
trigger and dispatches ``project-status.yml`` on ``main``.

* :class:`TestTheWorkflow` pins the trigger, the token, the job and the step, through
  :func:`problems`; its mutation rows show each check failing.
* :class:`TestTheStep` runs the step against a stand-in for :program:`gh`: one POST
  to the dispatch endpoint, and a refused one fails the step.
* :class:`TestTheDispatchedRun` holds Project Status to running that dispatch as a
  reconcile: no input to require, the reconcile concurrency group, and
  ``--reconcile`` from its step, which no item number reaches. It reads the group,
  ``ITEM`` and the step through :func:`~tests.project.test_project_status.scan`, so
  those checks run without PyYAML.
* :class:`TestThePolicy` holds the files the policy covers to the events it
  allows, and this file outside them.

The policy itself is a repository setting, which no test here can read, so
:data:`POLICY_FILES` and :data:`POLICY_EVENTS` are its scope and rule as #131 set
them, read with ``gh api repos/JarryShaw/lorem/actions/policies``. The tests reading
a workflow with PyYAML skip without it, and every test skips in the source
distribution, which ships no :file:`.github/`. Ported from DictDumper's.

"""

from __future__ import annotations

#: Test tier (#172): reads Project Status's workflows and runs their steps on a stand-in gh, on one interpreter.
__tier__ = 'LATEST'

import os
import pathlib
import re
import shutil
import subprocess  # nosec: B404
import sys
import tempfile
import unittest
from typing import TYPE_CHECKING

from tests import _workflows
from tests._bash import bash_argv
from tests.project.test_project_status import FAKE_GH, evaluate_expression, scan, workflow, workflow_text

if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import Any

ROOT = _workflows.ROOT
WORKFLOW = 'project-status-on-release.yml'
TARGET = 'project-status.yml'
STEP = 'Dispatch the Project Status reconcile'
#: The one call the step makes: Create a workflow dispatch event, on ``main``.
DISPATCH = ('gh api -X POST "repos/${GITHUB_REPOSITORY}/actions/workflows/project-status.yml/dispatches"'
            ' -f ref=main')
REPO = 'JarryShaw/lorem'
#: The workflows the Actions policy covers, by path.
POLICY_FILES = ('milestone.yml', 'project-status.yml')
#: The events it allows them.
POLICY_EVENTS = frozenset({'issues', 'pull_request_target', 'schedule', 'workflow_dispatch'})


def problems(spec: dict[str, Any]) -> list[str]:
    """Every way ``spec`` breaks the rule; empty where it holds."""
    found = []
    if spec.get('on') != {'release': {'types': ['published']}}:
        found.append(f"it runs on {spec.get('on')!r}, not a published release alone")
    if spec.get('permissions') != {}:
        found.append(f"GITHUB_TOKEN holds {spec.get('permissions')!r} by default, not nothing")
    if 'concurrency' in spec:
        # A group cancels its pending run when another joins, which would drop a dispatch.
        found.append(f"it joins the concurrency group {spec['concurrency']!r}")
    jobs = spec.get('jobs') or {}
    if sorted(jobs) != ['dispatch']:
        return found + [f'its jobs are {sorted(jobs)}, not dispatch alone']
    job = jobs['dispatch']
    if job.get('permissions') != {'actions': 'write'}:
        found.append(f"dispatch's GITHUB_TOKEN holds {job.get('permissions')!r}, not actions write")
    if 'if' in job or 'environment' in job:
        found.append('dispatch is conditional or names an environment')
    if not 0 < job.get('timeout-minutes', 0) <= 5:
        found.append(f"dispatch's cap is {job.get('timeout-minutes')!r} minutes, not at most 5")
    steps = job.get('steps') or []
    if [entry.get('name') for entry in steps] != [STEP]:
        return found + [f'its steps are {[entry.get("name") for entry in steps]}, not {STEP!r} alone']
    [only] = steps
    if 'uses' in only or 'if' in only:
        found.append('the step runs an action or is conditional')
    if only.get('env') != {'GH_TOKEN': '${{ github.token }}'}:
        found.append(f"the step spends {only.get('env')!r}, not GITHUB_TOKEN alone")
    if only.get('run') != DISPATCH:
        found.append(f"the step runs {only.get('run')!r}, not the dispatch of {TARGET} on main")
    text = repr(spec)
    for word in ('PROJECT_TOKEN', 'github.event', 'checkout'):
        if word in text:
            found.append(f'it names {word}')
    read = _workflows.job_reads(spec, 'dispatch')
    if read != {'github.token'}:
        found.append(f'it reads {sorted(read)}, not GITHUB_TOKEN alone')
    return found


class TestTheWorkflow(unittest.TestCase):

    def setUp(self) -> None:
        workflow(WORKFLOW)  # skips the test, not each subtest, without .github/

    def test_the_rule_holds(self) -> None:
        self.assertEqual(problems(workflow(WORKFLOW)), [])

    def test_each_mutation_is_caught(self) -> None:
        def setting(*path: str, value: Any) -> Callable[[dict[str, Any]], None]:
            def mutate(spec: dict[str, Any]) -> None:
                *parents, key = path
                for parent in parents:
                    spec = spec[parent]
                if value is None:
                    del spec[key]
                else:
                    spec[key] = value
            return mutate

        def in_step(*path: str, value: Any) -> Callable[[dict[str, Any]], None]:
            def mutate(spec: dict[str, Any]) -> None:
                setting(*path, value=value)(spec['jobs']['dispatch']['steps'][0])
            return mutate

        mutations = {
            'every release activity': setting('on', value={'release': None}),
            'released only, which skips a pre-release': setting('on', 'release', 'types', value=['released']),
            'a push trigger as well': setting('on', 'push', value={'branches': ['main']}),
            'a default write scope': setting('permissions', value={'actions': 'write'}),
            'a concurrency group': setting('concurrency', value={'group': 'x', 'cancel-in-progress': False}),
            'dispatch given contents write': setting('jobs', 'dispatch', 'permissions',
                                                     value={'actions': 'write', 'contents': 'write'}),
            'dispatch without actions write': setting('jobs', 'dispatch', 'permissions', value={}),
            'dispatch skipped for a pre-release': setting('jobs', 'dispatch', 'if',
                                                          value='${{ !github.event.release.prerelease }}'),
            'dispatch in an environment': setting('jobs', 'dispatch', 'environment', value='release-app'),
            'no cap on dispatch': setting('jobs', 'dispatch', 'timeout-minutes', value=None),
            'a second job': setting('jobs', 'probe', value={'runs-on': 'ubuntu-latest', 'steps': [{'run': 'true'}]}),
            'PROJECT_TOKEN in this run': in_step('env', 'GH_TOKEN', value='${{ secrets.PROJECT_TOKEN }}'),
            "a secret by index in the workflow's env": setting(
                'env', value={'LEAK': "${{ secrets['RELEASE_APP_PRIVATE_KEY'] }}"}),
            "every secret in dispatch's env": setting('jobs', 'dispatch', 'env',
                                                      value={'LEAK': '${{ toJSON(SECRETS) }}'}),
            "the run's context whole in dispatch's env": setting('jobs', 'dispatch', 'env',
                                                                 value={'LEAK': '${{ toJSON(github) }}'}),
            'the tag ref dispatched': in_step('run', value=DISPATCH.replace('ref=main', 'ref="$GITHUB_REF"')),
            'another workflow dispatched': in_step('run', value=DISPATCH.replace(TARGET, 'milestone.yml')),
            'a dispatch input from the payload': in_step(
                'run', value=DISPATCH + ' -f "inputs[tag]=${{ github.event.release.tag_name }}"'),
            # Each row below trips its check alone, where a row above may trip another with it.
            'dispatch made conditional': setting('jobs', 'dispatch', 'if', value='${{ always() }}'),
            'a cap over 5 minutes': setting('jobs', 'dispatch', 'timeout-minutes', value=6),
            'the step renamed': in_step('name', value='Dispatch'),
            'the step running an action': in_step('uses', value='actions/github-script@v7'),
            'the step made conditional': in_step('if', value='${{ always() }}'),
            "a second variable in the step's env": in_step('env', 'GH_REPO', value=REPO),
            'PROJECT_TOKEN in the name': setting('name', value='Project Status on Release, by PROJECT_TOKEN'),
            'the payload in the name': setting('name', value='Project Status on github.event.release'),
            'a checkout in the name': setting('name', value='Project Status on Release after a checkout'),
        }
        for label, mutate in sorted(mutations.items()):
            with self.subTest(mutation=label):
                spec = workflow(WORKFLOW)
                mutate(spec)
                self.assertTrue(problems(spec), label)


class _FakeGh(unittest.TestCase):
    """A ``gh`` and a ``python3`` on ``PATH`` that log their arguments, then run or exit."""

    #: The stand-in ``gh``'s source, or ``''`` for one that logs and exits ``$FAKE_GH_EXIT``.
    GH = ''

    def setUp(self) -> None:
        if os.name == 'nt' or shutil.which('bash') is None:  # pragma: no cover
            self.skipTest('the step is a bash script')
        self.tmp = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(prefix='lorem-137-')))
        self.bin = self.tmp / 'bin'
        self.bin.mkdir()
        self.log = self.tmp / 'calls.log'
        logger = ("import os, sys\n"
                  "with open(os.environ['FAKE_LOG'], 'a', encoding='utf-8') as log:\n"
                  "    log.write(os.path.basename(sys.argv[0])[:-3] + ' ' + ' '.join(sys.argv[1:]) + '\\n')\n"
                  "sys.exit(int(os.environ.get('FAKE_GH_EXIT', '0')))\n")
        (self.bin / 'gh.py').write_text(self.GH or logger, encoding='utf-8')
        (self.bin / 'python3.py').write_text(logger, encoding='utf-8')
        for name in ('gh', 'python3'):
            (self.bin / name).write_text(f'#!/bin/sh\nexec "{sys.executable}" "{self.bin / name}.py" "$@"\n',
                                         encoding='utf-8')
            (self.bin / name).chmod(0o755)
        env = {key: value for key, value in os.environ.items() if not key.startswith(('GITHUB_', 'GH_', 'PYTHON'))}
        self.env = dict(env, PATH=f'{self.bin}{os.pathsep}{env.get("PATH", "")}', GH_TOKEN='x',
                        FAKE_LOG=str(self.log), GITHUB_REPOSITORY=REPO)

    def run_script(self, script: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(bash_argv('-e', '-c', script), cwd=self.tmp,  # nosec: B603 B607
                              env=dict(self.env, **env), capture_output=True, text=True, check=False, timeout=60)

    def calls(self) -> list[str]:
        return self.log.read_text(encoding='utf-8').splitlines() if self.log.exists() else []


class TestTheStep(_FakeGh):
    """The step makes the one dispatch call, and fails when it is refused."""

    def script(self) -> str:
        return workflow(WORKFLOW)['jobs']['dispatch']['steps'][0]['run']

    def test_one_dispatch_of_project_status_on_main(self) -> None:
        result = self.run_script(self.script())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(),
                         [f'gh api -X POST repos/{REPO}/actions/workflows/{TARGET}/dispatches -f ref=main'])

    def test_a_refused_dispatch_fails_the_step(self) -> None:
        # So a release that moved nothing shows as a failed run, not a green one.
        result = self.run_script(self.script(), FAKE_GH_EXIT='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.calls()), 1)


class TestTheDispatchedRun(_FakeGh):
    """Project Status runs the dispatch as a reconcile, as it does a manual run."""

    GH = FAKE_GH

    def setUp(self) -> None:
        super().setUp()
        self.pairs = scan(workflow_text(TARGET))
        self.temp = self.tmp / 'runner-temp'
        self.temp.mkdir()

    def test_the_dispatch_names_a_workflow_it_can_start(self) -> None:
        # Create a workflow dispatch event needs the file to run on `workflow_dispatch`,
        # and one with a required input would refuse a dispatch giving none.
        [named] = re.findall(r'actions/workflows/([\w.-]+)/dispatches',
                             workflow(WORKFLOW)['jobs']['dispatch']['steps'][0]['run'])
        self.assertEqual(named, TARGET)
        self.assertIn('workflow_dispatch', workflow(TARGET)['on'])
        self.assertIsNone(workflow(TARGET)['on']['workflow_dispatch'])

    def test_the_reconcile_group(self) -> None:
        group = {path[1]: value for path, value in self.pairs if path[:1] == ('concurrency',)}['group']
        self.assertEqual(evaluate_expression(group, {'github.event_name': 'workflow_dispatch'}),
                         'project-status-reconcile')

    def item(self, context: dict[str, object]) -> str:
        [value] = [value for path, value in self.pairs if path[-2:] == ('env', 'ITEM')]
        item = evaluate_expression(value, context)
        return '' if item is None else str(item)

    def run_step(self, item: str) -> list[str]:
        [script] = [value for path, value in self.pairs if path[-1] == 'run']
        result = self.run_script(script, ITEM=item, SCRIPT_REF='0123abc', FAKE_REF='0123abc', FAKE_ROOT=str(ROOT),
                                 RUNNER_TEMP=str(self.temp))
        self.assertEqual(result.returncode, 0, result.stderr)
        return [call for call in self.calls() if call.startswith('python3 ')]

    def test_no_item_number_reaches_the_step(self) -> None:
        self.assertEqual(self.item({'github.event_name': 'workflow_dispatch'}), '')

    def test_the_step_reconciles(self) -> None:
        self.assertEqual(self.run_step(self.item({'github.event_name': 'workflow_dispatch'})),
                         [f'python3 {self.temp}/project_status.py --reconcile'])

    def test_an_item_event_is_not_a_reconcile(self) -> None:
        """The contrast that shows the step reads ``ITEM``."""
        item = self.item({'github.event_name': 'issues', 'github.event.issue.number': 7})
        self.assertEqual(self.run_step(item), [f'python3 {self.temp}/project_status.py --item 7'])


class TestThePolicy(unittest.TestCase):
    """The policy blocks a trigger it does not list, so ``release`` is taken outside its scope."""

    def setUp(self) -> None:
        workflow(WORKFLOW)  # skips the test, not each subtest, without .github/

    def test_the_covered_files_name_the_policy(self) -> None:
        for name in POLICY_FILES:
            with self.subTest(file=name):
                workflow(name)
                text = (_workflows.WORKFLOWS / name).read_text(encoding='utf-8')
                self.assertIn('(#131)', text)
                self.assertIn('The policy allows only the events it lists', ' '.join(text.replace('#', ' ').split()))

    def test_the_covered_files_run_on_allowed_events_alone(self) -> None:
        for name in POLICY_FILES:
            with self.subTest(file=name):
                self.assertLessEqual(set(workflow(name)['on']), POLICY_EVENTS)

    def test_release_is_taken_outside_the_scope(self) -> None:
        self.assertNotIn('release', POLICY_EVENTS)
        self.assertNotIn(WORKFLOW, POLICY_FILES)
        self.assertIn('release', workflow(WORKFLOW)['on'])


if __name__ == '__main__':
    unittest.main()
