# -*- coding: utf-8 -*-
"""#167: Issue and PR Kinds proposes a refresh of the roles test's snapshot.

:file:`.github/workflows/cron-issue-pr-kinds.yml` runs :file:`util/issue_pr_kinds.py`
every Monday and on dispatch. ``detect`` regenerates
:file:`tests/project/issue_pr_roles_fixtures/kinds.json` on a checkout of ``develop``
with a read-only token; ``pr``, in ``release-app``, commits it on
``bot/issue-pr-kinds`` with the release App's token and opens that branch's pull
request into ``develop``. Neither ``develop`` nor ``main`` is pushed.

* :class:`TestTheWorkflow` pins the triggers, the permissions, the commit ``pr``
  cuts the branch from, the guard on ``pr``, its key check and its token.
* :class:`TestDeciding` runs ``--github-output``'s decision against a stand-in
  for :program:`git` and :program:`gh`.
* :class:`TestPublishing` runs ``--publish`` against the same stand-in: the
  lease, the recreated branch and the pull request it opens or leaves.

:mod:`tests.project.test_docs_issue_pr_roles_unit` checks the file's form. The
script needs Python 3.7, so every test here skips below it. The source
distribution ships neither :file:`.github/` nor the pull request template, so the
tests reading them skip there. Ported from DictDumper's, itself from PyPCAPKit's.

"""

import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from tests.project import test_ci_release as workflows
from tests.project.test_docs_issue_pr_roles_unit import kinds_script

WORKFLOW = 'cron-issue-pr-kinds.yml'


def done(returncode=0, stdout='', stderr=''):
    return subprocess.CompletedProcess([], returncode, stdout=stdout, stderr=stderr)


class Script(unittest.TestCase):
    """:file:`util/issue_pr_kinds.py` as :attr:`script`, and :attr:`text`, the kinds file a stand-in run
    proposes."""

    def setUp(self):
        self.script = kinds_script()
        self.text = self.script.render({2: 'issue', 3: 'pr'})


class FakeRun(object):
    """A stand-in for :func:`util.issue_pr_kinds.run`: each call recorded, each answered by ``reply``."""

    def __init__(self, reply):
        self.calls = []
        self.reply = reply
        self.printed = ''

    def __call__(self, *argv, check=True):
        self.calls.append(argv)
        result = self.reply(argv)
        if check and result.returncode:
            raise RuntimeError('{} failed'.format(argv))
        return result

    def made(self, *prefix):
        return [call for call in self.calls if call[:len(prefix)] == prefix]


class TestTheWorkflow(Script):
    """``detect`` with no secret on ``develop``, ``pr`` with the App's token from ``release-app``."""

    def setUp(self):
        super().setUp()
        self.spec = workflows.load(WORKFLOW)
        self.jobs = self.spec['jobs']

    def step(self, job, label):
        return next(step for step in self.jobs[job]['steps'] if step.get('name') == label)

    def checkout(self, job):
        (found,) = (step for step in self.jobs[job]['steps']
                    if str(step.get('uses', '')).startswith('actions/checkout@'))
        return found['with']

    def test_it_runs_on_a_schedule_and_on_dispatch_one_at_a_time(self):
        self.assertEqual(self.spec['name'], 'Issue and PR Kinds')
        self.assertEqual(self.spec['on'], {'schedule': [{'cron': '17 6 * * 1'}], 'workflow_dispatch': None})
        self.assertEqual(self.spec['permissions'], {})
        self.assertEqual(self.spec['concurrency'], {'group': 'issue-pr-kinds', 'cancel-in-progress': False})
        self.assertEqual(sorted(self.jobs), ['detect', 'pr'])

    def test_detect_reads_develop_only_and_decides_with_the_script(self):
        job = self.jobs['detect']
        self.assertEqual(job['permissions'], {'contents': 'read', 'issues': 'read', 'pull-requests': 'read'})
        self.assertNotIn('environment', job)
        self.assertNotIn('secrets.', json.dumps(job))
        self.assertEqual(self.checkout('detect'), {'ref': self.script.BASE, 'persist-credentials': False})
        regenerate = self.step('detect', 'Regenerate the kinds')
        self.assertEqual(regenerate['run'], 'python3 util/issue_pr_kinds.py --github-output')
        self.assertEqual(regenerate['env'], {'GH_TOKEN': '${{ github.token }}'})
        self.assertEqual(self.step('detect', 'Record the commit read')['run'],
                         'echo "sha=$(git rev-parse HEAD)" >> "$GITHUB_OUTPUT"')
        self.assertEqual(job['outputs'], {'publish': '${{ steps.regenerate.outputs.publish }}',
                                          'sha': '${{ steps.base.outputs.sha }}'})
        upload = self.step('detect', 'Upload the kinds')
        self.assertEqual(upload['with']['path'], self.script.PATH)
        self.assertEqual(upload['with']['name'], 'issue-pr-kinds-${{ github.run_attempt }}')
        self.assertEqual(upload['if'], "${{ steps.regenerate.outputs.publish == 'true' }}")
        self.assertEqual(self.step('detect', 'Say why no pull request opens')['if'],
                         "${{ steps.regenerate.outputs.publish == 'true' && vars.RELEASE_APP_CLIENT_ID == '' }}")

    def test_pr_runs_only_with_something_to_propose_the_app_and_main(self):
        condition = self.jobs['pr']['if']
        for publish, client, ref, expected in (('true', 'Iv23example', 'refs/heads/main', True),
                                               ('true', '', 'refs/heads/main', False),
                                               ('false', 'Iv23example', 'refs/heads/main', False),
                                               ('true', 'Iv23example', 'refs/heads/develop', False)):
            with self.subTest(publish=publish, client=client, ref=ref):
                state = {'needs': {'detect': {'outputs': {'publish': publish}}},
                         'vars': {'RELEASE_APP_CLIENT_ID': client}, 'github': {'ref': ref}}
                self.assertIs(workflows.holds(condition, state), expected)

    def test_pr_cuts_the_branch_from_the_commit_detect_read(self):
        self.assertEqual(self.checkout('pr'), {'ref': '${{ needs.detect.outputs.sha }}',
                                               'token': '${{ steps.app.outputs.token }}',
                                               'persist-credentials': False})

    def test_pr_checks_for_the_key_and_mints_no_workflows_scope(self):
        """The key's presence is read as a boolean, so the key stays out of the step's env, and each later step
        waits on it; the token writes contents and pull requests alone, as the script recreates the branch rather
        than push a workflow change."""
        key = self.step('pr', "Check for the release App's key")
        self.assertEqual(key['env'], {'KEY_SET': "${{ secrets.RELEASE_APP_PRIVATE_KEY != '' }}"})
        mint = self.step('pr', "Mint the release App's token")
        self.assertEqual(mint['with'], {'client-id': '${{ vars.RELEASE_APP_CLIENT_ID }}',
                                        'private-key': '${{ secrets.RELEASE_APP_PRIVATE_KEY }}',
                                        'permission-contents': 'write', 'permission-pull-requests': 'write'})
        for step in self.jobs['pr']['steps'][1:]:
            with self.subTest(step=step.get('name') or step.get('uses')):
                self.assertEqual(step['if'], "${{ steps.key.outputs.set == 'true' }}")

    def test_pr_runs_in_release_app_and_pushes_through_the_script(self):
        job = self.jobs['pr']
        self.assertEqual(job['environment'], 'release-app')
        self.assertEqual(job['needs'], 'detect')
        self.assertEqual(job['permissions'], {'actions': 'read'})
        push = self.step('pr', 'Push the kinds and open or update their pull request')
        # The checkout keeps no token, so gh hands git the App's.
        setup, publish = push['run'].splitlines()
        self.assertEqual(setup, 'gh auth setup-git')
        self.assertEqual(publish.split()[:4], ['python3', 'util/issue_pr_kinds.py', '--publish',
                                               '"$RUNNER_TEMP/kinds/kinds.json"'])
        self.assertEqual(push['env']['GH_TOKEN'], '${{ steps.app.outputs.token }}')
        self.assertNotIn('git push', workflows.text(WORKFLOW))
        self.assertEqual(self.script.BRANCH, 'bot/issue-pr-kinds')
        self.assertEqual(self.script.BASE, 'develop')


class TestDeciding(Script):
    """``publish`` is true for a change the open pull request does not already hold."""

    def decide(self, changed, open_pr, held):
        def reply(argv):
            if argv[:2] == ('git', 'diff'):
                return done(1 if changed else 0)
            if argv[:3] == ('gh', 'pr', 'list'):
                return done(stdout='41\n' if open_pr else '')
            return done(stdout=held)

        fake = FakeRun(reply)
        with mock.patch.object(self.script, 'run', fake):
            return self.script.should_publish('o/r', self.text), fake

    def test_each_case(self):
        # A branch still holding the text, its pull request closed, is proposed again.
        for changed, open_pr, held, expected in ((False, True, 'other', False), (True, False, '', True),
                                                 (True, False, self.text, True), (True, True, self.text, False),
                                                 (True, True, 'other', True)):
            with self.subTest(changed=changed, open_pr=open_pr, held=held[:5]):
                decided, fake = self.decide(changed, open_pr, held)
                self.assertIs(decided, expected)
                self.assertEqual(fake.calls[0], ('git', 'diff', '--quiet', '--', self.script.PATH))
                if open_pr and changed:
                    self.assertEqual(fake.calls[-1], ('gh', 'api', '-H', 'Accept: application/vnd.github.raw',
                                                      'repos/o/r/contents/{}?ref={}'.format(self.script.PATH,
                                                                                            self.script.BRANCH)))
                elif changed:
                    self.assertEqual(fake.made('gh', 'api'), [])

    def test_a_branch_copy_it_cannot_read_is_proposed_again(self):
        fake = FakeRun(lambda argv: done(stdout='41\n') if argv[:3] == ('gh', 'pr', 'list') else done(1))
        with mock.patch.object(self.script, 'run', fake):
            self.assertIs(self.script.should_publish('o/r', self.text), True)

    def test_the_open_pull_request_is_this_repositorys_into_base(self):
        """Listed by the repository, the bot's branch, the base and the state, a fork's branch of that name left
        out: no other pull request into ``develop`` is the bot's."""
        fake = FakeRun(lambda argv: done(stdout='41\n'))
        with mock.patch.object(self.script, 'run', fake):
            self.assertEqual(self.script.open_pull_request('o/r'), '41')
        self.assertEqual(fake.made('gh', 'pr', 'list'), [
            ('gh', 'pr', 'list', '--repo', 'o/r', '--head', 'bot/issue-pr-kinds', '--base', 'develop',
             '--state', 'open', '--json', 'number,isCrossRepository',
             '--jq', '.[] | select(.isCrossRepository | not) | .number')])

    def test_main_writes_the_decision(self):
        with tempfile.TemporaryDirectory() as tmp:
            output, kinds = pathlib.Path(tmp, 'out'), pathlib.Path(tmp, 'kinds.json')
            with mock.patch.dict(os.environ, {'GITHUB_OUTPUT': str(output)}), \
                    mock.patch.object(self.script, 'fetch', return_value={2: 'issue', 3: 'pr'}), \
                    mock.patch.object(self.script, 'should_publish', return_value=True) as decide, \
                    mock.patch('sys.stdout', new_callable=io.StringIO):
                self.assertEqual(self.script.main(['--github-output', '--output', str(kinds)]), 0)
            self.assertEqual(output.read_text('utf-8'), 'publish=true\n')
            self.assertEqual(decide.call_args[0][1], self.text)

    def test_the_repo_is_github_repository_else_this_one(self):
        self.assertEqual(self.script.REPO, 'JarryShaw/lorem')
        for env, expected in (({'GITHUB_REPOSITORY': 'o/r'}, 'o/r'), ({'GITHUB_REPOSITORY': ''}, self.script.REPO)):
            with self.subTest(env=env), tempfile.TemporaryDirectory() as tmp:
                with mock.patch.dict(os.environ, env), \
                        mock.patch.object(self.script, 'fetch', return_value={2: 'issue'}) as fetch, \
                        mock.patch('sys.stdout', new_callable=io.StringIO):
                    self.assertEqual(self.script.main(['--output', str(pathlib.Path(tmp, 'kinds.json'))]), 0)
                fetch.assert_called_once_with(expected)


class TestPublishing(Script):
    """``--publish`` moves only :data:`util.issue_pr_kinds.BRANCH` and opens its pull request once."""

    def publish(self, staged=True, remote='', pushes=('',), open_pr=False, bot_id='7'):
        results = list(pushes)
        branch = self.script.BRANCH

        def reply(argv):
            if argv[:3] == ('git', 'diff', '--cached'):
                return done(1 if staged else 0)
            if argv[:2] == ('git', 'ls-remote'):
                return done(stdout='{}\trefs/heads/{}\n'.format(remote, branch) if remote else '')
            if argv[:2] == ('git', 'push') and argv[-1].startswith('HEAD:'):
                stderr = results.pop(0)
                return done(1 if stderr else 0, stderr=stderr)
            if argv[:3] == ('gh', 'pr', 'list'):
                return done(stdout='41\n' if open_pr else '')
            if argv[:3] == ('gh', 'pr', 'create'):
                return done(stdout='https://github.com/o/r/pull/42\n')
            return done()

        fake = FakeRun(reply)
        with tempfile.TemporaryDirectory() as tmp:
            source = pathlib.Path(tmp, 'kinds.json')
            source.write_text(self.text, encoding='utf-8')
            with mock.patch.object(self.script, 'run', fake), \
                    mock.patch.object(self.script, 'OUTPUT', pathlib.Path(tmp, 'out.json')), \
                    mock.patch.object(self.script, 'body', side_effect=lambda text, url: '{}\n{}'.format(url, text)), \
                    mock.patch.dict(os.environ, {'APP_SLUG': 'lorem-release', 'APP_BOT_ID': bot_id}), \
                    mock.patch('sys.stdout', new_callable=io.StringIO) as out:
                self.assertEqual(self.script.publish('o/r', source, 'https://run'), 0)
                self.assertEqual(pathlib.Path(tmp, 'out.json').read_text('utf-8'), self.text)
            fake.printed = out.getvalue()
        return fake

    def test_nothing_staged_pushes_nothing(self):
        fake = self.publish(staged=False)
        self.assertEqual(fake.made('git', 'commit'), [])
        self.assertEqual(fake.made('git', '-c'), [])
        self.assertEqual(fake.made('git', 'push'), [])
        self.assertIn('is already as proposed; nothing to push', fake.printed)

    def test_a_new_branch_is_pushed_and_its_pull_request_opened(self):
        fake = self.publish()
        branch = self.script.BRANCH
        staged = fake.calls.index(('git', 'add', '--', self.script.PATH))
        self.assertLess(staged, fake.calls.index(('git', 'diff', '--cached', '--quiet')))
        self.assertEqual(fake.made('git', '-c'), [
            ('git', '-c', 'user.name=lorem-release[bot]', '-c',
             'user.email=7+lorem-release[bot]@users.noreply.github.com', 'commit', '--quiet', '-m',
             self.script.TITLE)])
        self.assertEqual(fake.made('git', 'ls-remote'),
                         [('git', 'ls-remote', '--heads', 'origin', 'refs/heads/' + branch)])
        self.assertEqual(fake.made('git', 'push'), [
            ('git', 'push', '--force-with-lease=refs/heads/{}:'.format(branch), 'origin',
             'HEAD:refs/heads/' + branch)])
        self.assertEqual(fake.made('gh', 'pr', 'create'), [
            ('gh', 'pr', 'create', '--repo', 'o/r', '--base', 'develop', '--head', branch,
             '--title', self.script.TITLE, '--body', 'https://run\n' + self.text)])
        self.assertIn('opened https://github.com/o/r/pull/42', fake.printed)

    def test_an_open_pull_request_is_updated_by_the_push_alone(self):
        fake = self.publish(remote='a' * 40, open_pr=True)
        self.assertEqual(fake.made('git', 'push')[0][2],
                         '--force-with-lease=refs/heads/{}:{}'.format(self.script.BRANCH, 'a' * 40))
        self.assertEqual(fake.made('gh', 'pr', 'create'), [])
        self.assertIn('updated pull request #41', fake.printed)

    def test_a_workflow_change_on_develop_recreates_the_branch(self):
        """A push refused for the workflows permission deletes the branch under its lease and pushes it
        afresh, and one pull request opens from it, the fake listing none open."""
        fake = self.publish(remote='a' * 40, pushes=('refusing {}'.format(self.script.WORKFLOWS_REFUSAL), ''))
        ref = 'refs/heads/' + self.script.BRANCH
        lease = '--force-with-lease={}:'.format(ref)
        pushes = fake.made('git', 'push')
        self.assertEqual(pushes, [('git', 'push', lease + 'a' * 40, 'origin', 'HEAD:' + ref),
                                  ('git', 'push', lease + 'a' * 40, 'origin', ':' + ref),
                                  ('git', 'push', lease, 'origin', 'HEAD:' + ref)])
        created = fake.made('gh', 'pr', 'create')
        self.assertEqual(len(created), 1)
        self.assertGreater(fake.calls.index(created[0]), fake.calls.index(pushes[-1]))
        self.assertEqual(created[0][created[0].index('--head') + 1], self.script.BRANCH)
        self.assertEqual(created[0][created[0].index('--base') + 1], 'develop')
        # The branch exists here with no pull request open, so the log promises none closing.
        self.assertIn('its open pull request, if any, closes and a new one opens', fake.printed)

    def test_the_commit_is_the_apps(self):
        """Made as the App's bot, its id in the address where the id is a number; a slug naming no App is
        refused before anything runs."""
        for bot_id, email in (('7', '7+lorem-release[bot]'), ('', 'lorem-release[bot]'),
                              ('id', 'lorem-release[bot]')):
            with self.subTest(bot_id=bot_id):
                commit, = self.publish(bot_id=bot_id).made('git', '-c')
                self.assertIn('user.email={}@users.noreply.github.com'.format(email), commit)
        for slug in ('', 'not a slug', None):
            fake = FakeRun(lambda argv: done())
            with self.subTest(slug=slug), mock.patch.object(self.script, 'run', fake), \
                    mock.patch.dict(os.environ, {'APP_SLUG': slug or ''}), self.assertRaises(ValueError):
                if slug is None:
                    del os.environ['APP_SLUG']
                self.script.publish('o/r', pathlib.Path('unread.json'), 'https://run')
            self.assertEqual(fake.calls, [])

    def test_main_publishes_and_fetches_nothing(self):
        argv = ['--repo', 'o/r', '--publish', 'kinds.json', '--run-url', 'https://run']
        with mock.patch.object(self.script, 'fetch', side_effect=AssertionError('fetched')), \
                mock.patch.object(self.script, 'publish', return_value=0) as publish:
            self.assertEqual(self.script.main(argv), 0)
        publish.assert_called_once_with('o/r', pathlib.Path('kinds.json'), 'https://run')
        # With no --run-url, it names no run.
        with mock.patch.object(self.script, 'fetch', side_effect=AssertionError('fetched')), \
                mock.patch.object(self.script, 'publish', return_value=0) as publish:
            self.assertEqual(self.script.main(argv[:-2]), 0)
        publish.assert_called_once_with('o/r', pathlib.Path('kinds.json'), '')

    def test_another_push_failure_raises(self):
        with self.assertRaisesRegex(RuntimeError, 'git push failed'):
            self.publish(remote='a' * 40, pushes=('rejected: stale info',))

    def test_a_template_with_no_placeholder_ends_with_the_description(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp, 'template.md')
            path.write_text('- [ ] `test`\n\n', encoding='utf-8')
            with mock.patch.object(self.script, 'TEMPLATE', path):
                text = self.script.body(self.text, 'https://run')
        self.assertTrue(text.startswith('- [x] `test`\n\nRegenerated `'), text)
        self.assertTrue(text.endswith(' rather than this branch.\n'), text)

    def test_the_body_fills_in_the_template(self):
        if not self.script.TEMPLATE.is_file():
            self.skipTest('.github/ is not shipped in the source distribution')
        boxes = [line for line in self.script.TEMPLATE.read_text(encoding='utf-8').splitlines()
                 if line.startswith('- [ ] ')]
        text = self.script.body(self.text, 'https://run')
        self.assertIn('- [x] `test`', text)
        self.assertEqual(text.count('- [x] '), 1)
        self.assertEqual(text.count('- [ ] '), len(boxes) - 1)
        self.assertIn("passes, and a test case covers the change -- not run here; this pull request's checks run it",
                      text)
        self.assertIn('up to #3', text)
        self.assertIn('Opened by the Issue and PR Kinds workflow (https://run); a later run', text)
        # With no run, it names none.
        self.assertIn('Opened by the Issue and PR Kinds workflow; a later run', self.script.body(self.text, ''))
        # The description takes the placeholder's line, under its heading.
        self.assertIn('### Description of Your *Pull Request* and Other Information\n\nRegenerated `', text)
        self.assertTrue(text.endswith(' rather than this branch.\n'), text[-40:])
        self.assertNotIn('Explanation of your *pull request*', text)
        self.assertIn('[Searched]', text)


class TestRun(Script):
    """:func:`util.issue_pr_kinds.run` itself, which :class:`FakeRun` stands in for everywhere else."""

    def test_a_failure_raises_unless_check_is_false(self):
        fail = (sys.executable, '-c', 'import sys; print("why", file=sys.stderr); sys.exit(3)')
        with self.assertRaises(RuntimeError) as caught:
            self.script.run(*fail)
        self.assertEqual(str(caught.exception), '{} -c failed (3): why'.format(sys.executable))
        self.assertEqual(self.script.run(*fail, check=False).returncode, 3)
        self.assertEqual(self.script.run(sys.executable, '-c', 'print("out")').stdout, 'out\n')


if __name__ == '__main__':
    unittest.main()
