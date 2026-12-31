# -*- coding: utf-8 -*-
"""#137: :file:`.github/workflows/cron-python-versions.yml`, which runs :file:`util/update_python_versions.py` weekly.

* :class:`TestTheWorkflow` pins its triggers and jobs: ``detect`` recomputes with no
  secret and a read-only token and runs the audit, ``pr`` pushes the proposal with
  the release App's token from ``release-app`` on ``main`` alone, and
  ``discussion`` posts ``detect``'s report.
* :class:`TestTheGuard` walks a run on ``main`` with a change to propose, without the
  release App's client id or its key, through :func:`guard_problems`: either way the
  run says which is missing and mints no token. Its fault rows break each half.

:mod:`tests.project.test_ci_python_versions` and :mod:`tests.project.test_update_python_versions`
drive the script itself. Every test reads :file:`.github/` with PyYAML, which the test legs do not
install and the source distribution does not ship, so each skips there. Ported from DictDumper's.

"""

from __future__ import annotations

#: Test tier (#172): reads Python Versions' workflow and runs its guard's steps, a question about the tree.
__tier__ = 'LATEST'

import importlib.util
import os
import pathlib
import re
import shutil
import subprocess  # nosec: B404
import tempfile
import unittest
from typing import TYPE_CHECKING

from tests import _workflows
from tests._bash import bash_argv
from tests._workflows import evaluate_condition

if TYPE_CHECKING:
    from collections.abc import Callable
    from types import ModuleType
    from typing import Any

ROOT = _workflows.ROOT
SCRIPT = ROOT / 'util' / 'update_python_versions.py'
WORKFLOW = 'cron-python-versions.yml'
BASH = shutil.which('bash')

#: ``pr``'s first step, which every later one waits on, and the env it reads the key's presence through.
CHECK_STEP = "Check for the release App's key"
CHECK_ENV = {'KEY_SET': "${{ secrets.RELEASE_APP_PRIVATE_KEY != '' }}"}
#: ``pr``'s step minting the release App's token.
MINT_STEP = "Mint the release App's token"
#: A client id and a key of the release App.
CLIENT, KEY = 'Iv23example', 'a private key'
#: ``detect``'s step saying why no pull request opens, and its step writing the run report.
WARN, REPORT = 'Say why no pull request opens', 'Write the run report'
#: Each warning of the guard: its title, and the name its message says is missing.
NO_APP = ('No pull request without the release App', 'vars.RELEASE_APP_CLIENT_ID')
NO_KEY = ("No pull request without the release App's key", 'RELEASE_APP_PRIVATE_KEY')
#: A warning a step prints, by its title and its message.
WARNING = re.compile(r'^::warning title=(?P<title>[^:\n]*)::(?P<message>.*)$', re.M)
#: An expression of one context path: ``${{ vars.RELEASE_APP_CLIENT_ID }}``.
CONTEXT_PATH = re.compile(r'\$\{\{\s*(?P<path>[A-Za-z_][\w-]*(?:\.[\w-]+)*)\s*\}\}')


def load_script() -> ModuleType:
    """:file:`util/update_python_versions.py`, which is a script and not a package."""
    spec = importlib.util.spec_from_file_location('update_python_versions', SCRIPT)
    assert spec is not None and spec.loader is not None  # nosec: B101
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


upv = load_script()


def checkout() -> None:
    """Skip the caller where :file:`.github/` is missing, as in the source distribution."""
    if not _workflows.WORKFLOWS.is_dir():
        raise unittest.SkipTest('.github/ is not shipped in the source distribution')


def named_step(job: dict[str, Any], name: str) -> dict[str, Any] | None:
    return next((entry for entry in job.get('steps') or [] if entry.get('name') == name), None)


def step_name(entry: dict[str, Any]) -> str:
    """A step's name, or the action it uses where it has none."""
    return entry.get('name') or str(entry.get('uses')).partition('@')[0]


def env_value(value: Any, context: dict[str, Any]) -> str:
    """An ``env`` entry as the runner sets it, for the forms these steps use.

    One context path gives that property's text, empty where it is missing; any other
    expression is a condition, ``true`` or ``false``; anything else is its own text.

    """
    text = '' if value is None else str(value).strip()
    path = CONTEXT_PATH.fullmatch(text)
    if path is not None:
        node: Any = context
        for part in path['path'].split('.'):
            node = node.get(part) if isinstance(node, dict) else None
        return '' if node is None else str(node)
    if text.startswith('${{') and text.endswith('}}'):
        return str(evaluate_condition(text, context)).lower()
    return text


def shell(run: str, env: dict[str, str]) -> tuple[int, str, dict[str, str]]:
    """``run`` as a step's :program:`bash` runs it, with ``env``: its exit status, what it prints and its outputs."""
    with tempfile.TemporaryDirectory() as tmp:
        output = pathlib.Path(tmp, 'output')
        output.write_text('', encoding='utf-8')
        result = subprocess.run(bash_argv('-eo', 'pipefail', '-c', run, executable=BASH),  # nosec: B603
                                env={'PATH': os.environ.get('PATH', ''), **env, 'GITHUB_OUTPUT': str(output)},
                                capture_output=True, text=True, check=False, timeout=30)
        written = output.read_text(encoding='utf-8')
    return result.returncode, result.stdout, dict(line.split('=', 1) for line in written.splitlines() if '=' in line)


def scheduled_run(spec: dict[str, Any], client: str, key: str,
                  publish: str = 'true') -> tuple[list[str], str, str]:
    """The guarded steps a run on ``main`` runs, what they print, and the ``APP`` its report reads.

    ``detect`` has a change to propose where ``publish`` is ``true``, and the App's
    ``client`` id and ``key`` are unset where empty. Of ``detect``'s steps,
    :data:`WARN` runs under :program:`bash` where its ``if:`` holds. Then ``pr``'s run:
    its key check under :program:`bash`, any other step only listed.

    """
    jobs = spec.get('jobs') or {}
    outputs = {'changed': publish, 'publish': publish}
    context: dict[str, Any] = {'github': {'ref': 'refs/heads/main'}, 'vars': {'RELEASE_APP_CLIENT_ID': client},
                               'secrets': {'RELEASE_APP_PRIVATE_KEY': key}, 'needs': {'detect': {'outputs': outputs}},
                               'steps': {'update': {'outputs': outputs}}}
    detect, pr = jobs.get('detect') or {}, jobs.get('pr') or {}
    ran: list[str] = []
    printed = ''
    warn = named_step(detect, WARN)
    if warn is not None and evaluate_condition(warn.get('if', 'true'), context):
        code, stdout, _ = shell(warn.get('run', ''), {})
        ran.append(WARN + (' (failed)' if code else ''))
        printed += stdout
    app = env_value(((named_step(detect, REPORT) or {}).get('env') or {}).get('APP'), context)
    if evaluate_condition(pr.get('if', 'true'), context):
        context['steps'] = {}
        for entry in pr.get('steps') or []:
            if not evaluate_condition(entry.get('if', 'true'), context):
                continue
            ran.append(step_name(entry))
            if entry.get('name') != CHECK_STEP:
                continue
            env = {name: env_value(value, context) for name, value in (entry.get('env') or {}).items()}
            code, stdout, written = shell(entry.get('run', ''), env)
            printed += stdout
            context['steps'][entry.get('id', '')] = {'outputs': written}
            if code:
                ran[-1] += ' (failed)'
                break
    return ran, printed, app


def guard_problems(spec: dict[str, Any]) -> list[str]:
    """Every way a run on ``main`` without the release App's client id or its key breaks the rule.

    With a change to propose: without the client id, ``detect`` warns, its report reads
    ``APP`` as ``false`` and ``pr`` skips; with it but no key, the key check warns and
    every step after it skips. Either way no step mints the token. With both, ``pr`` runs
    every step and nothing warns; with nothing to propose, nothing runs or warns. The key
    reaches its check as whether it is set, never itself.

    """
    pr = (spec.get('jobs') or {}).get('pr') or {}
    env = (named_step(pr, CHECK_STEP) or {}).get('env')
    found = [] if env == CHECK_ENV else [f"the key check's env is {env!r}, not whether the key is set"]
    every = [step_name(entry) for entry in pr.get('steps') or []]
    for client, key, publish, steps, warnings in ((CLIENT, KEY, 'true', every, []),
                                                  ('', KEY, 'true', [WARN], [NO_APP]),
                                                  (CLIENT, '', 'true', [CHECK_STEP], [NO_KEY]),
                                                  ('', '', 'true', [WARN], [NO_APP]),
                                                  ('', '', 'false', [], [])):
        missing = ' or '.join(name for (_, name), value in ((NO_APP, client), (NO_KEY, key)) if not value)
        given = f'without {missing}' if missing else 'with both'
        if publish != 'true':
            given += ', with nothing to propose'
        ran, printed, app = scheduled_run(spec, client, key, publish)
        if ran != steps:
            found.append(f'{given}, a run on main runs {ran}, not {steps}')
        said = [(match['title'], match['message']) for match in WARNING.finditer(printed)]
        if [title for title, _ in said] != [title for title, _ in warnings] or \
                any(name not in message for (_, message), (_, name) in zip(said, warnings)):
            found.append(f'{given}, a run on main warns {said}, not {warnings}')
        if app != ('true' if client else 'false'):
            found.append(f'{given}, the run report reads APP as {app!r}')
    return found


class TestTheWorkflow(unittest.TestCase):
    """:file:`.github/workflows/cron-python-versions.yml`."""

    def setUp(self) -> None:
        checkout()
        self.spec = _workflows.load(WORKFLOW)
        self.jobs = self.spec['jobs']

    def step(self, job: str, name: str) -> dict[str, Any]:
        return next(step for step in self.jobs[job]['steps'] if step.get('name') == name)

    def test_the_script_reads_and_writes_the_checkout_it_is_in(self) -> None:
        """The workflow runs it by path in the checkout, which ``main`` reads and writes unless told otherwise."""
        self.assertEqual(upv.ROOT, ROOT)

    def test_it_runs_weekly_or_on_dispatch_one_run_at_a_time(self) -> None:
        self.assertEqual(set(self.spec['on']), {'schedule', 'workflow_dispatch'})
        self.assertEqual(self.spec['concurrency'], {'group': 'python-versions', 'cancel-in-progress': False})
        self.assertEqual(set(self.jobs), {'detect', 'pr', 'discussion'})

    def test_detect_reads_with_no_secret_and_a_read_only_token(self) -> None:
        job = self.jobs['detect']
        self.assertEqual(job['permissions'], {'contents': 'read', 'pull-requests': 'read'})
        self.assertNotIn('environment', job)
        self.assertEqual(_workflows.job_reads(self.spec, 'detect'), {'github.token'})
        update = self.step('detect', 'Recompute the Python versions')
        self.assertEqual(update['run'].split(), [
            'python', 'util/update_python_versions.py', 'update', '--write', '--out', '"$RUNNER_TEMP/proposal"',
            '--proposal-branch', upv.BRANCH, '--github-output'])
        # For gh: the pull request's state, and the bot's login by the id `pr` reads too, as the App's
        # committer (#193).
        self.assertEqual(update['env'], {'GH_TOKEN': '${{ github.token }}',
                                         'APP_BOT_ID': '${{ vars.RELEASE_APP_BOT_ID }}'})
        self.assertEqual(update['env']['APP_BOT_ID'],
                         self.step('pr', 'Push the proposal and open or update its pull request')['env']['APP_BOT_ID'])

    def test_a_read_outside_a_step_or_not_by_name_is_caught(self) -> None:
        """Each of :data:`tests._workflows.FORMS` in ``detect``, beside a token spent as text, and what it is named."""
        for where, value, name in _workflows.FORMS:
            with self.subTest(where=where, value=value):
                spec = _workflows.load(WORKFLOW)
                job = spec['jobs']['detect']
                run = next(step for step in job['steps'] if step.get('name') == 'Recompute the Python versions')
                run['env']['GH_TOKEN'] = 'token'
                target = {'workflow': spec, 'job': job, 'step': run}[where]
                target.setdefault('env', {})['LEAK'] = value
                self.assertEqual(_workflows.job_reads(spec, 'detect'), {name})

    def test_the_audit_runs_the_scripts_modules_and_never_stops_the_proposal(self) -> None:
        audit = self.step('detect', 'Run the audit tests')
        self.assertIs(audit['continue-on-error'], True)
        self.assertEqual(audit['shell'], 'bash')
        words = audit['run'].split()
        self.assertEqual(words[:4], ['python', '-m', 'unittest', '-v'])
        self.assertEqual(tuple(words[4:4 + len(upv.AUDIT)]), upv.AUDIT)
        for module in upv.AUDIT:
            with self.subTest(module=module):
                self.assertTrue((ROOT / (module.replace('.', '/') + '.py')).is_file())

    def test_the_report_steps_come_last_and_never_fail_the_job(self) -> None:
        steps = self.jobs['detect']['steps']
        self.assertEqual([step.get('name') for step in steps[-2:]], ['Write the run report', 'Upload the run report'])
        for step in steps[-2:]:
            with self.subTest(step=step['name']):
                self.assertIs(step['continue-on-error'], True)
                self.assertEqual(step['if'], '${{ !cancelled() }}')

    def test_detect_proposes_a_change_and_fails_an_unchanged_trees_audit(self) -> None:
        steps = {step.get('name'): step.get('if') for step in self.jobs['detect']['steps']}
        self.assertEqual(steps['Write the pull request body'], "${{ steps.update.outputs.changed == 'true' }}")
        self.assertEqual(steps['Upload the proposal'], "${{ steps.update.outputs.publish == 'true' }}")
        self.assertEqual(steps['Fail on a failing audit of an unchanged tree'],
                         "${{ steps.update.outputs.changed != 'true' && steps.audit.outcome == 'failure' }}")

    def test_detect_hands_on_its_outputs_and_no_others(self) -> None:
        outputs = self.jobs['detect']['outputs']
        # `report-attempt`, the attempt whose report `discussion` posts, is an expression of its own.
        self.assertEqual(set(outputs), {'changed', 'publish', 'status', 'report-attempt'})
        self.assertEqual({key: value for key, value in outputs.items() if key != 'report-attempt'},
                         {'changed': '${{ steps.update.outputs.changed }}',
                          'publish': '${{ steps.update.outputs.publish }}',
                          'status': '${{ steps.run-report.outputs.status }}'})

    def test_pr_runs_in_release_app_on_main_only_with_its_own_token(self) -> None:
        job = self.jobs['pr']
        self.assertEqual(job['needs'], 'detect')
        self.assertEqual(job['environment'], 'release-app')
        self.assertEqual(job['permissions'], {'actions': 'read'})
        for clause in ("needs.detect.outputs.publish == 'true'", "vars.RELEASE_APP_CLIENT_ID != ''",
                       "github.ref == 'refs/heads/main'"):
            self.assertIn(clause, job['if'])

    def test_every_step_of_pr_waits_on_the_key_check(self) -> None:
        first, *rest = self.jobs['pr']['steps']
        self.assertEqual((first['name'], first['id']), (CHECK_STEP, 'key'))
        self.assertEqual(first['env'], CHECK_ENV)
        for step in rest:
            with self.subTest(step=step.get('name') or step['uses']):
                self.assertEqual(step['if'], "${{ steps.key.outputs.set == 'true' }}")

    def test_the_mint_step_asks_for_contents_and_pull_requests_alone(self) -> None:
        mint = self.step('pr', MINT_STEP)
        self.assertTrue(_workflows.pinned(mint['uses'], 'actions/create-github-app-token'))
        self.assertEqual(_workflows.versions(WORKFLOW, 'actions/create-github-app-token'), ['v3.5.0'])
        self.assertEqual(mint['id'], 'app')
        self.assertEqual(mint['with'], {'client-id': '${{ vars.RELEASE_APP_CLIENT_ID }}',
                                        'private-key': '${{ secrets.RELEASE_APP_PRIVATE_KEY }}',
                                        'permission-contents': 'write', 'permission-pull-requests': 'write'})
        self.assertEqual(_workflows.secret_readers(self.spec), [f'pr: {CHECK_STEP}', f'pr: {MINT_STEP}'])

    def test_the_push_hands_git_the_token_through_gh(self) -> None:
        checkout_step = next(step for step in self.jobs['pr']['steps']
                             if str(step.get('uses', '')).startswith('actions/checkout@'))
        self.assertEqual(checkout_step['with'], {'ref': '${{ github.sha }}', 'fetch-depth': 0,
                                                 'token': '${{ steps.app.outputs.token }}',
                                                 'persist-credentials': False})
        push = self.step('pr', 'Push the proposal and open or update its pull request')
        self.assertEqual(push['run'].split('\n')[:2], [
            'gh auth setup-git', 'python3 util/update_python_versions.py publish "$RUNNER_TEMP/proposal"'])
        self.assertEqual(push['env']['GH_TOKEN'], '${{ steps.app.outputs.token }}')

    def test_the_discussion_waits_on_detect_alone_and_posts_every_run(self) -> None:
        job = self.jobs['discussion']
        self.assertEqual(job['needs'], ['detect'])
        self.assertEqual(job['if'], "${{ always() && needs.detect.result != 'skipped' }}")
        run = self.step('discussion', 'Post the report to Discussions')['run']
        self.assertIn("--title 'cron-python-versions: Python version update report'", run)
        self.assertIn('--mode scheduled', run)
        self.assertEqual(self.spec['env'], {'REPORT_CATEGORY': 'CI reports'})


@unittest.skipIf(not BASH, 'needs bash on PATH')
class TestTheGuard(unittest.TestCase):
    """Without the release App's client id or its key, a run with a change to propose warns and mints no token."""

    def setUp(self) -> None:
        checkout()
        self.spec = _workflows.load(WORKFLOW)

    def test_the_guard_holds(self) -> None:
        self.assertEqual(guard_problems(self.spec), [])

    def test_each_fault_is_caught(self) -> None:
        def edit(job_id: str, name: str, changes: dict[str, Any]) -> Callable[[dict[str, Any]], None]:
            """Set ``changes`` on step ``name`` of ``job_id``, or on the job if ``name`` is empty; ``None`` drops."""
            def mutate(spec: dict[str, Any]) -> None:
                node = named_step(spec['jobs'][job_id], name) if name else spec['jobs'][job_id]
                assert node is not None, name  # nosec: B101
                for key, value in changes.items():
                    if value is None:
                        node.pop(key, None)
                    else:
                        node[key] = value
            return mutate

        def check_run(old: str, new: str) -> Callable[[dict[str, Any]], None]:
            """Replace ``old``, which the key check's script holds, by ``new``."""
            def mutate(spec: dict[str, Any]) -> None:
                node = named_step(spec['jobs']['pr'], CHECK_STEP)
                assert node is not None and old in node['run'], old  # nosec: B101
                node['run'] = node['run'].replace(old, new)
            return mutate

        def report_app(value: str) -> Callable[[dict[str, Any]], None]:
            def mutate(spec: dict[str, Any]) -> None:
                node = named_step(spec['jobs']['detect'], REPORT)
                assert node is not None, REPORT  # nosec: B101
                node['env']['APP'] = value
            return mutate

        def drop_warning(spec: dict[str, Any]) -> None:
            spec['jobs']['detect']['steps'].remove(named_step(spec['jobs']['detect'], WARN))

        written = 'echo "set=$KEY_SET" >> "$GITHUB_OUTPUT"'
        faults = {
            # The client id's half.
            'pr without the client id': edit('pr', '', {
                'if': "${{ needs.detect.outputs.publish == 'true' && github.ref == 'refs/heads/main' }}"}),
            'no warning without the client id': drop_warning,
            'the warning saying nothing': edit('detect', WARN, {'run': 'true'}),
            'the warning naming no variable': edit('detect', WARN, {
                'run': 'echo "::warning title=No pull request without the release App::Set up the App."'}),
            'the warning with nothing to propose': edit('detect', WARN, {
                'if': "${{ vars.RELEASE_APP_CLIENT_ID == '' }}"}),
            'the report told the App is set': report_app('true'),
            'the report given the client id itself': report_app('${{ vars.RELEASE_APP_CLIENT_ID }}'),
            # The key's half.
            "the key itself in the check's env": edit('pr', CHECK_STEP, {
                'env': {'KEY_SET': '${{ secrets.RELEASE_APP_PRIVATE_KEY }}'}}),
            'the check saying nothing': edit('pr', CHECK_STEP, {'run': written}),
            'the check passing without the key': check_run(written, 'echo "set=true" >> "$GITHUB_OUTPUT"'),
            'the check failing without the key': edit('pr', CHECK_STEP, {'run': f'{written}\n[ "$KEY_SET" = true ]'}),
            'the mint without the key': edit('pr', MINT_STEP, {'if': None}),
        }
        for fault, mutate in sorted(faults.items()):
            with self.subTest(fault=fault):
                spec = _workflows.load(WORKFLOW)
                mutate(spec)
                self.assertTrue(guard_problems(spec), fault)


if __name__ == '__main__':
    unittest.main()
