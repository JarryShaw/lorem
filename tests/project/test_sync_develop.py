# -*- coding: utf-8 -*-
"""#137: Sync Develop merges ``main`` into ``develop`` while ``develop`` lags.

:file:`.github/workflows/sync-develop.yml` runs :file:`util/sync_develop.py` on every
push to ``main``, from ``main``'s own copy of the workflow (#158), and on dispatch.
``check`` compares the branches with a read-only token; ``merge`` merges ``main``
into a checkout of ``develop`` and pushes it through the maintenance deploy key, with
no pull request, and warns and syncs nothing without the key. Only a merge that
conflicts reaches ``pr``, in ``release-app``: it force-updates ``sync/main`` to
``main``'s head, unless ``sync/main`` already holds it, as a resolution pushed there
does until ``main`` moves, and opens the pull request from it into ``develop`` with
the release App's token, or updates the open one. The head is that mirror rather
than ``main`` so that "Update branch", which merges the base into the head, never
writes to ``main``.

* :class:`TestTheWorkflow` pins the triggers, the permissions, the bounds, the
  credential each job spends, the check for the deploy key, and the guards on
  ``merge`` and ``pr``.
* :class:`TestTheReleaseAppSteps` pins the environment, the key check, the mint step
  and its scopes of each job minting the release App's token in ``release-app``, which
  :data:`APP_READERS` lists, and runs the key check's shell under :program:`bash`.

:func:`evaluate_condition` reads the ``if:`` forms these workflows use.
:mod:`tests.project.test_sync_develop_script` runs the script itself. The workflow
tests read :file:`.github/` with PyYAML, so each skips without it, and in the source
distribution, which ships no :file:`.github/`.

"""

from __future__ import annotations

#: Test tier (#172): reads Sync Develop and runs its steps' shell, on one interpreter.
__tier__ = 'LATEST'

import importlib.util
import os
import pathlib
import re
import shutil
import subprocess  # nosec B404
import tempfile
import unittest
from typing import TYPE_CHECKING

from tests import _workflows
from tests._bash import bash_argv

if TYPE_CHECKING:
    from types import ModuleType
    from typing import Any

ROOT = _workflows.ROOT
WORKFLOW = 'sync-develop.yml'
PROPOSE = 'Mirror main to sync/main and open or update its pull request into develop'
#: The steps of ``merge``, in order; ``None`` is the checkout of ``main``'s script.
DEPLOY_CHECK, KEY_STEP = 'Check for the maintenance deploy key', 'Load maintenance deploy key'
DEVELOP_STEP = 'Check out develop'
CONFIGURE, MERGE = 'Configure git for the deploy key', 'Merge main into develop and push it'
WARN = 'Say why no pull request opens'
#: ``Retry the checkout`` is the second attempt of the checkout before it.
RETRY = 'Retry the checkout'
MERGE_STEPS = [DEPLOY_CHECK, KEY_STEP, None, RETRY, DEVELOP_STEP, CONFIGURE, MERGE, WARN]
DEPLOY_KEY = 'LOREM_ACTIONS_DEPLOY_KEY'
#: What ``merge``'s check for the deploy key reads, and warns of without it (#138).
DEPLOY_CHECK_ENV = {'KEY_SET': "${{ secrets.%s != '' }}" % DEPLOY_KEY}
DEPLOY_WARNING = '::warning title=develop not synced without the deploy key::'
BASH = shutil.which('bash')

#: The jobs minting the release App's token in ``release-app``: what each warns
#: there is none of without the key, and the scopes, each ``write``, its token holds.
APP_READERS = {('cron-issue-pr-kinds.yml', 'pr'): ('pull request', ('contents', 'pull-requests')),
               ('cron-python-versions.yml', 'pr'): ('pull request', ('contents', 'pull-requests')),
               ('stable-branch.yml', 'mirror'): ('stable mirror', ('contents', 'workflows')),
               ('sync-develop.yml', 'pr'): ('pull request', ('contents', 'pull-requests', 'workflows'))}
CHECK_STEP = "Check for the release App's key"
CHECK_ENV = {'KEY_SET': "${{ secrets.RELEASE_APP_PRIVATE_KEY != '' }}"}
GATED = "${{ steps.key.outputs.set == 'true' }}"
#: The ``if:`` of a gated checkout's second attempt, which also waits on the first.
RETRY_GATED = "${{ steps.key.outputs.set == 'true' && steps.checkout.outcome == 'failure' }}"
MINT_STEP = "Mint the release App's token"
MINT_ACTION = 'actions/create-github-app-token'
MINT_KEY = {'client-id': '${{ vars.RELEASE_APP_CLIENT_ID }}', 'private-key': '${{ secrets.RELEASE_APP_PRIVATE_KEY }}'}


def load_script(name: str) -> ModuleType:
    """:file:`util/<name>.py`, which is a script and not a package."""
    spec = importlib.util.spec_from_file_location(name, ROOT / 'util' / f'{name}.py')
    assert spec is not None and spec.loader is not None  # nosec B101
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sync_develop = load_script('sync_develop')

#: A token of an ``if:`` expression: a string literal, a number, a context path or keyword, or an operator.
TOKEN = re.compile(r"\s*(?:'(?P<string>(?:[^']|'')*)'|(?P<number>-?\d+(?:\.\d+)?)\b|"
                   r"(?P<word>[A-Za-z_][\w-]*(?:\.[A-Za-z_][\w-]*)*)|(?P<op>==|!=|&&|\|\||!|\(|\)))")


def evaluate_condition(condition: str, context: dict[str, Any]) -> bool:
    """Whether ``condition``, an ``if:`` value, holds in ``context``, as GitHub evaluates it.

    Only the forms these workflows use: literals, context paths, ``==``, ``!=``,
    ``!``, ``&&``, ``||`` and parentheses. A missing property is ``null``, strings
    compare without case, and other types compare as numbers. Anything else, a
    function call included, is :exc:`ValueError` rather than a guess.

    """
    text = condition.strip()
    if text.startswith('${{') and text.endswith('}}'):
        text = text[3:-2]
    tokens: list[tuple[str, Any]] = []
    pos: int = 0
    while text[pos:].strip():
        match = TOKEN.match(text, pos)
        if match is None:
            raise ValueError(f'cannot read {text[pos:]!r}')
        kind = match.lastgroup or ''
        value: Any = match[kind]
        if kind == 'string':
            value = value.replace("''", "'")
        elif kind == 'number':
            value = float(value)
        elif kind == 'word' and value in ('true', 'false', 'null'):
            kind, value = 'literal', {'true': True, 'false': False, 'null': None}[value]
        elif kind == 'word':
            if text[match.end():].lstrip().startswith('('):
                raise ValueError(f'{value}() is not supported')
            node: Any = context
            for part in value.split('.'):
                node = node.get(part) if isinstance(node, dict) else None
            kind, value = 'literal', node
        tokens.append(('op' if kind == 'op' else 'literal', value))
        pos = match.end()

    def number(value: Any) -> float:
        if value is None or value == '':
            return 0.0
        if isinstance(value, (bool, int, float)):
            return float(value)
        try:
            return float(value)
        except (TypeError, ValueError):
            return float('nan')

    def equal(left: Any, right: Any) -> bool:
        if isinstance(left, str) and isinstance(right, str):
            return left.casefold() == right.casefold()
        return number(left) == number(right)

    def truthy(value: Any) -> bool:
        return value not in (None, False, '') and not (isinstance(value, float) and (value == 0 or value != value))

    def parse(index: int, level: int = 0) -> tuple[Any, int]:
        """The value of the expression from ``tokens[index]``, binding ``||``, ``&&``, comparisons by ``level``."""
        if level == 3:
            if index >= len(tokens):
                raise ValueError(f'{condition!r} ends early')
            kind, value = tokens[index]
            if (kind, value) == ('op', '!'):
                value, index = parse(index + 1, 3)
                return not truthy(value), index
            if (kind, value) == ('op', '('):
                value, index = parse(index + 1)
                if tokens[index:index + 1] != [('op', ')')]:
                    raise ValueError('unbalanced parentheses')
                return value, index + 1
            if kind == 'op':
                raise ValueError(f'unexpected {value!r}')
            return value, index + 1
        left, index = parse(index, level + 1)
        ops = {0: ('||',), 1: ('&&',), 2: ('==', '!=')}[level]
        while index < len(tokens) and tokens[index][0] == 'op' and tokens[index][1] in ops:
            op = tokens[index][1]
            right, index = parse(index + 1, level + 1)
            if op == '||':
                left = left if truthy(left) else right
            elif op == '&&':
                left = right if truthy(left) else left
            else:
                left = equal(left, right) is (op == '==')
        return left, index

    value, end = parse(0)
    if end != len(tokens):
        raise ValueError(f'trailing tokens in {condition!r}')
    return truthy(value)


def step(job: dict[str, Any], name: str) -> dict[str, Any]:
    return next(entry for entry in job['steps'] if entry.get('name') == name)


def workflow(name: str) -> dict[str, Any]:
    if not _workflows.WORKFLOWS.is_dir():
        raise unittest.SkipTest('.github/ is not shipped in the source distribution')
    return _workflows.load(name)


def run_key_check(run: str, key_set: str) -> tuple[subprocess.CompletedProcess[str], str]:
    """A key check's ``run:`` under :program:`bash`, as a runner runs it, and what it wrote to ``$GITHUB_OUTPUT``."""
    with tempfile.TemporaryDirectory() as tmp:
        output = pathlib.Path(tmp, 'output')
        output.write_text('', encoding='utf-8')
        env = {'PATH': os.environ.get('PATH', ''), 'KEY_SET': key_set, 'GITHUB_OUTPUT': str(output)}
        argv = bash_argv('-eo', 'pipefail', '-c', run, executable=BASH)
        result = subprocess.run(argv, env=env, capture_output=True, text=True,  # nosec B603
                                check=False, timeout=30)
        return result, output.read_text(encoding='utf-8')


class TestTheEvaluator(unittest.TestCase):
    """:func:`evaluate_condition` reads the forms the workflows here use as GitHub does."""

    def test_the_forms_used_here(self) -> None:
        context = {'github': {'ref': 'refs/heads/main'}, 'vars': {'ID': ''},
                   'steps': {'k': {'outputs': {'set': 'true'}}}}
        for condition, expected in (("${{ github.ref == 'refs/heads/main' }}", True),
                                    ("${{ github.ref == 'REFS/HEADS/MAIN' }}", True),
                                    ("${{ github.ref != 'refs/heads/main' }}", False),
                                    ("${{ steps.k.outputs.set == 'true' && vars.ID == '' }}", True),
                                    ("${{ steps.k.outputs.set == 'true' && vars.ID != '' }}", False),
                                    ("${{ vars.ID != '' || github.ref == 'refs/heads/main' }}", True),
                                    ("${{ !(vars.ID == '') }}", False),
                                    ("${{ steps.missing.outputs.set == 'true' }}", False),
                                    ("${{ steps.missing.outputs.set == '' }}", True)):
            with self.subTest(condition=condition):
                self.assertIs(evaluate_condition(condition, context), expected)

    def test_it_refuses_what_it_cannot_read(self) -> None:
        """Each by its own refusal: with one gone, its condition would still fail, on another."""
        cases = {
            "${{ success() && github.ref == 'x' }}": 'success() is not supported',
            "${{ github.ref == }}": "'${{ github.ref == }}' ends early",
            "${{ (github.ref }}": 'unbalanced parentheses',
            "${{ github.ref == 'x' 'y' }}": 'trailing tokens in "${{ github.ref == \'x\' \'y\' }}"',
            '${{ github.ref ~ 1 }}': "cannot read ' ~ 1 '",
            "${{ github.ref == && 'x' }}": "unexpected '&&'",
        }
        for condition, reason in cases.items():
            with self.subTest(condition=condition), self.assertRaisesRegex(ValueError, f'^{re.escape(reason)}$'):
                evaluate_condition(condition, {})


class TestTheWorkflow(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        cls.spec = workflow(WORKFLOW)
        cls.jobs = cls.spec['jobs']

    def test_it_runs_on_a_push_to_main_and_on_dispatch(self) -> None:
        self.assertEqual(self.spec['on'], {'push': {'branches': ['main']}, 'workflow_dispatch': None})

    def test_its_permissions_and_bounds(self) -> None:
        """No scope by default, one run at a time, a cap on every job, no write scope for ``GITHUB_TOKEN``.

        ``merge`` fetches ``develop``'s whole history, so its cap is the longest.
        ``check``, in no environment, reads the run's token alone.
        """
        self.assertEqual(self.spec['permissions'], {})
        self.assertEqual(self.spec['concurrency'], {'group': 'sync-develop', 'cancel-in-progress': False})
        self.assertEqual(sorted(self.jobs), ['check', 'merge', 'pr'])
        for job_id, job in self.jobs.items():
            with self.subTest(job=job_id):
                self.assertLessEqual(job['timeout-minutes'], 10 if job_id == 'merge' else 5)
                self.assertEqual(job['permissions'], {'contents': 'read'})
        self.assertNotIn('environment', self.jobs['check'])
        self.assertEqual(_workflows.job_reads(self.spec, 'check'), {'github.token'})
        self.assertEqual(self.jobs['merge']['environment'], 'conda-tag')
        self.assertEqual(self.jobs['pr']['environment'], 'release-app')
        self.assertEqual((self.jobs['merge']['needs'], self.jobs['pr']['needs']), ('check', 'merge'))

    def test_develop_is_pushed_through_the_deploy_key(self) -> None:
        """The key and an ssh remote, in a checkout of ``develop`` beside ``main``'s script.

        The deploy key is what ``develop``'s ruleset lets past its pull request
        rule; the release App's token is not. ``merge`` reads no other secret and
        not the run's token, by name, by index or whole, in its keys or the
        workflow's own.
        """
        merge = self.jobs['merge']
        self.assertEqual([entry.get('name') for entry in merge['steps']], MERGE_STEPS)
        key = step(merge, KEY_STEP)
        self.assertTrue(_workflows.pinned(key['uses'], 'webfactory/ssh-agent'), key['uses'])
        self.assertEqual(key['with'], {'ssh-private-key': '${{ secrets.%s }}' % DEPLOY_KEY})
        configure = step(merge, CONFIGURE)
        self.assertEqual(configure['run'].splitlines(), [
            'git remote set-url origin git@github.com:JarryShaw/lorem.git',
            'git config --local user.email "github-actions[bot]@users.noreply.github.com"',
            'git config --local user.name "github-actions[bot]"',
        ])
        self.assertEqual(configure['working-directory'], 'develop')
        script = merge['steps'][MERGE_STEPS.index(None)]
        self.assertEqual(script['uses'], step(merge, DEVELOP_STEP)['uses'])
        self.assertTrue(script['uses'].startswith('actions/checkout@'), script)
        self.assertEqual(script['with'], self.jobs['check']['steps'][0]['with'], "not main's script alone")
        self.assertEqual(step(merge, DEVELOP_STEP)['with'],
                         {'ref': 'develop', 'path': 'develop', 'fetch-depth': 0, 'persist-credentials': False})
        run = step(merge, MERGE)
        self.assertEqual((run['id'], run['run']),
                         ('merge', 'python3 util/sync_develop.py --merge --work-tree develop --run-url "$RUN_URL"'))
        self.assertEqual(list(run['env']), ['RUN_URL'], 'a token besides the deploy key')
        self.assertEqual(merge['outputs'], {'conflict': '${{ steps.merge.outputs.conflict }}'})
        self.assertEqual(_workflows.job_reads(self.spec, 'merge'), {f'secrets.{DEPLOY_KEY}'})

    def test_a_read_outside_a_step_or_not_by_name_is_caught(self) -> None:
        """Each form of read in ``merge``, and what :func:`tests._workflows.job_reads` names it."""
        for where, env, name in (
                ('workflow', {'LEAK': '${{ secrets.RELEASE_APP_PRIVATE_KEY }}'}, 'secrets.RELEASE_APP_PRIVATE_KEY'),
                ('job', {'LEAK': '${{ secrets.RELEASE_APP_PRIVATE_KEY }}'}, 'secrets.RELEASE_APP_PRIVATE_KEY'),
                ('step', {'LEAK': "${{ secrets['RELEASE_APP_PRIVATE_KEY'] }}"}, 'secrets.RELEASE_APP_PRIVATE_KEY'),
                ('step', {'LEAK': "${{ github['token'] }}"}, 'github.token'),
                ('step', {'LEAK': '${{ toJSON(secrets) }}'}, 'secrets'),
                ('step', {'LEAK': '${{ toJSON(github) }}'}, 'github'),
                ('step', {'LEAK': '${{ SECRETS.RELEASE_APP_PRIVATE_KEY }}'}, 'secrets.RELEASE_APP_PRIVATE_KEY'),
                ('step', {'LEAK': '${{ secrets.release_app_private_key }}'}, 'secrets.RELEASE_APP_PRIVATE_KEY'),
                ('step', {'LEAK': '${{ GITHUB.TOKEN }}'}, 'github.token'),
                ('step', {'LEAK': '${{ toJSON(SECRETS) }}'}, 'secrets'),
                ('step', {'LEAK': '${{ github[matrix.key] }}'}, 'github'),
                ('step', {'LEAK': "${{ github[format('{0}', 'token')] }}"}, 'github'),
                ('step', {'LEAK': '${{ join(github.*) }}'}, 'github'),
                ('step', {'LEAK': '${{ secrets[matrix.key] }}'}, 'secrets'),
        ):
            with self.subTest(where=where, env=env):
                spec = workflow(WORKFLOW)
                job = spec['jobs']['merge']
                target = {'workflow': spec, 'job': job, 'step': step(job, CONFIGURE)}[where]
                target.setdefault('env', {}).update(env)
                self.assertEqual(_workflows.job_reads(spec, 'merge'), {f'secrets.{DEPLOY_KEY}', name})

    def test_each_checkout_holds_what_its_job_reads_and_no_more(self) -> None:
        """Each sparse list names files, outside cone mode, and ``pr`` reads the template the body fills in."""
        scripts = ['util/_actions.py', 'util/sync_develop.py']
        # Each sparse checkout and its second attempt.
        expected = {'check': [scripts] * 2, 'merge': [scripts, scripts, None],
                    'pr': [scripts + ['.github/PULL_REQUEST_TEMPLATE.md']] * 2}
        for job_id, lists in expected.items():
            with self.subTest(job=job_id):
                checkouts = [entry.get('with') or {} for entry in self.jobs[job_id]['steps']
                             if str(entry.get('uses', '')).startswith('actions/checkout@')]
                self.assertEqual([str(given['sparse-checkout']).split() if 'sparse-checkout' in given else None
                                  for given in checkouts], lists)
                for given in checkouts:
                    if 'sparse-checkout' in given:
                        self.assertIs(given.get('sparse-checkout-cone-mode'), False)
                    else:
                        self.assertNotIn('sparse-checkout-cone-mode', given)
        self.assertEqual(str(sync_develop.TEMPLATE.relative_to(ROOT)), '.github/PULL_REQUEST_TEMPLATE.md')

    def test_the_deploy_key_check_comes_first_and_gates_the_merge(self) -> None:
        """Every step after it but the warning waits on it, so ``merge`` without the key syncs nothing (#138)."""
        first, *rest = self.jobs['merge']['steps']
        self.assertEqual((first['name'], first['id'], first['env']), (DEPLOY_CHECK, 'key', DEPLOY_CHECK_ENV))
        self.assertNotIn('if', first)
        self.assertEqual([entry.get('if') for entry in rest if entry.get('name') != WARN],
                         [RETRY_GATED if entry.get('name') == RETRY else GATED for entry in rest
                          if entry.get('name') != WARN])

    @unittest.skipIf(not BASH, 'needs bash on PATH')
    def test_without_the_deploy_key_the_check_warns_and_the_merge_skips(self) -> None:
        run = step(self.jobs['merge'], DEPLOY_CHECK)['run']
        for key_set, warned in (('true', False), ('false', True)):
            with self.subTest(key_set=key_set):
                result, output = run_key_check(run, key_set)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(output, f'set={key_set}\n')
                self.assertIs(DEPLOY_WARNING in result.stdout, warned, result.stdout)
                context = {'steps': {'key': {'outputs': {'set': key_set}}}}
                self.assertIs(evaluate_condition(step(self.jobs['merge'], MERGE)['if'], context), not warned)

    def test_merge_runs_when_develop_lags_on_main(self) -> None:
        condition = self.jobs['merge']['if']
        for behind, ref, expected in (('true', 'refs/heads/main', True), ('false', 'refs/heads/main', False),
                                      ('', 'refs/heads/main', False), ('true', 'refs/heads/feat/x', False),
                                      ('true', 'refs/heads/develop', False)):
            context = {'needs': {'check': {'outputs': {'behind': behind}}}, 'vars': {'RELEASE_APP_CLIENT_ID': ''},
                       'github': {'ref': ref}}
            with self.subTest(behind=behind, ref=ref):
                self.assertIs(evaluate_condition(condition, context), expected)

    def test_without_the_app_a_conflict_warns(self) -> None:
        condition = step(self.jobs['merge'], WARN)['if']
        for conflict, client, expected in (('true', '', True), ('true', 'Iv23example', False), ('false', '', False),
                                           ('', '', False)):
            context = {'steps': {'merge': {'outputs': {'conflict': conflict}}},
                       'vars': {'RELEASE_APP_CLIENT_ID': client}}
            with self.subTest(conflict=conflict, client=bool(client)):
                self.assertIs(evaluate_condition(condition, context), expected)
        self.assertIn('::warning title=No pull request without the release App::',
                      step(self.jobs['merge'], WARN)['run'])

    def test_the_pull_request_is_opened_with_the_release_apps_token(self) -> None:
        """:class:`TestTheReleaseAppSteps` pins the mint step."""
        self.assertEqual(step(self.jobs['pr'], PROPOSE)['env']['GH_TOKEN'], '${{ steps.app.outputs.token }}')
        self.assertEqual(step(self.jobs['pr'], PROPOSE)['run'],
                         'python3 util/sync_develop.py --propose --run-url "$RUN_URL"')
        compare = step(self.jobs['check'], 'Check whether develop lacks commits of main')
        self.assertEqual(compare['env'], {'GH_TOKEN': '${{ github.token }}'})
        self.assertEqual(compare['run'], 'python3 util/sync_develop.py --check')

    def test_pr_runs_only_on_a_conflict_on_main_with_the_app_set_up(self) -> None:
        """A clean merge, or a failed one, opens no pull request."""
        condition = self.jobs['pr']['if']
        for conflict, client, ref, expected in (('true', 'Iv23example', 'refs/heads/main', True),
                                                ('false', 'Iv23example', 'refs/heads/main', False),
                                                ('', 'Iv23example', 'refs/heads/main', False),
                                                ('true', '', 'refs/heads/main', False),
                                                ('true', 'Iv23example', 'refs/heads/feat/x', False)):
            context = {'needs': {'merge': {'outputs': {'conflict': conflict}}},
                       'vars': {'RELEASE_APP_CLIENT_ID': client}, 'github': {'ref': ref}}
            with self.subTest(conflict=conflict, client=bool(client), ref=ref):
                self.assertIs(evaluate_condition(condition, context), expected)

    def test_nothing_merges_or_pushes_by_git(self) -> None:
        """No step pushes or merges itself: ``--merge`` does, as :mod:`tests.project.test_sync_develop_script` pins."""
        text = (_workflows.WORKFLOWS / WORKFLOW).read_text(encoding='utf-8')
        for word in ('git push', 'gh pr merge', 'write-all'):
            with self.subTest(word=word):
                self.assertNotIn(word, text)


class TestTheReleaseAppSteps(unittest.TestCase):
    """Each job minting the release App's token, in ``release-app``, warns and skips without the key."""

    def setUp(self) -> None:
        workflow(WORKFLOW)  # skips the test, not each subtest, without .github/

    @staticmethod
    def readers() -> list[tuple[str, str, dict[str, Any]]]:
        return [(name, job_id, workflow(name)['jobs'][job_id]) for name, job_id in sorted(APP_READERS)]

    def test_every_job_minting_in_release_app_is_listed(self) -> None:
        """Found in the files, so a job :data:`APP_READERS` leaves out is not left unchecked."""
        found: set[tuple[str, str]] = set()
        for path in sorted(_workflows.WORKFLOWS.glob('*.y*ml')):
            for job_id, job in (_workflows.load(path.name).get('jobs') or {}).items():
                given = job.get('environment')
                mints = any(str(entry.get('uses', '')).startswith(MINT_ACTION + '@')
                            for entry in job.get('steps') or [])
                if mints and (given.get('name') if isinstance(given, dict) else given) == 'release-app':
                    found.add((path.name, job_id))
        self.assertEqual(found, set(APP_READERS))

    def test_each_reader_names_release_app(self) -> None:
        """It has no reviewer, so the job never waits for an approval, and deploys from ``main`` alone."""
        for name, job_id, job in self.readers():
            with self.subTest(workflow=name, job=job_id):
                self.assertEqual(job['environment'], 'release-app')

    def test_the_key_check_comes_first_and_gates_every_later_step(self) -> None:
        for name, job_id, job in self.readers():
            with self.subTest(workflow=name, job=job_id):
                first, *rest = job['steps']
                self.assertEqual((first['name'], first['id'], first['env']), (CHECK_STEP, 'key', CHECK_ENV))
                self.assertNotIn('if', first)
                self.assertTrue(rest)
                self.assertEqual([entry.get('if') for entry in rest],
                                 [RETRY_GATED if entry.get('name') == RETRY else GATED for entry in rest])

    def test_the_mint_step_holds_the_apps_inputs_and_that_readers_scopes(self) -> None:
        for name, job_id, job in self.readers():
            _, scopes = APP_READERS[(name, job_id)]
            with self.subTest(workflow=name, job=job_id):
                mints = [entry for entry in job['steps'] if str(entry.get('uses', '')).startswith(MINT_ACTION + '@')]
                self.assertEqual([entry.get('name') for entry in mints], [MINT_STEP])
                (mint,) = mints
                self.assertEqual(mint['id'], 'app')
                self.assertTrue(_workflows.pinned(mint['uses'], MINT_ACTION), mint['uses'])
                self.assertEqual([version.split('.')[0] for version in _workflows.versions(name, MINT_ACTION)],
                                 ['v3'])
                self.assertEqual(mint['with'], {**MINT_KEY, **{f'permission-{scope}': 'write' for scope in scopes}})

    def test_no_other_step_reads_a_secret(self) -> None:
        """Nor a job's other keys or the workflow's own, by name, by index or whole."""
        for name, job_id, _ in self.readers():
            with self.subTest(workflow=name, job=job_id):
                readers = _workflows.secret_readers(workflow(name))
                self.assertEqual([place for place in readers if place == 'workflow' or place == job_id
                                  or place.startswith(f'{job_id}: ')],
                                 [f'{job_id}: {CHECK_STEP}', f'{job_id}: {MINT_STEP}'])

    def test_a_secret_read_outside_a_step_or_not_by_name_is_placed(self) -> None:
        """Each secret of :data:`tests._workflows.FORMS` in Sync Develop's ``pr``, and where it is placed."""
        for where, value, name in _workflows.FORMS:
            if name.partition('.')[0] != 'secrets':
                continue
            with self.subTest(where=where, value=value):
                spec = workflow(WORKFLOW)
                job = spec['jobs']['pr']
                target = {'workflow': spec, 'job': job, 'step': step(job, PROPOSE)}[where]
                target.setdefault('env', {})['LEAK'] = value
                placed = {'workflow': 'workflow', 'job': 'pr', 'step': f'pr: {PROPOSE}'}[where]
                self.assertIn(placed, _workflows.secret_readers(spec))
        spec = workflow(WORKFLOW)
        spec['jobs']['check']['secrets'] = 'inherit'
        self.assertEqual(_workflows.secret_readers(spec)[0], 'check')
        # A step that has no name is placed by the action it uses, and a job that has no steps by its own keys.
        spec = workflow(WORKFLOW)
        spec['jobs']['pr']['steps'].append({'uses': 'actions/cache@v4', 'with': {'key': '${{ secrets.LEAK }}'}})
        spec['jobs']['reuse'] = {'uses': './.github/workflows/other.yml', 'secrets': 'inherit'}
        self.assertEqual(_workflows.secret_readers(spec)[-2:], ['pr: actions/cache@v4', 'reuse'])

    def test_a_literal_key_but_the_token_reads_nothing(self) -> None:
        """``github['sha']``, ``github.sha`` and ``GITHUB.SHA`` read nothing; ``github['token']`` and a key that is
        no literal do."""
        for value, found in (("${{ github['sha'] }}", set()), ('${{ github.sha }}', set()),
                             ('${{ GITHUB.SHA }}', set()), ("${{ github[ 'sha' ] }}", set()),
                             ("${{ github['token'] }}", {'github.token'}), ('${{ github[matrix.key] }}', {'github'})):
            with self.subTest(value=value):
                spec = workflow(WORKFLOW)
                step(spec['jobs']['merge'], CONFIGURE).setdefault('env', {})['LEAK'] = value
                self.assertEqual(_workflows.job_reads(spec, 'merge') - {f'secrets.{DEPLOY_KEY}'}, found)

    @unittest.skipIf(not BASH, 'needs bash on PATH')
    def test_without_the_key_the_check_warns_and_the_rest_skips(self) -> None:
        for name, job_id, job in self.readers():
            what, _ = APP_READERS[(name, job_id)]
            run = job['steps'][0]['run']
            for key_set, warned in (('true', False), ('false', True)):
                with self.subTest(workflow=name, job=job_id, key_set=key_set):
                    result, output = run_key_check(run, key_set)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(output, f'set={key_set}\n')
                    self.assertIs(f"::warning title=No {what} without the release App's key::" in result.stdout,
                                  warned, result.stdout)
                    context = {'steps': {'key': {'outputs': {'set': key_set}}}}
                    self.assertIs(evaluate_condition(GATED, context), not warned)


if __name__ == '__main__':
    unittest.main()
