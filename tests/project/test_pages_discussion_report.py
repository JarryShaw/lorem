# -*- coding: utf-8 -*-
"""#137: GitHub Pages' ``discussion`` job, which posts a run's report to Discussions.

* :class:`TestTheJob` pins :file:`deploy-pages.yml`: ``discussion`` alone holds
  ``discussions: write``, checks out the script and its helper alone, reads no
  artifact, and posts to ``deploy-pages: documentation build report``, as
  ``push`` after a ``workflow_run`` and as ``scheduled`` on the schedule. Its
  ``if:`` is evaluated, with ``deploy-pages``' own, by
  :func:`~tests.project.test_pages_versions.holds`: the build runs only on a gate
  that passed or skipped, and the report posts where the build ran or the gate
  did not complete, and never on a pull request, a manual run or a verdict for
  another commit.
* :class:`TestThePostStep` runs ``Post the report to Discussions`` with a
  stand-in ``python3``: the status it passes and the report it writes.

Ported from DictDumper's. Each test reads the workflow, so it skips without PyYAML,
and in the source distribution, which does not ship it.

"""

from __future__ import annotations

#: Test tier (#172): reads deploy-pages.yml and runs its post step under bash, a question about the tree.
__tier__ = 'LATEST'

import json
import os
import pathlib
import shutil
import subprocess  # nosec: B404
import tempfile
import unittest
from typing import TYPE_CHECKING

from tests import _workflows
from tests._bash import bash_argv
from tests.project.test_codeql_report import CATEGORY, FAKE_PYTHON, RUN, choose, write_launcher
from tests.project.test_pages_versions import OTHER, PAGES, github, holds, shipped

if TYPE_CHECKING:
    from typing import Any

TITLE = 'deploy-pages: documentation build report'
REPORT = 'report/pages-report.md'
POSTER = {'contents': 'read', 'discussions': 'write'}
POST = 'Post the report to Discussions'
RESULTS = ('success', 'failure', 'cancelled', 'skipped')
BASH = shutil.which('bash') is not None and os.name != 'nt'


def workflow() -> dict[str, Any]:
    shipped(_workflows.WORKFLOWS / PAGES)
    return _workflows.load(PAGES)


def discussion() -> dict[str, Any]:
    return workflow()['jobs']['discussion']


def posting() -> dict[str, Any]:
    """The ``discussion`` job's post step, which must be the only one so named."""
    [step] = [entry for entry in discussion()['steps'] if entry.get('name') == POST]
    return step


def runs(event: str, gate: str, build: str, run: dict[str, str] | None = None) -> bool:
    """Whether ``discussion`` runs on ``event`` after a ``gate`` and a ``deploy-pages`` of those results."""
    context = {'github': github(event, run), 'needs': {
        'gate': {'result': gate}, 'deploy-pages': {'result': build}, 'publish-pages': {'result': 'skipped'}}}
    return holds(discussion()['if'], context)


class TestTheJob(unittest.TestCase):
    """``discussion`` after ``gate``, ``deploy-pages`` and ``publish-pages``."""

    def setUp(self) -> None:
        workflow()  # skips the test, not each subtest, without .github/

    def test_only_the_posting_job_writes_discussions(self) -> None:
        spec = workflow()
        self.assertEqual(spec['permissions'], {})
        self.assertEqual(spec['env'], {'REPORT_CATEGORY': CATEGORY})
        self.assertEqual(sorted(spec['jobs']), ['deploy-pages', 'discussion', 'gate', 'publish-pages'])
        self.assertEqual(discussion()['permissions'], POSTER)

    def test_the_job_never_fails_the_run_and_runs_the_script_alone(self) -> None:
        job = discussion()
        self.assertEqual(job['needs'], ['gate', 'deploy-pages', 'publish-pages'])
        self.assertIs(job['continue-on-error'], True)
        self.assertNotIn('environment', job)
        checkout, retry, post = job['steps']
        self.assertTrue(_workflows.pinned(checkout['uses'], 'actions/checkout'), checkout['uses'])
        # The script imports util/_actions.py, and nothing else of the tree runs.
        self.assertEqual(checkout['with'], {'sparse-checkout': 'util/_actions.py\nutil/discussion_report.py\n',
                                            'sparse-checkout-cone-mode': False, 'persist-credentials': False})
        # The checkout's second attempt.
        self.assertEqual((retry['uses'], retry['with']), (checkout['uses'], checkout['with']))
        self.assertEqual(post['name'], POST)
        self.assertIs(post['continue-on-error'], True)

    def test_it_posts_where_the_build_ran_or_the_gate_did_not_complete(self) -> None:
        for event, gate, build in (('schedule', 'success', 'success'), ('schedule', 'success', 'failure'),
                                   ('schedule', 'success', 'cancelled'), ('schedule', 'failure', 'skipped'),
                                   ('schedule', 'cancelled', 'skipped'), ('workflow_run', 'skipped', 'success'),
                                   ('workflow_run', 'skipped', 'failure')):
            with self.subTest(event=event, gate=gate, deploy_pages=build):
                self.assertTrue(runs(event, gate, build))
        # A build that never started after a green gate: the run was cancelled.
        self.assertFalse(runs('schedule', 'success', 'skipped'))

    def test_only_a_gate_that_passed_or_skipped_lets_the_build_run(self) -> None:
        """Per gate result on the schedule, whether ``deploy-pages`` runs, and whether ``discussion`` posts a line of
        its own where it skipped.

        ``abandoned`` is the undocumented result GitHub gives a job no runner acquired, and the last one stands for a
        result it adds later: neither completed, so each blocks the build as a failure does.
        """
        build = workflow()['jobs']['deploy-pages']['if']
        for gate, builds in (('success', True), ('skipped', True), ('failure', False), ('cancelled', False),
                             ('abandoned', False), ('a-result-github-adds-later', False)):
            with self.subTest(gate=gate):
                context = {'github': github('schedule'), 'needs': {'gate': {'result': gate}}}
                self.assertIs(holds(build, context), builds)
                self.assertIs(runs('schedule', gate, 'skipped'), not builds)

    def test_never_on_a_pull_request_or_a_manual_run(self) -> None:
        """A pull request's checks are its report, and the thread would read a manual run as a real one."""
        for event in ('pull_request', 'workflow_dispatch'):
            for gate in RESULTS:
                for build in RESULTS:
                    with self.subTest(event=event, gate=gate, deploy_pages=build):
                        self.assertFalse(runs(event, gate, build))

    def test_never_on_a_verdict_for_another_commit(self) -> None:
        """A ``workflow_run`` posts only where ``deploy-pages``' own ``if:`` built: a green push to ``main``."""
        build = workflow()['jobs']['deploy-pages']['if']
        for run, posts in (({}, True), ({'conclusion': 'failure'}, False), ({'event': 'pull_request'}, False),
                           ({'head_branch': 'develop'}, False), ({'head_sha': OTHER}, False)):
            context = {'github': github('workflow_run', run), 'needs': {'gate': {'result': 'skipped'}}}
            built = 'success' if holds(build, context) else 'skipped'
            with self.subTest(**run):
                self.assertIs(runs('workflow_run', 'skipped', built, run), posts)

    def test_the_mode_follows_the_event(self) -> None:
        """A ``workflow_run`` follows a push to ``main``; the schedule posts every run."""
        expression = posting()['env']['MODE']
        for event, mode in (('workflow_run', 'push'), ('schedule', 'scheduled')):
            with self.subTest(event=event):
                self.assertEqual(choose(expression, {'github': {'event_name': event}}), mode)

    def test_it_posts_its_report_to_its_thread(self) -> None:
        post = posting()
        self.assertEqual(post['env'], {
            'GH_TOKEN': '${{ github.token }}',
            'MODE': "${{ github.event_name == 'workflow_run' && 'push' || 'scheduled' }}",
            'GATE_RESULT': '${{ needs.gate.result }}',
            'BUILD_RESULT': '${{ needs.deploy-pages.result }}',
            'PUBLISH_RESULT': '${{ needs.publish-pages.result }}',
        })
        command = ' '.join(post['run'][post['run'].index(RUN):].replace('\\\n', ' ').split())
        self.assertEqual(command, f'{RUN} --category "$REPORT_CATEGORY" --title \'{TITLE}\' --report {REPORT} '
                                  '--mode "$MODE" --status "$status"')
        self.assertTrue(TITLE.startswith(PAGES[:-len('.yml')] + ': '))


@unittest.skipIf(not BASH, 'needs bash and a POSIX shell')
class TestThePostStep(unittest.TestCase):
    """``Post the report to Discussions``, with a stand-in ``python3``."""

    def setUp(self) -> None:
        workflow()  # skips the test, not each subtest, without .github/

    def post(self, mode: str, gate: str, build: str, publish: str) -> tuple[list[str], str]:
        """The script's arguments, and the report the step wrote."""
        script = posting()['run']
        with tempfile.TemporaryDirectory(prefix='lorem-137-post-') as tmp:
            root = pathlib.Path(tmp)
            (root / 'bin').mkdir()
            (root / 'work').mkdir()
            write_launcher(root / 'bin', 'python3', FAKE_PYTHON)
            (root / 'step.sh').write_text(script, encoding='utf-8')
            env = {'PATH': f'{root / "bin"}{os.pathsep}{os.environ.get("PATH", "")}',
                   'FAKE_PYTHON_LOG': str(root / 'log.json'), 'REPORT_CATEGORY': CATEGORY, 'MODE': mode,
                   'GATE_RESULT': gate, 'BUILD_RESULT': build, 'PUBLISH_RESULT': publish}
            done = subprocess.run(bash_argv('-e', str(root / 'step.sh')), cwd=root / 'work',  # nosec: B603 B607
                                  env=env, capture_output=True, text=True, check=False, timeout=60)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            args = json.loads((root / 'log.json').read_text(encoding='utf-8'))['args']
            return args, (root / 'work' / REPORT).read_text(encoding='utf-8')

    def test_the_status_and_the_report(self) -> None:
        """The gate's result where nothing was built, the build's where it did not pass, the publish's otherwise."""
        # `(gate, deploy-pages, publish-pages, --status)`.
        for gate, build, publish, status in (
                ('success', 'success', 'success', 'success'), ('skipped', 'success', 'success', 'success'),
                ('skipped', 'success', 'failure', 'failure'), ('success', 'success', 'cancelled', 'cancelled'),
                ('success', 'failure', 'skipped', 'failure'), ('skipped', 'cancelled', 'skipped', 'cancelled'),
                ('failure', 'skipped', 'skipped', 'failure'), ('cancelled', 'skipped', 'skipped', 'cancelled')):
            for mode in ('push', 'scheduled'):
                with self.subTest(mode=mode, gate=gate, deploy_pages=build, publish_pages=publish):
                    self.assertEqual(self.post(mode, gate, build, publish), (
                        ['util/discussion_report.py', '--category', CATEGORY, '--title', TITLE, '--report', REPORT,
                         '--mode', mode, '--status', status],
                        f'### GitHub Pages\n\n- Gate: {gate}\n- Build: {build}\n- Publish: {publish}\n'))


if __name__ == '__main__':
    unittest.main()
