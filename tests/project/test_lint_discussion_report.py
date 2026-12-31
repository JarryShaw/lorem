# -*- coding: utf-8 -*-
"""#137: Lint's ``discussion`` job, which posts a run's report to Discussions.

* :class:`TestTheJob` pins :file:`lint.yml`: ``discussion`` alone holds
  ``discussions: write``, runs after ``lint`` on the schedule and on dispatch but
  never on a pull request, and posts the report ``lint`` uploads as
  ``scheduled`` to ``lint: weekly lint report``. The ``if:`` is evaluated, by
  :func:`~tests.project.test_codeql_report.holds`, rather than read as text.
* :class:`TestTheToolSteps` runs each linter step but actionlint with a
  stand-in ``make``: its summary block also lands in ``lint-summary.md``.
* :class:`TestThePylintBlock` runs the ``pylint`` step with a stand-in ``make``
  printing a log: the block counts the messages by class or says ``none``, and the
  step exits with ``make``'s status.
* :class:`TestTheReportStep` runs ``Write the run report``: each tool's outcome,
  then the summary blocks, and ``warning`` where an advisory step failed.
* :class:`TestThePostStep` runs ``Post the report to Discussions`` with a
  stand-in ``python3``: ``lint``'s result, or its ``status`` where it passed.

Each skips without PyYAML, and in the source distribution, which ships no
:file:`.github/`; the steps run under ``bash``.

"""

from __future__ import annotations

#: Test tier (#172): reads Lint's workflow and runs its steps' shell, a question about the tree.
__tier__ = 'LATEST'

import json
import os
import pathlib
import re
import subprocess  # nosec: B404
import tempfile
import textwrap
import unittest
from typing import TYPE_CHECKING

from tests import _workflows
from tests._bash import bash_argv
from tests.project.test_codeql_report import CATEGORY, FAKE_PYTHON, RUN, holds, write_launcher
from tests.project.test_discussion_report import FIRST_PARTY
from tests.project.test_lint_workflow import (ACTIONLINT, ADVISORY, BLOCKING, JOB, REPORTS, WORKFLOW, lint, named,
                                              needs_bash, needs_tree, needs_yaml)

if TYPE_CHECKING:
    from typing import Any

TITLE = 'lint: weekly lint report'
REPORT = 'report/lint-report.md'
POSTER = {'contents': 'read', 'discussions': 'write'}
POST = 'Post the report to Discussions'
RESULTS = ('success', 'failure', 'cancelled', 'skipped')
#: The linter steps, by name, advisory and blocking, as :mod:`tests.project.test_lint_workflow` orders them.
ADVISORY_TOOLS = tuple(name for name, _ in ADVISORY)
BLOCKING_TOOLS = tuple(name for name, _ in BLOCKING)
#: Every step the report reads an outcome of, in the report's order.
TOOLS = (*ADVISORY_TOOLS, *BLOCKING_TOOLS, ACTIONLINT)
#: What each tool step appends to the summary and to ``lint-summary.md``.
SUMMARY = '| tee -a "$RUNNER_TEMP/lint-summary.md" >> "$GITHUB_STEP_SUMMARY"'
#: A stand-in ``make``: prints its arguments and exits ``$FAKE_MAKE_STATUS``.
FAKE_MAKE = textwrap.dedent('''\
    import os, sys
    print('make', *sys.argv[1:])
    sys.exit(int(os.environ.get('FAKE_MAKE_STATUS', '0')))
''')
#: A stand-in ``make``: prints the file ``$FAKE_MAKE_LOG``, then exits ``$FAKE_MAKE_STATUS``.
REPLAY_MAKE = textwrap.dedent('''\
    import os, sys
    with open(os.environ['FAKE_MAKE_LOG'], encoding='utf-8') as file:
        sys.stdout.write(file.read())
    sys.exit(int(os.environ['FAKE_MAKE_STATUS']))
''')
#: A clean ``make pylint`` run's output.
CLEAN = '\n--------------------------------------------------------------------\nYour code has been rated at 10.00/10\n'
#: Three messages of two classes, as ``make pylint`` prints them.
FOUND = ('lorem/a.py:1:0: W1514: Using open without explicitly specifying an encoding (unspecified-encoding)\n'
         'lorem/b.py:2:0: C0301: Line too long (121/120) (line-too-long)\n'
         'lorem/c.py:3:0: W0611: Unused import os (unused-import)\n')


def discussion() -> dict[str, Any]:
    return lint()['jobs']['discussion']


def posting(name: str) -> dict[str, Any]:
    """The step ``name`` of the ``discussion`` job, which must be the only one so named."""
    [step] = [entry for entry in discussion()['steps'] if entry.get('name') == name]
    return step


def run_step(script: str, root: pathlib.Path, **env: str) -> subprocess.CompletedProcess[str]:
    """``script``, a step's ``run:``, as the runner's ``bash -e`` runs it, in ``root / 'work'``."""
    path = root / 'step.sh'
    path.write_text(script, encoding='utf-8')
    (root / 'work').mkdir(exist_ok=True)
    env = {'PATH': f'{root / "bin"}{os.pathsep}{os.environ.get("PATH", "")}', **env}
    return subprocess.run(bash_argv('-e', str(path)), cwd=root / 'work', env=env,  # nosec: B603 B607
                          capture_output=True, text=True, check=False, timeout=60)


@needs_tree
@needs_yaml
class TestTheJob(unittest.TestCase):
    """``discussion`` beside ``lint``."""

    def test_only_the_posting_job_writes_discussions(self) -> None:
        spec = lint()
        self.assertEqual(spec['permissions'], {})
        self.assertEqual(spec['env'], {'REPORT_CATEGORY': CATEGORY})
        self.assertEqual(sorted(spec['jobs']), ['discussion', JOB])
        self.assertEqual(spec['jobs'][JOB]['permissions'], {'contents': 'read'})
        self.assertEqual(discussion()['permissions'], POSTER)
        self.assertNotIn('discussion_report', json.dumps(spec['jobs'][JOB]))

    def test_the_job_never_fails_the_run(self) -> None:
        job = discussion()
        self.assertEqual(job['needs'], [JOB])
        self.assertIs(job['continue-on-error'], True)
        self.assertNotIn('environment', job)
        checkout, retry, *rest = job['steps']
        self.assertTrue(_workflows.pinned(checkout['uses'], 'actions/checkout'), checkout['uses'])
        # The script imports util/_actions.py, and nothing else of the tree runs.
        self.assertEqual(checkout['with'], {'sparse-checkout': 'util/_actions.py\nutil/discussion_report.py\n',
                                            'sparse-checkout-cone-mode': False, 'persist-credentials': False})
        # Its second attempt, which fails the job, as a lone checkout did, when it fails too.
        self.assertEqual((retry['name'], retry['uses'], retry['with']),
                         ('Retry the checkout', checkout['uses'], checkout['with']))
        self.assertNotIn('continue-on-error', retry)
        for entry in rest:
            with self.subTest(step=entry['name']):
                self.assertIs(entry['continue-on-error'], True)
                if 'uses' in entry:
                    self.assertTrue(any(_workflows.pinned(entry['uses'], action) for action in FIRST_PARTY))

    def test_it_runs_on_the_schedule_and_dispatch_but_never_a_pull_request(self) -> None:
        """Lint has no push trigger, so every run it posts is a scheduled or deliberate one."""
        self.assertEqual(set(lint()['on']), {'pull_request', 'schedule', 'workflow_dispatch'})
        for event in ('schedule', 'workflow_dispatch', 'pull_request'):
            for result in RESULTS:
                with self.subTest(event=event, lint=result):
                    context = {'github': {'event_name': event}, 'needs': {JOB: {'result': result}}}
                    self.assertEqual(holds(discussion()['if'], context),
                                     event != 'pull_request' and result != 'skipped')

    def test_it_posts_the_uploaded_report_as_scheduled(self) -> None:
        upload = named('Upload the run report')
        self.assertTrue(_workflows.pinned(upload['uses'], 'actions/upload-artifact'))
        self.assertEqual(upload['with']['name'], 'lint-report-${{ github.run_attempt }}')
        self.assertEqual(upload['with']['path'], '${{ runner.temp }}/lint-report.md')
        self.assertEqual(posting('Download the report')['with'], {'pattern': 'lint-report-*', 'path': 'report'})
        # The report of the attempt `lint` names, where the post reads it; tests.project.test_report_attempt runs it.
        self.assertIn('cp "$dir/lint-report.md" report/', posting("Pick the latest attempt's report")['run'])
        post = posting(POST)
        self.assertEqual(post['env'], {'GH_TOKEN': '${{ github.token }}', 'LINT_RESULT': '${{ needs.lint.result }}',
                                       'LINT_STATUS': '${{ needs.lint.outputs.status }}'})
        command = ' '.join(post['run'][post['run'].index(RUN):].replace('\\\n', ' ').split())
        self.assertEqual(command, f'{RUN} --category "$REPORT_CATEGORY" --title \'{TITLE}\' --report {REPORT} '
                                  '--mode scheduled --status "$status"')
        self.assertTrue(TITLE.startswith(WORKFLOW[:-len('.yml')] + ': '))

    def test_the_report_steps_come_last_and_skip_a_pull_request(self) -> None:
        job = lint()['jobs'][JOB]
        # tests.project.test_report_attempt evaluates `report-attempt`.
        self.assertEqual(set(job['outputs']), {'status', 'report-attempt'})
        self.assertEqual(job['outputs']['status'], '${{ steps.run-report.outputs.status }}')
        steps = job['steps']
        self.assertEqual([entry.get('name') for entry in steps][-2:], ['Write the run report', 'Upload the run report'])
        self.assertEqual(steps[-2]['id'], 'run-report')
        for entry in steps[-2:]:
            with self.subTest(step=entry['name']):
                self.assertEqual(entry['if'], REPORTS)
                self.assertIs(entry['continue-on-error'], True)
        self.assertEqual(steps[-2]['env'], {tool.upper(): f'${{{{ steps.{tool}.outcome }}}}' for tool in TOOLS})
        for tool in TOOLS:
            with self.subTest(tool=tool):
                self.assertEqual(named(tool)['id'], tool)
                self.assertIn(SUMMARY, named(tool)['run'])


@needs_tree
@needs_yaml
@needs_bash
class TestTheToolSteps(unittest.TestCase):
    """Each linter step, run with a stand-in ``make``, writes its block to both files."""

    def test_each_block_also_lands_in_lint_summary(self) -> None:
        for status in ('0', '1'):
            with self.subTest(make=status), tempfile.TemporaryDirectory(prefix='lorem-137-tools-') as tmp:
                root = pathlib.Path(tmp)
                (root / 'bin').mkdir()
                write_launcher(root / 'bin', 'make', FAKE_MAKE)
                summary = root / 'summary.md'
                for tool in (*ADVISORY_TOOLS, *BLOCKING_TOOLS):
                    done = run_step(named(tool)['run'], root, RUNNER_TEMP=str(root), GITHUB_STEP_SUMMARY=str(summary),
                                    FAKE_MAKE_STATUS=status)
                    self.assertEqual(str(done.returncode), status, done.stdout + done.stderr)
                copy = (root / 'lint-summary.md').read_text(encoding='utf-8')
                self.assertEqual(copy, summary.read_text(encoding='utf-8'))
                self.assertEqual([line for line in copy.splitlines() if line.startswith('### ')],
                                 [f'### {tool}' for tool in (*ADVISORY_TOOLS, *BLOCKING_TOOLS)])


@needs_tree
@needs_yaml
@needs_bash
class TestThePylintBlock(unittest.TestCase):
    """The ``pylint`` step's block, in the job summary and in ``lint-summary.md`` for the run report."""

    def run_pylint(self, log: str, status: int) -> tuple[int, list[str]]:
        """The step's exit status, and the lines of its block."""
        with tempfile.TemporaryDirectory(prefix='lorem-137-pylint-') as tmp:
            root = pathlib.Path(tmp)
            (root / 'bin').mkdir()
            write_launcher(root / 'bin', 'make', REPLAY_MAKE)
            (root / 'make.log').write_text(log, encoding='utf-8')
            summary = root / 'summary.md'
            done = run_step(named('pylint')['run'], root, RUNNER_TEMP=str(root), GITHUB_STEP_SUMMARY=str(summary),
                            FAKE_MAKE_LOG=str(root / 'make.log'), FAKE_MAKE_STATUS=str(status))
            block = summary.read_text(encoding='utf-8')
            self.assertEqual((root / 'lint-summary.md').read_text(encoding='utf-8'), block)
            return done.returncode, block.splitlines()

    def test_a_clean_run_says_none(self) -> None:
        """Without ``pipefail`` a pipeline's status is ``uniq``'s, so only its empty output tells a clean run."""
        self.assertEqual(self.run_pylint(CLEAN, 0),
                         (0, ['### pylint', '```', 'messages by class (C/E/R/W):', 'none', '```']))

    def test_messages_are_counted_by_class_and_the_status_kept(self) -> None:
        """pylint's status is a bit mask, 4 for a warning; the step is ``continue-on-error``, so it only warns."""
        status, lines = self.run_pylint(FOUND, 4)
        self.assertEqual(status, 4)
        self.assertEqual(lines[:3] + lines[-1:], ['### pylint', '```', 'messages by class (C/E/R/W):', '```'])
        counts = [re.fullmatch(r'\s*(\d+) ([A-Z])', line) for line in lines[3:-1]]
        self.assertTrue(all(counts), lines)
        self.assertEqual({match[2]: int(match[1]) for match in counts if match}, {'C': 1, 'W': 2})


@needs_tree
@needs_yaml
@needs_bash
class TestTheReportStep(unittest.TestCase):
    """``Write the run report``: each tool's outcome, then the summary blocks."""

    #: A run where every advisory tool found something.
    FOUND = {**{tool.upper(): 'failure' for tool in ADVISORY_TOOLS}, 'PYCODESTYLE': 'success', 'ACTIONLINT': 'success'}

    def report(self, blocks: str = '', **env: str) -> tuple[str, str]:
        """The report the step wrote, and the ``status`` it handed on."""
        with tempfile.TemporaryDirectory(prefix='lorem-137-report-') as tmp:
            root = pathlib.Path(tmp)
            (root / 'bin').mkdir()
            if blocks:
                (root / 'lint-summary.md').write_text(blocks, encoding='utf-8')
            output = root / 'output'
            output.write_text('', encoding='utf-8')
            done = run_step(named('Write the run report')['run'], root, RUNNER_TEMP=str(root),
                            GITHUB_OUTPUT=str(output), **env)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            report = (root / 'lint-report.md').read_text(encoding='utf-8')
            self.assertEqual(done.stdout, report)
            return report, output.read_text(encoding='utf-8')

    @staticmethod
    def lines(**env: str) -> str:
        kinds = {**dict.fromkeys(ADVISORY_TOOLS, 'advisory'),
                 **dict.fromkeys((*BLOCKING_TOOLS, ACTIONLINT), 'blocking')}
        return '### Lint\n\n' + ''.join(f'- {tool}, {kinds[tool]}: {env.get(tool.upper(), "not run")}\n'
                                        for tool in TOOLS)

    def test_an_advisory_finding_warns_and_the_blocks_follow(self) -> None:
        blocks = '### mypy\n```\nFound 3 errors in 2 files\n```\n'
        for tool in ADVISORY_TOOLS:
            env = {**dict.fromkeys(self.FOUND, 'success'), tool.upper(): 'failure'}
            with self.subTest(tool=tool):
                self.assertEqual(self.report(blocks, **env), (self.lines(**env) + '\n' + blocks, 'status=warning\n'))
        self.assertEqual(self.report(blocks, **self.FOUND),
                         (self.lines(**self.FOUND) + '\n' + blocks, 'status=warning\n'))

    def test_a_clean_run(self) -> None:
        clean = dict.fromkeys(self.FOUND, 'success')
        self.assertEqual(self.report(**clean), (self.lines(**clean), 'status=success\n'))

    def test_a_blocking_finding_alone_does_not_warn(self) -> None:
        """It fails the job, which the post step reads instead."""
        for tool in (*BLOCKING_TOOLS, ACTIONLINT):
            env = {**dict.fromkeys(self.FOUND, 'success'), tool.upper(): 'failure'}
            with self.subTest(tool=tool):
                self.assertEqual(self.report(**env), (self.lines(**env), 'status=success\n'))

    def test_a_job_that_stopped_before_the_tools(self) -> None:
        self.assertEqual(self.report(), (self.lines(), 'status=success\n'))
        skipped = {**dict.fromkeys(self.FOUND, 'skipped'), 'ACTIONLINT': 'success'}
        self.assertEqual(self.report(**skipped), (self.lines(**skipped), 'status=success\n'))


@needs_tree
@needs_yaml
@needs_bash
class TestThePostStep(unittest.TestCase):
    """``Post the report to Discussions``, with a stand-in ``python3``."""

    def post(self, result: str, status: str) -> list[str]:
        with tempfile.TemporaryDirectory(prefix='lorem-137-post-') as tmp:
            root = pathlib.Path(tmp)
            (root / 'bin').mkdir()
            (root / 'work' / 'report').mkdir(parents=True)
            (root / 'work' / REPORT).write_text('### Lint\n', encoding='utf-8')
            write_launcher(root / 'bin', 'python3', FAKE_PYTHON)
            done = run_step(posting(POST)['run'], root, FAKE_PYTHON_LOG=str(root / 'log.json'),
                            REPORT_CATEGORY=CATEGORY, LINT_RESULT=result, LINT_STATUS=status)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            return json.loads((root / 'log.json').read_text(encoding='utf-8'))['args']

    def test_the_status_it_passes(self) -> None:
        """``lint``'s ``status`` where it passed, its result otherwise."""
        for result, status, expected in (('success', 'warning', 'warning'), ('success', 'success', 'success'),
                                         ('success', '', 'success'), ('failure', 'warning', 'failure'),
                                         ('failure', '', 'failure'), ('cancelled', '', 'cancelled')):
            with self.subTest(result=result, status=status):
                self.assertEqual(self.post(result, status), [
                    'util/discussion_report.py', '--category', CATEGORY, '--title', TITLE, '--report', REPORT,
                    '--mode', 'scheduled', '--status', expected])


if __name__ == '__main__':
    unittest.main()
