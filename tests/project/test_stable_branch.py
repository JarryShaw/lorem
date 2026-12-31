# -*- coding: utf-8 -*-
"""#137: Stable Branch keeps ``stable`` at ``main``'s head, for Read the Docs's ``stable``.

Read the Docs builds ``stable`` from a branch of that name where one exists, rather
than from the newest release tag. :file:`.github/workflows/stable-branch.yml` runs
:file:`util/stable_branch.py` on every push to ``main`` and on dispatch, in
``release-app`` with the release App's token, which force-updates ``stable`` to
``main``'s head through the REST API, as Sync Develop moves ``sync/main``. It mirrors
whatever ``main`` holds, a pre-release included (#130).

* :class:`TestTheWorkflow` pins the triggers, the concurrency, the permissions, the
  ref and the release App's client id each job runs with, the token the write spends
  and the script it runs, through :func:`problems`; its mutation rows show each check
  failing.
* :class:`TestTheGuard` runs a push to ``main`` without the App's client id or its key,
  through :func:`guard_problems`: either way the run says which is missing and mints
  no token. Its fault rows break each half.
* :class:`TestTheScript` runs the script against a stand-in for :program:`gh`:
  ``stable`` created, moved or left alone, ``main`` read afresh rather than from the
  run, no other ref written, and a failed read or write.

:class:`tests.project.test_sync_develop.TestTheReleaseAppSteps` pins ``mirror``'s
environment, key check and mint step. :mod:`tests.project.test_sync_develop`,
:mod:`tests.project.test_sync_develop_script` and
:mod:`tests.project.test_cron_python_versions` hold the helpers it shares. The ruleset
on ``stable`` is a repository setting, which no test here can read. The workflow tests
read :file:`.github/` with PyYAML, so each skips without it, and in the source
distribution, which ships no :file:`.github/`. Ported from DictDumper's.

"""

from __future__ import annotations

#: Test tier (#172): reads Stable Branch, runs its guard's shell and drives util/stable_branch.py, on one interpreter.
__tier__ = 'LATEST'

import io
import os
import subprocess  # nosec: B404
import sys
import unittest
from typing import TYPE_CHECKING
from unittest import mock

from tests import _workflows
from tests.project.test_cron_python_versions import CLIENT, KEY, WARNING, named_step, shell, step_name
from tests.project.test_sync_develop import (BASH, CHECK_ENV, CHECK_STEP, MINT_STEP, RETRY, ROOT, evaluate_condition,
                                             workflow)
from tests.project.test_sync_develop_script import done, stable_branch

if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import Any

WORKFLOW = 'stable-branch.yml'
REPO = 'o/r'
MAIN = 'a' * 40
STEP = 'Mirror main to stable'
#: The refs the script reads and writes, and the paths that name them.
STABLE_REF = 'refs/heads/stable'
CREATE = f'repos/{REPO}/git/refs'
UPDATE = f'repos/{REPO}/git/refs/heads/stable'
#: The name of ``explain`` and of its one step, which say why ``mirror`` skips.
EXPLAIN = 'Say why stable is not mirrored'
#: Each warning of the guard: its title, and the name its message says is missing.
NO_APP = ('No stable mirror without the release App', 'vars.RELEASE_APP_CLIENT_ID')
NO_KEY = ("No stable mirror without the release App's key", 'RELEASE_APP_PRIVATE_KEY')
#: PyPCAPKit's ``if:`` on the mirror, which reads no client id.
ON_MAIN = "${{ github.ref == 'refs/heads/main' }}"


def problems(spec: dict[str, Any]) -> list[str]:
    """Every way ``spec`` breaks the rule; empty where it holds."""
    found = []
    if spec.get('on') != {'push': {'branches': ['main']}, 'workflow_dispatch': None}:
        found.append(f"it runs on {spec.get('on')!r}, not a push to main and dispatch")
    if spec.get('concurrency') != {'group': 'stable-branch', 'cancel-in-progress': False}:
        found.append(f"its concurrency is {spec.get('concurrency')!r}, not one queued group that cancels nothing")
    if spec.get('permissions') != {}:
        found.append(f"GITHUB_TOKEN holds {spec.get('permissions')!r} by default, not nothing")
    jobs = spec.get('jobs') or {}
    if sorted(jobs) != ['explain', 'mirror']:
        return found + [f'its jobs are {sorted(jobs)}, not mirror and explain']
    job, explain = jobs['mirror'], jobs['explain']
    if job.get('permissions') != {'contents': 'read'}:
        found.append(f"mirror's GITHUB_TOKEN holds {job.get('permissions')!r}, not contents read")
    if job.get('environment') != 'release-app':
        found.append(f"mirror names {job.get('environment')!r}, not release-app")
    if not 0 < job.get('timeout-minutes', 0) <= 5:
        found.append(f"mirror's cap is {job.get('timeout-minutes')!r} minutes, not at most 5")
    # mirror runs on main with the release App's client id, explain there without it.
    for ref, on_main in (('refs/heads/main', True), ('refs/heads/develop', False), ('refs/heads/feat/x', False),
                         (STABLE_REF, False), ('refs/tags/v1.4.0', False)):
        for client in (CLIENT, ''):
            context = {'github': {'ref': ref}, 'vars': {'RELEASE_APP_CLIENT_ID': client}}
            for job_id, runs in (('mirror', on_main and bool(client)), ('explain', on_main and not client)):
                if evaluate_condition(jobs[job_id].get('if', 'true'), context) is not runs:
                    found.append(f"{job_id} {'skips' if runs else 'runs'} on {ref} "
                                 f"{'with' if client else 'without'} vars.RELEASE_APP_CLIENT_ID")
    if explain.get('permissions', {}) != {} or 'environment' in explain:
        found.append(f"explain holds {explain.get('permissions')!r} in {explain.get('environment')!r}, not nothing")
    move = named_step(job, STEP) or {}
    if move.get('env') != {'GH_TOKEN': '${{ steps.app.outputs.token }}'}:
        found.append(f"the mirror step spends {move.get('env')!r}, not the App's token alone")
    if move.get('run') != 'python3 util/stable_branch.py':
        found.append(f"the mirror step runs {move.get('run')!r}, not util/stable_branch.py")
    checkouts = [entry.get('with') or {} for entry in job.get('steps') or []
                 if str(entry.get('uses', '')).startswith('actions/checkout@')]
    listed = [str(given.get('sparse-checkout') or '').split() for given in checkouts]
    # The checkout and its second attempt.
    if listed != [['util/_actions.py', 'util/sync_develop.py', 'util/stable_branch.py']] * 2:
        found.append(f'the checkout holds {listed}, not the script and what it imports')
    if [given.get('sparse-checkout-cone-mode') for given in checkouts] != [False] * 2:
        found.append('the checkout reads its list in cone mode, as directories rather than files')
    text = repr(spec)
    for word in ('git push', 'write-all'):
        if word in text:
            found.append(f'it names {word}')
    for job_id in sorted(jobs):
        # The run's token, by name, by index or in either context whole.
        token = _workflows.job_reads(spec, job_id) & {'github.token', 'secrets.GITHUB_TOKEN', 'github', 'secrets'}
        if token:
            found.append(f"{job_id} reads the run's token as {sorted(token)}")
    return found


def push_to_main(spec: dict[str, Any], client: str, key: str) -> tuple[list[str], str]:
    """The steps a push to ``main`` runs, and what the guard's steps print, given the App's ``client`` id and ``key``.

    Either is unset where empty. The guard's steps, the key check and ``explain``'s, run under
    :program:`bash`; any other step is only listed.
    """
    ran: list[str] = []
    printed: str = ''
    for job in (spec.get('jobs') or {}).values():
        context: dict[str, Any] = {'github': {'ref': 'refs/heads/main'}, 'vars': {'RELEASE_APP_CLIENT_ID': client},
                                   'secrets': {'RELEASE_APP_PRIVATE_KEY': key}, 'steps': {}}
        if not evaluate_condition(job.get('if', 'true'), context):
            continue
        for entry in job.get('steps') or []:
            if not evaluate_condition(entry.get('if', 'true'), context):
                continue
            ran.append(step_name(entry))
            if entry.get('name') not in (CHECK_STEP, EXPLAIN):
                continue
            env = {name: str(evaluate_condition(value, context)).lower()
                   for name, value in (entry.get('env') or {}).items()}
            code, stdout, outputs = shell(entry.get('run', ''), env)
            printed += stdout
            context['steps'][entry.get('id', '')] = {'outputs': outputs}
            if code:
                ran[-1] += ' (failed)'
                break
    return ran, printed


def guard_problems(spec: dict[str, Any]) -> list[str]:
    """Every way a push to ``main`` without the release App's client id or its key breaks the rule.

    Without the client id, ``explain`` warns and ``mirror`` skips; with it but no key, the key check warns
    and every step after it skips. Either way no step mints the token, so the run neither fails nor moves
    ``stable``. With both, ``mirror`` runs every step but the checkout's second attempt, which runs only
    where the first fails, and nothing warns. The key reaches its check as whether it is set, never itself.
    """
    mirror = (spec.get('jobs') or {}).get('mirror') or {}
    env = (named_step(mirror, CHECK_STEP) or {}).get('env')
    found = [] if env == CHECK_ENV else [f"the key check's env is {env!r}, not whether the key is set"]
    # The checkout's second attempt runs only when the first fails.
    every = [step_name(entry) for entry in mirror.get('steps') or [] if entry.get('name') != RETRY]
    for client, key, steps, warnings in ((CLIENT, KEY, every, []), ('', KEY, [EXPLAIN], [NO_APP]),
                                         (CLIENT, '', [CHECK_STEP], [NO_KEY]), ('', '', [EXPLAIN], [NO_APP])):
        missing = ' or '.join(name for (_, name), value in ((NO_APP, client), (NO_KEY, key)) if not value)
        given = f'without {missing}' if missing else 'with both'
        ran, printed = push_to_main(spec, client, key)
        if ran != steps:
            found.append(f'{given}, a push to main runs {ran}, not {steps}')
        said = [(match['title'], match['message']) for match in WARNING.finditer(printed)]
        if [title for title, _ in said] != [title for title, _ in warnings] or \
                any(name not in message for (_, message), (_, name) in zip(said, warnings)):
            found.append(f'{given}, a push to main warns {said}, not {warnings}')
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

        def in_step(name: str, *path: str, value: Any) -> Callable[[dict[str, Any]], None]:
            def mutate(spec: dict[str, Any]) -> None:
                found = named_step(spec['jobs']['mirror'], name)
                assert found is not None, name  # nosec: B101
                setting(*path, value=value)(found)
            return mutate

        def checkout_holds(paths: str) -> Callable[[dict[str, Any]], None]:
            def mutate(spec: dict[str, Any]) -> None:
                found = next(entry for entry in spec['jobs']['mirror']['steps']
                             if str(entry.get('uses', '')).startswith('actions/checkout@'))
                found['with']['sparse-checkout'] = paths
            return mutate

        def cone_mode(value: bool | None) -> Callable[[dict[str, Any]], None]:
            def mutate(spec: dict[str, Any]) -> None:
                found = next(entry for entry in spec['jobs']['mirror']['steps']
                             if str(entry.get('uses', '')).startswith('actions/checkout@'))
                if value is None:
                    del found['with']['sparse-checkout-cone-mode']
                else:
                    found['with']['sparse-checkout-cone-mode'] = value
            return mutate

        mutations = {
            'a push to develop as well': setting('on', 'push', 'branches', value=['main', 'develop']),
            'a pull request trigger': setting('on', 'pull_request', value={'branches': ['main']}),
            'no dispatch': setting('on', 'workflow_dispatch', value=None),
            'a run in progress cancelled': setting('concurrency', 'cancel-in-progress', value=True),
            'no concurrency group': setting('concurrency', value=None),
            'a default write scope': setting('permissions', value={'contents': 'write'}),
            "mirror's token given contents write": setting('jobs', 'mirror', 'permissions',
                                                           value={'contents': 'write'}),
            'mirror outside release-app': setting('jobs', 'mirror', 'environment', value=None),
            'no cap on mirror': setting('jobs', 'mirror', 'timeout-minutes', value=None),
            'mirror on every ref': setting('jobs', 'mirror', 'if', value=None),
            'mirror on develop': setting('jobs', 'mirror', 'if', value="${{ github.ref == 'refs/heads/develop' }}"),
            'mirror without the client id': setting('jobs', 'mirror', 'if', value=ON_MAIN),
            'no explain': setting('jobs', 'explain', value=None),
            'explain with the client id': setting('jobs', 'explain', 'if', value=ON_MAIN),
            'explain on every ref': setting('jobs', 'explain', 'if', value=None),
            'explain in release-app': setting('jobs', 'explain', 'environment', value='release-app'),
            "explain's token given contents read": setting('jobs', 'explain', 'permissions',
                                                           value={'contents': 'read'}),
            'a second job': setting('jobs', 'probe', value={'runs-on': 'ubuntu-latest', 'steps': [{'run': 'true'}]}),
            'the write on GITHUB_TOKEN': in_step(STEP, 'env', 'GH_TOKEN', value='${{ github.token }}'),
            'the write on secrets.GITHUB_TOKEN': in_step(STEP, 'env', 'GH_TOKEN',
                                                         value='${{ secrets.GITHUB_TOKEN }}'),
            "the run's token by index in the workflow's env": setting('env', value={'T': "${{ github['token'] }}"}),
            "the run's token in explain's env": setting('jobs', 'explain', 'env', value={'T': '${{ GITHUB.TOKEN }}'}),
            "every secret in mirror's env": setting('jobs', 'mirror', 'env', value={'T': '${{ toJSON(secrets) }}'}),
            'another script': in_step(STEP, 'run', value='python3 util/sync_develop.py --propose'),
            'a push by git': in_step(STEP, 'run', value='git push --force origin HEAD:refs/heads/stable'),
            'sync_develop.py left out of the checkout': checkout_holds('util/_actions.py\nutil/stable_branch.py\n'),
            'the checkout in cone mode': cone_mode(True),
            'the checkout with no cone-mode setting': cone_mode(None),
        }
        for label, mutate in sorted(mutations.items()):
            with self.subTest(mutation=label):
                spec = workflow(WORKFLOW)
                mutate(spec)
                self.assertTrue(problems(spec), label)


@unittest.skipIf(not BASH, 'needs bash on PATH')
class TestTheGuard(unittest.TestCase):
    """Without the release App's client id or its key, a push to ``main`` warns and mints no token."""

    def setUp(self) -> None:
        workflow(WORKFLOW)  # skips the test, not each subtest, without .github/

    def test_the_guard_holds(self) -> None:
        self.assertEqual(guard_problems(workflow(WORKFLOW)), [])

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

        written = 'echo "set=$KEY_SET" >> "$GITHUB_OUTPUT"'
        faults = {
            # The client id's half.
            'mirror without the client id': edit('mirror', '', {'if': ON_MAIN}),
            'explain saying nothing': edit('explain', EXPLAIN, {'run': 'true'}),
            'explain naming no variable': edit('explain', EXPLAIN, {
                'run': 'echo "::warning title=No stable mirror without the release App::Set up the App."'}),
            # The key's half.
            "the key itself in the check's env": edit('mirror', CHECK_STEP, {
                'env': {'KEY_SET': '${{ secrets.RELEASE_APP_PRIVATE_KEY }}'}}),
            'the check saying nothing': edit('mirror', CHECK_STEP, {'run': written}),
            'the check passing without the key': edit('mirror', CHECK_STEP,
                                                      {'run': 'echo set=true >> "$GITHUB_OUTPUT"'}),
            'the check failing without the key': edit('mirror', CHECK_STEP,
                                                      {'run': f'{written}\n[ "$KEY_SET" = true ]'}),
            'the mint without the key': edit('mirror', MINT_STEP, {'if': None}),
        }
        for fault, mutate in sorted(faults.items()):
            with self.subTest(fault=fault):
                spec = workflow(WORKFLOW)
                mutate(spec)
                self.assertTrue(guard_problems(spec), fault)


class FakeGh:
    """A stand-in for :func:`util.sync_develop.run`: the repository's branches, each call recorded.

    ``refs`` maps a branch to its commit; ``stable`` is missing where it does not exist.
    """

    def __init__(self, refs: dict[str, str], fail: str = '') -> None:
        self.refs, self.fail = dict(refs), fail
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, *argv: str) -> subprocess.CompletedProcess[str]:
        self.calls.append(argv)
        if argv[:2] != ('gh', 'api'):
            raise AssertionError(f'not a gh api call: {argv}')
        path = next(arg for arg in argv[2:] if arg.startswith('repos/'))
        method = argv[argv.index('-X') + 1] if '-X' in argv else 'GET'
        if self.fail and self.fail in path:
            return done(1, stderr='gh: Server Error (HTTP 502)')
        # Every call, read or write, prints the commit its ref points at.
        if '--jq' not in argv or argv[argv.index('--jq') + 1] != '.object.sha':
            raise AssertionError(f'not --jq .object.sha: {argv}')
        read = f'repos/{REPO}/git/ref/heads/'
        if method == 'GET' and path.startswith(read):
            sha = self.refs.get(path.removeprefix(read))
            return done(stdout=f'{sha}\n') if sha is not None else done(1, stderr='gh: Not Found (HTTP 404)')
        if method == 'POST' and path == CREATE:
            self.refs[self.field(argv, 'ref')[len('refs/heads/'):]] = self.field(argv, 'sha')
            return done(stdout=self.field(argv, 'sha') + '\n')
        if method == 'PATCH' and path.startswith(CREATE + '/heads/'):
            self.refs[path.removeprefix(CREATE + '/heads/')] = self.field(argv, 'sha')
            return done(stdout=self.field(argv, 'sha') + '\n')
        raise AssertionError(f'unexpected call {argv}')

    def writes(self) -> list[tuple[str, ...]]:
        return [call for call in self.calls if '-X' in call]

    @staticmethod
    def field(call: tuple[str, ...], name: str) -> str:
        values = [call[index + 1].removeprefix(f'{name}=') for index, arg in enumerate(call)
                  if arg in ('-f', '-F') and call[index + 1].startswith(f'{name}=')]
        assert len(values) == 1, (name, call)  # nosec: B101
        return values[0]


class TestTheScript(unittest.TestCase):

    def run_script(self, refs: dict[str, str], fail: str = '',
                   env: dict[str, str] | None = None) -> tuple[int, str, FakeGh]:
        fake = FakeGh(refs, fail)
        with (mock.patch.object(stable_branch.sync_develop, 'run', fake),
              mock.patch.dict(os.environ, env or {}),
              mock.patch('sys.stdout', new_callable=io.StringIO) as stdout):
            code = stable_branch.main(['--repo', REPO])
        return code, stdout.getvalue(), fake

    def test_a_missing_stable_is_created_at_mains_head(self) -> None:
        code, stdout, fake = self.run_script({'main': MAIN})
        self.assertEqual(code, 0)
        [created] = fake.writes()
        self.assertIn(CREATE, created)
        self.assertEqual((fake.field(created, 'ref'), fake.field(created, 'sha')), (STABLE_REF, MAIN))
        self.assertEqual(fake.refs, {'main': MAIN, 'stable': MAIN})
        self.assertIn(f'stable set to {MAIN[:9]}', stdout)

    def test_a_stable_anywhere_else_is_force_updated_to_mains_head(self) -> None:
        """Behind, ahead of or beside ``main``: force, since the mirror is reset rather than advanced."""
        code, stdout, fake = self.run_script({'main': MAIN, 'stable': 'b' * 40})
        self.assertEqual(code, 0)
        [moved] = fake.writes()
        self.assertEqual(moved[:4], ('gh', 'api', '-X', 'PATCH'))
        self.assertIn(UPDATE, moved)
        self.assertEqual((fake.field(moved, 'sha'), fake.field(moved, 'force')), (MAIN, 'true'))
        self.assertEqual(fake.refs['stable'], MAIN)
        self.assertIn(f'stable set to {MAIN[:9]}', stdout)

    def test_a_stable_at_mains_head_is_left_alone(self) -> None:
        code, stdout, fake = self.run_script({'main': MAIN, 'stable': MAIN})
        self.assertEqual((code, fake.writes()), (0, []))
        self.assertIn(f'stable is already at {MAIN[:9]}', stdout)

    def test_mains_head_is_read_afresh_not_taken_from_the_run(self) -> None:
        """A re-run of an older push carries that push's ``GITHUB_SHA``; ``stable`` still goes to the head."""
        code, _, fake = self.run_script({'main': MAIN, 'stable': 'b' * 40},
                                        env={'GITHUB_SHA': 'c' * 40, 'GITHUB_REF': 'refs/heads/main'})
        self.assertEqual(code, 0)
        self.assertEqual(fake.calls[0][:3], ('gh', 'api', f'repos/{REPO}/git/ref/heads/main'))
        self.assertEqual([fake.field(call, 'sha') for call in fake.writes()], [MAIN])

    def test_only_stable_is_written(self) -> None:
        for refs in ({'main': MAIN}, {'main': MAIN, 'stable': 'b' * 40}):
            with self.subTest(stable=refs.get('stable')):
                _, _, fake = self.run_script(refs)
                for call in fake.writes():
                    self.assertTrue(UPDATE in call or (CREATE in call and fake.field(call, 'ref') == STABLE_REF),
                                    call)
                self.assertEqual(fake.refs['main'], MAIN)
                self.assertEqual(len(fake.writes()), 1)

    def test_an_unreadable_main_moves_nothing(self) -> None:
        for refs, fail in (({'main': MAIN}, 'git/ref/heads/main'), ({'main': ''}, ''), ({'main': 'not-a-sha'}, ''),
                           ({}, '')):
            with self.subTest(main=refs.get('main'), fail=fail):
                code, stdout, fake = self.run_script(refs, fail)
                self.assertEqual(code, 1)
                self.assertIn('::error title=stable not mirrored::', stdout)
                self.assertEqual(fake.writes(), [])

    def test_a_failed_read_or_write_of_stable_is_an_error(self) -> None:
        for refs, fail in (({'main': MAIN}, 'git/refs'), ({'main': MAIN, 'stable': 'b' * 40}, 'git/refs'),
                           ({'main': MAIN}, 'git/ref/heads/stable')):
            with self.subTest(stable=refs.get('stable'), fail=fail):
                code, stdout, _ = self.run_script(refs, fail)
                self.assertEqual(code, 1)
                self.assertIn('::error title=stable not mirrored::', stdout)

    def test_the_repository_defaults_to_the_runs(self) -> None:
        """``$GITHUB_REPOSITORY`` where set, else this repository."""
        for env, expected in (({'GITHUB_REPOSITORY': REPO}, REPO), ({'GITHUB_REPOSITORY': ''}, 'JarryShaw/lorem')):
            with self.subTest(**env):
                calls: list[tuple[str, ...]] = []

                def refuse(*argv: str) -> subprocess.CompletedProcess[str]:
                    calls.append(argv)
                    return done(1, stderr='gh: Server Error (HTTP 502)')

                with (mock.patch.object(stable_branch.sync_develop, 'run', refuse),
                      mock.patch.dict(os.environ, env), mock.patch('sys.stdout', new_callable=io.StringIO)):
                    self.assertEqual(stable_branch.main([]), 1)
                self.assertEqual([call[2] for call in calls], [f'repos/{expected}/git/ref/heads/main'])

    def test_run_as_the_step_runs_it(self) -> None:
        """``python3 util/stable_branch.py`` from the root, with util/ first on the path, finds both imports."""
        env = {key: value for key, value in os.environ.items() if not key.startswith(('GITHUB_', 'PYTHON'))}
        env['PYTHONDONTWRITEBYTECODE'] = '1'  # argv stays the step's, and util/ gets no bytecode
        result = subprocess.run([sys.executable, 'util/stable_branch.py', '--help'],  # nosec: B603
                                cwd=ROOT, env=env, capture_output=True, text=True, check=False, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Force-update stable to main's head.", ' '.join(result.stdout.split()))


if __name__ == '__main__':
    unittest.main()
