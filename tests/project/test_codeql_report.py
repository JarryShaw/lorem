# -*- coding: utf-8 -*-
"""#137: CodeQL's ``discussion`` job, which posts the open code-scanning alerts to Discussions.

* :class:`TestTheJob` pins :file:`codeql-analysis.yml`: ``discussion`` the one job
  holding ``security-events: read``, run after ``analyze`` on a push to ``main``
  or the schedule, never on a pull request or a push to ``develop``, whose alerts
  the report would not list; the mode each event maps to, the thread's title,
  and the status the report step hands on. The ``if:`` and the mode are
  evaluated, by :func:`holds` and :func:`choose`, rather than read as text.
* :class:`TestThePostStep` runs ``Post the report to Discussions`` with a
  stand-in ``python3``: the report step's status, or ``analyze``'s result where
  the step wrote none.
* :class:`TestTheReport` runs :file:`util/codeql_report.py` against a stand-in
  ``gh``: the request, every page read, the alerts by severity, the status each
  run gets, and a failed read that warns and leaves ``analyze``'s result.
  :class:`TestTheModule` loads it by path, so it imports ``util._actions``
  rather than ``_actions``.

The workflow tests skip without PyYAML, and in the source distribution, which
ships no :file:`.github/`; the script's tests need neither.

"""

from __future__ import annotations

#: Test tier (#172): reads the CodeQL workflow and drives util/codeql_report.py, which runs on one interpreter.
__tier__ = 'LATEST'

import importlib.util
import json
import os
import pathlib
import re
import shlex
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
REPORTER = ROOT / 'util' / 'codeql_report.py'
NAME = 'codeql-analysis.yml'
CATEGORY = 'CI reports'
TITLE = 'codeql-analysis: CodeQL report'
REPORT = 'report/codeql-report.md'
POSTER = {'contents': 'read', 'discussions': 'write', 'security-events': 'read'}
RESULTS = ('success', 'failure', 'cancelled', 'skipped')
#: The poster's command line, up to its first argument.
RUN = 'python3 util/discussion_report.py'
#: One ``&&`` operand of a job's ``if:``: a context path compared with a literal.
COMPARISON = re.compile(r"(?P<path>[a-z_]+(?:\.[a-z_-]+)+) (?P<op>==|!=) '(?P<value>[^']*)'")
#: An ``A == 'x' && 'y' || 'z'`` choice between two literals.
CHOICE = re.compile(r"\$\{\{ (?P<path>[a-z_]+(?:\.[a-z_-]+)+) == '(?P<value>[^']*)' "
                    r"&& '(?P<then>[^']*)' \|\| '(?P<otherwise>[^']*)' \}\}")
#: A stand-in ``python3``: writes its arguments to ``$FAKE_PYTHON_LOG``.
FAKE_PYTHON = textwrap.dedent('''\
    import json, os, sys
    with open(os.environ['FAKE_PYTHON_LOG'], 'w', encoding='utf-8') as file:
        json.dump({'args': sys.argv[1:]}, file)
''')
#: A stand-in ``gh``: logs its arguments to ``$FAKE_ALERTS_LOG`` and answers
#: ``$FAKE_ALERTS``, or fails as a token without the scope does.
FAKE_GH = textwrap.dedent('''\
    import json, os, sys
    with open(os.environ['FAKE_ALERTS_LOG'], 'a', encoding='utf-8') as file:
        file.write(json.dumps(sys.argv[1:]) + '\\n')
    answer = os.environ.get('FAKE_ALERTS')
    if not answer:
        print('gh: Resource not accessible by integration (HTTP 403)', file=sys.stderr)
        sys.exit(1)
    with open(answer, encoding='utf-8') as file:
        sys.stdout.write(file.read())
''')


def workflow() -> dict[str, Any]:
    if not _workflows.WORKFLOWS.is_dir():
        raise unittest.SkipTest('.github/ is not shipped in the source distribution')
    return _workflows.load(NAME)


def discussion() -> dict[str, Any]:
    return workflow()['jobs']['discussion']


def named(name: str) -> dict[str, Any]:
    [step] = [entry for entry in discussion()['steps'] if entry.get('name') == name]
    return step


def lookup(path: str, context: dict[str, Any]) -> Any:
    value: Any = context
    for key in path.split('.'):
        value = value[key]
    return value


def holds(condition: str, context: dict[str, Any]) -> bool:
    """Whether ``condition``, an ``always() && ...`` of comparisons, holds; :exc:`ValueError` for any other form."""
    found = re.fullmatch(r'\$\{\{ (.*) \}\}', condition.strip(), re.S)
    if found is None:
        raise ValueError(f'{condition!r} is not one expression')
    always, *operands = (operand.strip() for operand in found.group(1).split('&&'))
    if always != 'always()':
        raise ValueError(f'{condition!r} does not open with always()')
    result = True
    for operand in operands:
        match = COMPARISON.fullmatch(operand)
        if match is None:
            raise ValueError(f'{operand!r} is not a comparison with a literal')
        equal = lookup(match['path'], context) == match['value']
        result = result and (equal if match['op'] == '==' else not equal)
    return result


def choose(expression: str, context: dict[str, Any]) -> str:
    """What ``expression``, an ``A == 'x' && 'y' || 'z'``, evaluates to."""
    match = CHOICE.fullmatch(expression.strip())
    if match is None:
        raise ValueError(f'{expression!r} is not a choice between two literals')
    return match['then'] if lookup(match['path'], context) == match['value'] else match['otherwise']


def write_launcher(directory: pathlib.Path, name: str, source: str) -> None:
    """``directory/name``, a command running ``source`` on this interpreter."""
    script = directory / f'{name}.py'
    script.write_text(source, encoding='utf-8')
    launcher = directory / name
    launcher.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} {shlex.quote(str(script))} "$@"\n',
                        encoding='utf-8')
    launcher.chmod(0o755)


def alert(number: int, rule: str, level: str, security: str = '', path: str = 'lorem/a.py',
          line: int = 1) -> dict[str, Any]:
    """An alert as the code-scanning endpoint answers it, with the fields the report reads."""
    return {'number': number, 'state': 'open', 'html_url': f'https://github.com/o/r/security/code-scanning/{number}',
            'rule': {'id': rule, 'severity': level, 'security_severity_level': security or None},
            'most_recent_instance': {'location': {'path': path, 'start_line': line}}}


class TestTheJob(unittest.TestCase):
    """``discussion`` beside ``analyze``."""

    def test_only_the_posting_job_reads_the_alerts(self) -> None:
        spec = workflow()
        self.assertEqual(spec['env'], {'REPORT_CATEGORY': CATEGORY})
        self.assertEqual(sorted(spec['jobs']), ['analyze', 'discussion'])
        self.assertEqual(discussion()['permissions'], POSTER)
        for path in sorted(_workflows.WORKFLOWS.glob('*.yml')):
            for job_id, job in (_workflows.load(path.name).get('jobs') or {}).items():
                if job_id == 'discussion' and path.name == NAME:
                    continue
                with self.subTest(workflow=path.name, job=job_id):
                    self.assertNotEqual((job.get('permissions') or {}).get('security-events'), 'read')

    def test_the_job_never_fails_the_run(self) -> None:
        job = discussion()
        self.assertEqual(job['needs'], ['analyze'])
        self.assertIs(job['continue-on-error'], True)
        self.assertNotIn('environment', job)
        for entry in job['steps']:
            with self.subTest(step=entry.get('name') or entry.get('uses')):
                if 'uses' in entry:
                    self.assertTrue(_workflows.pinned(entry['uses'], 'actions/checkout'), entry['uses'])
                    self.assertIs(entry['with']['persist-credentials'], False)
                else:
                    self.assertIs(entry['continue-on-error'], True)

    @staticmethod
    def runs(event: str, ref: str, result: str) -> bool:
        context = {'github': {'event_name': event, 'ref': ref}, 'needs': {'analyze': {'result': result}}}
        return holds(discussion()['if'], context)

    def test_it_runs_after_a_push_or_the_schedule_but_never_a_pull_request(self) -> None:
        discussion()  # skips the test, not each subtest, without .github/
        for event, ref in (('push', 'refs/heads/main'), ('schedule', 'refs/heads/main'),
                           ('pull_request', 'refs/pull/144/merge')):
            for result in RESULTS:
                with self.subTest(event=event, analyze=result):
                    self.assertEqual(self.runs(event, ref, result), event != 'pull_request' and result != 'skipped')

    def test_a_push_to_develop_posts_nothing(self) -> None:
        """The report lists the default branch's alerts, so a ``develop`` push has none of its own."""
        self.assertIn('develop', workflow()['on']['push']['branches'])
        for result in RESULTS:
            with self.subTest(analyze=result):
                self.assertFalse(self.runs('push', 'refs/heads/develop', result))

    def test_the_mode_follows_the_event(self) -> None:
        expression = named('Post the report to Discussions')['env']['MODE']
        for event, mode in (('schedule', 'scheduled'), ('push', 'push')):
            with self.subTest(event=event):
                self.assertEqual(choose(expression, {'github': {'event_name': event}}), mode)

    def test_the_report_and_the_post(self) -> None:
        report = named('Write the report')
        self.assertEqual(report['id'], 'report')
        self.assertEqual(report['env'], {'GH_TOKEN': '${{ github.token }}',
                                         'ANALYZE_RESULT': '${{ needs.analyze.result }}'})
        self.assertEqual(report['run'].strip(),
                         f'python3 util/codeql_report.py --result "$ANALYZE_RESULT" --report {REPORT}')
        post = named('Post the report to Discussions')
        self.assertEqual(post['env'], {
            'GH_TOKEN': '${{ github.token }}',
            'MODE': "${{ github.event_name == 'schedule' && 'scheduled' || 'push' }}",
            'ANALYZE_RESULT': '${{ needs.analyze.result }}',
            'REPORT_STATUS': '${{ steps.report.outputs.status }}',
        })
        self.assertIn('status="${REPORT_STATUS:-$ANALYZE_RESULT}"', post['run'])
        command = ' '.join(post['run'][post['run'].index(RUN):].replace('\\\n', ' ').split())
        self.assertEqual(command, f'{RUN} --category "$REPORT_CATEGORY" --title \'{TITLE}\' --report {REPORT} '
                                  '--mode "$MODE" --status "$status"')
        self.assertTrue(TITLE.startswith(NAME[:-len('.yml')] + ': '))

    def test_no_other_job_runs_either_script(self) -> None:
        for job_id, job in workflow()['jobs'].items():
            if job_id != 'discussion':
                with self.subTest(job=job_id):
                    self.assertNotIn('discussion_report', json.dumps(job))
                    self.assertNotIn('codeql_report', json.dumps(job))

    def test_the_evaluators_refuse_what_they_do_not_model(self) -> None:
        context = {'github': {'event_name': 'push'}}
        for condition in ("${{ github.event_name == 'push' }}",
                          "${{ always() && github.event_name == 'push' || github.event_name == 'schedule' }}",
                          "always() && github.event_name == 'push'"):
            with self.subTest(condition=condition), self.assertRaises(ValueError):
                holds(condition, context)
        with self.assertRaises(ValueError):
            choose("${{ github.event_name }}", context)


@unittest.skipIf(shutil.which('bash') is None or os.name == 'nt', 'needs bash and a POSIX shell')
class TestThePostStep(unittest.TestCase):
    """``Post the report to Discussions``, as ``bash -e`` runs it, with a stand-in ``python3``."""

    def post(self, status: str, mode: str = 'push', result: str = 'success') -> list[str]:
        with tempfile.TemporaryDirectory(prefix='lorem-137-post-') as tmp:
            root = pathlib.Path(tmp)
            (root / 'bin').mkdir()
            (root / 'work' / 'report').mkdir(parents=True)
            (root / 'work' / REPORT).write_text('### CodeQL\n', encoding='utf-8')
            write_launcher(root / 'bin', 'python3', FAKE_PYTHON)
            script = root / 'step.sh'
            script.write_text(named('Post the report to Discussions')['run'], encoding='utf-8')
            env = {'PATH': f'{root / "bin"}{os.pathsep}{os.environ.get("PATH", "")}',
                   'FAKE_PYTHON_LOG': str(root / 'log.json'), 'REPORT_CATEGORY': CATEGORY,
                   'MODE': mode, 'ANALYZE_RESULT': result, 'REPORT_STATUS': status}
            done = subprocess.run(bash_argv('-e', str(script)), cwd=root / 'work', env=env,  # nosec: B603 B607
                                  capture_output=True, text=True, check=False, timeout=60)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            return json.loads((root / 'log.json').read_text(encoding='utf-8'))['args']

    def test_the_report_steps_status_is_passed_on(self) -> None:
        self.assertEqual(self.post('warning', mode='scheduled'), [
            'util/discussion_report.py', '--category', CATEGORY, '--title', TITLE, '--report', REPORT,
            '--mode', 'scheduled', '--status', 'warning'])

    def test_no_status_leaves_analyzes_result(self) -> None:
        self.assertEqual(self.post('', result='failure'), [
            'util/discussion_report.py', '--category', CATEGORY, '--title', TITLE, '--report', REPORT,
            '--mode', 'push', '--status', 'failure'])


@unittest.skipIf(os.name == 'nt', 'needs a POSIX shell')
class TestTheReport(unittest.TestCase):
    """:file:`util/codeql_report.py`, run by path as the step runs it, against a stand-in ``gh``."""

    def setUp(self) -> None:
        self.root = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(prefix='lorem-137-')))
        (self.root / 'bin').mkdir()
        write_launcher(self.root / 'bin', 'gh', FAKE_GH)
        self.answer = self.root / 'alerts.json'
        self.log = self.root / 'gh.log'
        self.output = self.root / 'output'
        self.report = self.root / 'report' / 'codeql-report.md'

    def run_report(self, answer: Any = None, raw: str = '', result: str = 'success',
                   **extra: str) -> tuple[subprocess.CompletedProcess[str], str, str]:
        env = {key: value for key, value in os.environ.items() if not key.startswith(('GITHUB_', 'GH_'))}
        env.update(PATH=f'{self.root / "bin"}{os.pathsep}{env.get("PATH", "")}', GITHUB_REPOSITORY='o/r',
                   GH_TOKEN='token', GITHUB_OUTPUT=str(self.output), FAKE_ALERTS_LOG=str(self.log))
        if answer is not None or raw:
            self.answer.write_text(raw or json.dumps(answer), encoding='utf-8')
            env['FAKE_ALERTS'] = str(self.answer)
        env.update(extra)
        self.output.write_text('', encoding='utf-8')
        done = subprocess.run([sys.executable, '-B', str(REPORTER), '--result', result,  # nosec: B603
                               '--report', str(self.report)],
                              env=env, capture_output=True, text=True, check=False, timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done, self.report.read_text(encoding='utf-8'), self.output.read_text(encoding='utf-8')

    def test_a_command_line_without_the_result_or_the_report_exits_2(self) -> None:
        """Before anything is read or written."""
        env = {key: value for key, value in os.environ.items() if not key.startswith(('GITHUB_', 'GH_'))}
        env.update(PATH=f'{self.root / "bin"}{os.pathsep}{env.get("PATH", "")}', GITHUB_REPOSITORY='o/r',
                   GH_TOKEN='token', FAKE_ALERTS_LOG=str(self.log))
        for argv in (['--report', str(self.report)], ['--result', 'success']):
            with self.subTest(argv=argv):
                self.log.unlink(missing_ok=True)
                done = subprocess.run([sys.executable, '-B', str(REPORTER), *argv],  # nosec: B603
                                      env=env, capture_output=True, text=True, check=False, timeout=60)
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                self.assertFalse(self.log.exists())

    def test_the_request(self) -> None:
        self.run_report([])
        [args] = [json.loads(line) for line in self.log.read_text(encoding='utf-8').splitlines()]
        self.assertEqual(args, ['api', '--paginate', '--method', 'GET', 'repos/o/r/code-scanning/alerts',
                                '-f', 'state=open', '-f', 'tool_name=CodeQL', '-F', 'per_page=100'])

    def test_no_alert_is_a_success(self) -> None:
        done, report, output = self.run_report([])
        self.assertEqual(output, 'status=success\n')
        self.assertEqual(report, '### CodeQL\n\n- Analysis: `success`\n- Open code-scanning alerts: 0\n\n'
                                 'No code-scanning alert is open.\n')
        self.assertNotIn('::warning', done.stdout)

    def test_an_open_alert_makes_a_success_a_warning(self) -> None:
        for alerts in ([alert(1, 'py/a', 'note')], [alert(1, 'py/a', 'error', 'high'), alert(2, 'py/b', 'note')]):
            with self.subTest(alerts=len(alerts)):
                done, _, output = self.run_report(alerts)
                self.assertEqual(output, 'status=warning\n')
                self.assertNotIn('::warning', done.stdout)

    def test_analyzes_own_result_stands(self) -> None:
        for result in ('failure', 'cancelled'):
            for alerts in ([], [alert(1, 'py/a', 'error')]):
                with self.subTest(result=result, alerts=len(alerts)):
                    _, report, output = self.run_report(alerts, result=result)
                    self.assertEqual(output, f'status={result}\n')
                    self.assertIn(f'- Analysis: `{result}`', report)
                    self.assertIn(f'- Open code-scanning alerts: {len(alerts)}', report)

    def test_every_page_is_read_and_filed_by_severity(self) -> None:
        """``--paginate`` writes one array a page; a security severity wins over the rule's own, and each is
        counted and listed in :data:`~util.codeql_report.SEVERITIES`' order."""
        pages = [[alert(3, 'py/clear-text-logging', 'error', 'high', 'lorem/b.py', 7),
                  alert(9, 'py/unused-import', 'note')],
                 [alert(4, 'py/path-injection', 'error', 'high'), alert(5, 'py/empty-except', 'warning'),
                  alert(6, 'py/weak-hash', 'warning', 'critical'), alert(7, 'py/x', 'warning', 'medium'),
                  alert(8, 'py/y', 'warning', 'low'), alert(10, 'py/z', 'error'), alert(11, 'py/w', 'none')]]
        for separator in ('', '\n'):
            with self.subTest(separator=separator):
                self.check_pages(separator.join(json.dumps(page) for page in pages) + separator)

    def check_pages(self, raw: str) -> None:
        _, report, output = self.run_report(raw=raw)
        self.assertEqual(output, 'status=warning\n')
        self.assertIn('- Analysis: `success`\n- Open code-scanning alerts: 9', report)
        table = [line for line in report.splitlines() if line.startswith('| ')][2:]
        self.assertEqual(table, ['| critical | 1 |', '| high | 2 |', '| medium | 1 |', '| low | 1 |', '| error | 1 |',
                                 '| warning | 1 |', '| note | 1 |', '| none | 1 |'])
        listed = [line for line in report.splitlines() if line.startswith('- [#')]
        self.assertEqual([re.match(r'- \[#(\d+)\]', line).group(1) for line in listed],  # type: ignore[union-attr]
                         ['6', '3', '4', '7', '8', '10', '5', '9', '11'])
        self.assertIn('- [#3](https://github.com/o/r/security/code-scanning/3) `py/clear-text-logging` at '
                      '`lorem/b.py:7` (high)', listed)

    def test_an_alert_missing_its_fields_is_still_listed(self) -> None:
        """No rule, severity, location or link: filed under ``none``, by number alone."""
        _, report, output = self.run_report([{'number': 2}, {'number': 1, 'rule': {'severity': 'bogus'}}])
        self.assertEqual(output, 'status=warning\n')
        self.assertEqual(report, '### CodeQL\n\n- Analysis: `success`\n- Open code-scanning alerts: 2\n\n'
                                 '| Severity | Open alerts |\n| --- | ---: |\n| none | 2 |\n\n'
                                 '- #1 `unknown rule` (none)\n- #2 `unknown rule` (none)\n')

    def test_one_array_of_them_all_reads_the_same(self) -> None:
        _, report, _ = self.run_report([alert(1, 'py/a', 'error'), alert(2, 'py/b', 'note')])
        self.assertIn('- Open code-scanning alerts: 2', report)

    def test_a_failed_read_warns_and_leaves_analyzes_result(self) -> None:
        """Nothing shows that no alert is open, so a failed read fabricates no ``success``."""
        for kind, kwargs in (('forbidden', {}), ('not json', {'raw': '<html>'}),
                             ('not a list', {'answer': {'message': 'no analysis found'}}),
                             ('no repository', {'answer': [], 'GITHUB_REPOSITORY': ''}),
                             ('no gh', {'answer': [], 'PATH': str(self.root / 'empty')})):
            for result in ('success', 'failure'):
                with self.subTest(kind=kind, result=result):
                    done, report, output = self.run_report(result=result, **kwargs)
                    warnings = [line for line in done.stdout.splitlines() if line.startswith('::warning')]
                    self.assertEqual(len(warnings), 1, done.stdout)
                    self.assertTrue(warnings[0].startswith('::warning title=CodeQL alerts not read::'), warnings[0])
                    self.assertEqual(output, f'status={result}\n')
                    self.assertTrue(report.startswith(
                        f'### CodeQL\n\n- Analysis: `{result}`\n- Open code-scanning alerts: unavailable\n\n'
                        'The open code-scanning alerts could not be read: '), report)


class TestTheModule(unittest.TestCase):
    """:file:`util/codeql_report.py` loaded by path, as a test or another script would load it."""

    def setUp(self) -> None:
        spec = importlib.util.spec_from_file_location('codeql_report', REPORTER)
        assert spec is not None and spec.loader is not None
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)

    def test_the_status_of_each_run(self) -> None:
        status, one = self.module.status, [alert(1, 'py/a', 'note')]
        for result in RESULTS:
            with self.subTest(result=result):
                self.assertEqual(status(result, None), result)
                self.assertEqual(status(result, []), result)
                self.assertEqual(status(result, one), 'warning' if result == 'success' else result)

    def test_a_security_severity_wins(self) -> None:
        severity = self.module.severity
        self.assertEqual(severity(alert(1, 'py/a', 'warning', 'critical')), 'critical')
        self.assertEqual(severity(alert(1, 'py/a', 'warning')), 'warning')
        self.assertEqual(severity({'rule': None}), 'none')


if __name__ == '__main__':
    unittest.main()
