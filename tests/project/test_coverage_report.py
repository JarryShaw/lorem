# -*- coding: utf-8 -*-
"""#137: the ``coverage`` job's report, and the comment Coverage Comment renders from it.

Ported from DictDumper#149 and DictDumper#422.

:file:`util/coverage_report.py` is run as the ``coverage`` job runs it, on data a
real ``coverage run --parallel-mode`` wrote for a scratch ``lorem`` package, and
its summary is then rendered by the script Coverage Comment's step runs, read out
of :file:`.github/workflows/coverage-comment.yml`. So the writer and the renderer
are held to one shape, and the renderer is shown to refuse an artifact that strays
from it. On a re-run, each reads the latest attempt's artifact.

The tests that measure need coverage, which the coverage leg, ``project-tests``
and ``gate`` install, so they skip elsewhere. The renderer and the workflow
tests skip without PyYAML, which the coverage leg does not install, and in the
source distribution, which ships no :file:`.github/`.

"""

from __future__ import annotations

#: Test tier (#172): drives util/coverage_report.py and reads its workflows, on one interpreter.
__tier__ = 'LATEST'

import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess  # nosec: B404
import sys
import tempfile
import textwrap
import unittest
from typing import TYPE_CHECKING

from tests import _workflows
from tests._bash import bash_argv

if TYPE_CHECKING:
    from typing import Any

ROOT = _workflows.ROOT
SCRIPT = ROOT / 'util' / 'coverage_report.py'
#: The scratch package, configured as :file:`.coveragerc` configures lorem: a
#: top-level module with a branch, and a subpackage.
PACKAGE = {
    '.coveragerc': '[run]\nbranch = True\nsource = lorem\n',
    'lorem/__init__.py': 'from lorem.mod import pick\n',
    'lorem/mod.py': 'def pick(flag):\n    if flag:\n        return 1\n    return 2\n',
    'lorem/sub/__init__.py': '',
    'lorem/sub/deep.py': 'def deep():\n    return 3\n',
    'run.py': 'import lorem\nfrom lorem.sub import deep\nlorem.pick(True)\ndeep.deep()\n',
}
SHA = '0123456789abcdef' * 2 + '01234567'


def needs_coverage() -> None:
    """Skip the caller where coverage, which the coverage leg, ``project-tests`` and ``gate`` install, is not
    installed."""
    if importlib.util.find_spec('coverage') is None:
        raise unittest.SkipTest('coverage, which the coverage leg, project-tests and gate install, is not installed')


def renderer() -> str:
    """The Python Coverage Comment's step feeds the artifact to, from its heredoc."""
    if not _workflows.WORKFLOWS.is_dir():
        raise unittest.SkipTest('.github/ is not shipped in the source distribution')
    (step,) = _workflows.steps('coverage-comment.yml', 'comment')
    found = re.search(r"<<'PY'\n(.*?)\nPY\n", step['run'], re.S)
    assert found is not None, 'the comment step has no Python heredoc'
    return found.group(1)


class TestTheReport(unittest.TestCase):
    """The ``coverage`` job's ``Report coverage`` step, in a scratch checkout."""

    def setUp(self) -> None:
        self.work = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(prefix='lorem-137-')))
        for path, text in PACKAGE.items():
            (self.work / path).parent.mkdir(parents=True, exist_ok=True)
            (self.work / path).write_text(text, encoding='utf-8')
        self.part = self.work / 'coverage-data'
        self.part.mkdir()
        self.page = self.work / 'step-summary.md'
        self.env = {'PATH': os.environ.get('PATH', ''), 'GITHUB_STEP_SUMMARY': str(self.page),
                    'PYTHON': '3.15', 'SHA': SHA, 'LC_ALL': 'C'}

    def measure(self, outcome: str = 'success') -> None:
        """What the coverage leg uploads: its data files and its tests' outcome."""
        needs_coverage()
        result = subprocess.run([sys.executable, '-m', 'coverage', 'run', '--parallel-mode', 'run.py'],  # nosec: B603
                                cwd=self.work, env=self.env, capture_output=True, text=True, check=False, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for path in self.work.glob('.coverage.*'):
            shutil.move(str(path), str(self.part / path.name))
        (self.part / 'coverage-tests-outcome').write_text(outcome + '\n', encoding='utf-8')

    def report(self) -> tuple[int, str]:
        result = subprocess.run([sys.executable, '-B', str(SCRIPT), 'coverage-data'],  # nosec: B603
                                cwd=self.work, env=self.env, capture_output=True, text=True, check=False, timeout=60)
        return result.returncode, result.stdout + result.stderr

    def render(self, summary: Any) -> subprocess.CompletedProcess[str]:
        """Coverage Comment's renderer, run on ``summary`` as the artifact."""
        artifact = self.work / 'artifact.json'
        artifact.write_text(json.dumps(summary), encoding='utf-8')
        script = self.work / 'render.py'
        script.write_text(textwrap.dedent(renderer()), encoding='utf-8')
        env = dict(self.env, HEAD_SHA=SHA, RUN_CONCLUSION='success', RUN_URL='https://example.invalid/run')
        return subprocess.run([sys.executable, '-I', str(script), str(artifact)],  # nosec: B603
                              cwd=self.work, env=env, capture_output=True, text=True, check=False, timeout=60)

    def test_the_summary_counts_each_module_and_the_comment_renders_it(self) -> None:
        self.measure('failure')
        status, output = self.report()
        self.assertEqual(status, 0, output)
        summary = json.loads((self.work / 'coverage-comment' / 'coverage-summary.json').read_text(encoding='utf-8'))
        self.assertEqual(set(summary), {'total', 'tests', 'modules', 'python'})
        self.assertEqual((summary['tests'], summary['python']), ('failure', '3.15'))
        self.assertEqual([row[0] for row in summary['modules']], ['lorem/__init__.py', 'lorem/mod.py', 'lorem/sub'])
        # mod.py: 4 statements, 1 missed, 2 branches, 1 partial, so 4 of its 6 lines and branches covered.
        self.assertEqual(summary['modules'][1][1:], [4, 1, 2, 1, 66.67])
        self.assertTrue(0 < summary['total'] < 100)
        self.assertTrue((self.work / 'coverage-html' / 'index.html').is_file())

        self.assertIn('coverage-data: 1 data files, tests failure\n', output)
        self.assertEqual(self.page.read_text(encoding='utf-8'), '\n'.join([
            f"**Coverage: {summary['total']:.2f}%** -- **tests failure**, so this is partial (Python 3.15, "
            f'`{SHA[:9]}`)', '', '| Module | Statements | Missed | Branches | Partial | Cover |',
            '|---|--:|--:|--:|--:|--:|', '| `lorem/__init__.py` | 1 | 0 | 0 | 0 | 100.00% |',
            '| `lorem/mod.py` | 4 | 1 | 2 | 1 | 66.67% |', '| `lorem/sub` | 2 | 0 | 0 | 0 | 100.00% |', '',
            'Per-file detail: the `coverage-html` artifact of this run.', '']))

        rendered = self.render(summary)
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        self.assertEqual(rendered.stdout, '\n'.join([
            f"**Coverage: {summary['total']:.2f}%** -- **tests failure**, so this is partial (Python 3.15, "
            f'`{SHA[:9]}`, Unit Tests run success)', '',
            '| Module | Statements | Missed | Branches | Partial | Cover |', '|---|--:|--:|--:|--:|--:|',
            '| `lorem/__init__.py` | 1 | 0 | 0 | 0 | 100.00% |',
            '| `lorem/mod.py` | 4 | 1 | 2 | 1 | 66.67% |', '| `lorem/sub` | 2 | 0 | 0 | 0 | 100.00% |', '',
            'Per-file detail: the `coverage-html` artifact of [this run](https://example.invalid/run).', '',
            '<!-- lorem-coverage-report -->', '']))

    def test_a_total_over_passing_tests_is_not_partial(self) -> None:
        self.measure()
        status, output = self.report()
        self.assertEqual(status, 0, output)
        summary = json.loads((self.work / 'coverage-comment' / 'coverage-summary.json').read_text(encoding='utf-8'))
        head = f"**Coverage: {summary['total']:.2f}%** (Python 3.15, `{SHA[:9]}`"
        self.assertEqual(self.page.read_text(encoding='utf-8').splitlines()[0], head + ')')
        self.assertEqual(self.render(summary).stdout.splitlines()[0], head + ', Unit Tests run success)')

    def test_the_comment_refuses_an_artifact_off_the_shape(self) -> None:
        good = {'total': 90.0, 'tests': 'success', 'python': '3.15',
                'modules': [['lorem/__init__.py', 10, 1, 4, 1, 85.71]]}
        self.assertEqual(self.render(good).returncode, 0)
        for label, summary in (
                ('markup in a name', dict(good, modules=[['lorem/<img src=x>', 10, 1, 4, 1, 85.71]])),
                ('a name in another package', dict(good, modules=[['tests/__init__.py', 10, 1, 4, 1, 85.71]])),
                ('a name off the package', dict(good, modules=[['../etc/passwd', 10, 1, 4, 1, 85.71]])),
                ('a short row', dict(good, modules=[['lorem/__init__.py', 10, 1, 4, 85.71]])),
                ('a float count', dict(good, modules=[['lorem/__init__.py', 10.5, 1, 4, 1, 85.71]])),
                ('a boolean total', dict(good, total=True)),
                ('a negative total', dict(good, total=-1)),
                ('an unknown outcome', dict(good, tests='passed')),
                ('a version holding text', dict(good, python='3.15 [x](y)')),
                ('no version', {key: value for key, value in good.items() if key != 'python'})):
            with self.subTest(case=label):
                self.assertNotEqual(self.render(summary).returncode, 0)

    def test_data_that_did_not_arrive_reports_nothing(self) -> None:
        for outcome, why in ((True, 'no data in coverage-data'), (False, 'no coverage-tests-outcome in coverage-data')):
            with self.subTest(why=why):
                shutil.rmtree(self.part)
                self.part.mkdir()
                self.page.write_text('', encoding='utf-8')
                if outcome:
                    (self.part / 'coverage-tests-outcome').write_text('success\n', encoding='utf-8')
                else:
                    (self.part / '.coverage.host.1.x').write_text('', encoding='utf-8')
                status, output = self.report()
                self.assertEqual((status, output), (1, f'::error::Coverage data is incomplete: {why}.\n'))
                self.assertEqual(self.page.read_text(encoding='utf-8'), f'**Coverage not reported:** {why}.\n')
                self.assertFalse((self.work / 'coverage-comment').exists())

    def test_data_coverage_cannot_read_fails_the_step(self) -> None:
        needs_coverage()
        (self.part / 'coverage-tests-outcome').write_text('success\n', encoding='utf-8')
        (self.part / '.coverage.host.1.x').write_text('not a database', encoding='utf-8')
        status, output = self.report()
        self.assertEqual(status, 1, output)
        self.assertFalse(self.page.exists())
        self.assertFalse((self.work / 'coverage-comment').exists())


@unittest.skipIf(shutil.which('bash') is None or os.name == 'nt', 'needs bash and a POSIX shell')
class TestTheLatestAttempt(unittest.TestCase):
    """On a re-run, each artifact is the one the latest attempt wrote.

    A re-run's upload lands beside the earlier attempt's, so each is named by
    attempt and read by pattern. Each picking step is run here over the layout its
    download writes: download-artifact puts a lone match in ``path`` itself and each
    of several in ``path/<name>``; ``gh run download --pattern`` always the latter.

    """

    def setUp(self) -> None:
        if not _workflows.WORKFLOWS.is_dir():
            raise unittest.SkipTest('.github/ is not shipped in the source distribution')
        self.tmp = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(prefix='lorem-137-')))
        self.steps = _workflows.steps('unit-tests.yml', 'coverage')
        self.names = [step.get('name') for step in self.steps]
        (self.comment,) = _workflows.steps('coverage-comment.yml', 'comment')

    def bash(self, script: str, cwd: pathlib.Path, **env: str) -> str:
        """``script``'s output, run under ``bash -eu -o pipefail`` in ``cwd``."""
        path = self.tmp / 'step.sh'
        path.write_text(script, encoding='utf-8')
        command = bash_argv('-eu', '-o', 'pipefail', str(path))
        result = subprocess.run(command, cwd=cwd,  # nosec: B603 B607
                                env={'PATH': os.environ.get('PATH', ''), 'LC_ALL': 'C', **env},
                                capture_output=True, text=True, check=False, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    @staticmethod
    def lay_out(root: pathlib.Path, prefix: str, attempts: tuple[int, ...], isolate: bool) -> None:
        """Each attempt's artifact under ``root``, its file naming the attempt."""
        for attempt in attempts:
            part = root / f'{prefix}-{attempt}' if isolate else root
            part.mkdir(parents=True, exist_ok=True)
            (part / 'attempt').write_text(f'{attempt}\n', encoding='utf-8')

    def test_each_attempts_artifact_has_a_name_of_its_own(self) -> None:
        (leg,) = (step for step in _workflows.steps('unit-tests.yml', 'test')
                  if step.get('name') == 'Upload coverage data')
        self.assertEqual(leg['with']['name'], 'coverage-data-${{ github.run_attempt }}')
        download = self.steps[self.names.index('Download coverage data')]
        self.assertEqual(download['with'], {'pattern': 'coverage-data-*', 'path': 'coverage-data'})
        uploads = {step['name']: step['with']['name'] for step in self.steps
                   if str(step.get('uses', '')).startswith('actions/upload-artifact@')}
        self.assertEqual(uploads['Upload coverage summary'], 'coverage-summary-${{ github.run_attempt }}')

    def test_a_failing_run_still_hands_on_what_it_measured(self) -> None:
        """``!cancelled()``: the coverage leg uploads its data and its tests' outcome, and ``coverage`` its report,
        after a failure."""
        leg = {step.get('name'): step.get('if') for step in _workflows.steps('unit-tests.yml', 'test')}
        for name in ("Record the tests' outcome", 'Upload coverage data'):
            with self.subTest(step=name):
                self.assertEqual(leg[name], '${{ !cancelled() && matrix.coverage }}')
        for name in ('Upload coverage HTML report', 'Upload coverage summary'):
            with self.subTest(step=name):
                self.assertEqual(self.steps[self.names.index(name)]['if'], '${{ !cancelled() }}')

    def test_the_coverage_job_reports_the_latest_attempts_data(self) -> None:
        pick = self.steps[self.names.index("Pick the latest attempt's data")]
        report = self.steps[self.names.index('Report coverage')]
        self.assertEqual(self.names.index('Download coverage data') + 1, self.steps.index(pick))
        self.assertEqual(self.steps.index(pick) + 1, self.steps.index(report))
        self.assertEqual((pick['id'], report['env']['DATA']), ('data', '${{ steps.data.outputs.dir }}'))
        # A later attempt's data, (1, 2, 3) at attempt 2, is passed over.
        for attempts, run_attempt, latest in (((1,), 1, 1), ((1, 2), 2, 2), ((2,), 2, 2), ((9, 10), 10, 10),
                                              ((1, 2, 3), 2, 2)):
            with self.subTest(attempts=attempts, run_attempt=run_attempt):
                work = self.tmp / 'work-{}-{}'.format('-'.join(map(str, attempts)), run_attempt)
                self.lay_out(work / 'coverage-data', 'coverage-data', attempts, isolate=len(attempts) > 1)
                output = work / 'output'
                self.bash(pick['run'], work, GITHUB_OUTPUT=str(output), GITHUB_RUN_ATTEMPT=str(run_attempt))
                (line,) = output.read_text(encoding='utf-8').splitlines()
                self.assertTrue(line.startswith('dir='), line)
                self.assertEqual((work / line[4:] / 'attempt').read_text(encoding='utf-8'), f'{latest}\n')

    def test_coverage_comment_reads_the_latest_summary_up_to_its_attempt(self) -> None:
        """Through the guard after the loop, which posts nothing when every summary is from a later attempt."""
        run = self.comment['run']
        self.assertEqual(self.comment['env']['RUN_ATTEMPT'], '${{ github.event.workflow_run.run_attempt }}')
        self.assertIn('python3 - "$summary" > "$RUNNER_TEMP/body.md"', run)
        found = re.search(r'\n(summary=\n.*?\ndone\nif \[ -z "\$summary" \]; then\n.*?\nfi\n)', run, re.S)
        assert found is not None, 'the comment step picks no summary, or goes on without one'
        # The trap prints `summary` at the guard's `exit 0` as at the end.
        script = 'trap \'printf "summary=%s\\n" "$summary"\' EXIT\n' + found.group(1)
        for attempts, run_attempt, latest in (((1,), 1, 1), ((1, 2), 2, 2), ((2,), 2, 2), ((1,), 2, 1),
                                              ((1, 2), 1, 1), ((9, 10), 10, 10), ((2,), 1, None)):
            with self.subTest(attempts=attempts, run_attempt=run_attempt):
                work = self.tmp / 'comment-{}-{}'.format('-'.join(map(str, attempts)), run_attempt)
                self.lay_out(work, 'coverage-summary', attempts, isolate=True)
                output = self.bash(script, self.tmp, dir=str(work), RUN_ID='7', RUN_ATTEMPT=str(run_attempt))
                if latest is None:
                    self.assertEqual(output.splitlines(), [
                        f'::notice::Run 7 has no coverage-summary from attempt {run_attempt} or earlier.', 'summary='])
                else:
                    self.assertEqual(output.splitlines(), [
                        'summary={}'.format(work / f'coverage-summary-{latest}' / 'coverage-summary.json')])


if __name__ == '__main__':
    unittest.main()
