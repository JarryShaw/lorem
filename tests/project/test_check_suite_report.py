# -*- coding: utf-8 -*-
"""#137: :file:`util/check_suite_report.py`, and :file:`.github/workflows/ci-reports.yml` that runs it.

Ported from DictDumper#162 and DictDumper#436.

* :class:`TestTheAssessment` covers :func:`assess`, :func:`nonblocking`,
  :func:`tested`, :func:`thread`, :func:`code` and :func:`render` on hand-made
  jobs. On a push, only a non-blocking leg's annotations count, PyPCAPKit's rule.
* :class:`TestTheSummaries` covers :func:`fit` and :func:`cut`, and the job
  summaries :func:`render` ends in.
* :class:`TestTheDownload` covers :func:`download`: each job's copy read to a
  bound, and nothing a link points at.
* :class:`TestTheScript` runs the script as the ``Write the run report`` step
  runs it, against a stand-in ``gh`` on ``PATH`` answering the check-suite query
  and the job summaries' download from a scratch state file. Nothing reaches GitHub.
* :class:`TestTheRelay` pins :file:`ci-reports.yml`: the workflows it relays,
  the default branch's scripts alone checked out, the legs each workflow's
  pattern names, and the KTLO legs' names the script reads as non-blocking.
* :class:`TestTheCopies` pins the relayed workflows' side: each step writing a
  summary through a script copies it, none running the tests does, and each job
  with a copy uploads it by attempt.

The workflow tests skip without PyYAML, and in the source distribution, which
ships no :file:`.github/`; the script's tests need neither.

"""

from __future__ import annotations

#: Test tier (#172): reads CI Reports and the workflows it relays, and drives util/check_suite_report.py.
__tier__ = 'LATEST'

import copy
import importlib.util
import json
import os
import pathlib
import re
import subprocess  # nosec: B404
import sys
import tempfile
import textwrap
import unittest
from typing import TYPE_CHECKING
from unittest import mock

from tests._workflows import ROOT, WORKFLOWS, load, pinned
from tests.project.test_file_size_caps import TESTS

if TYPE_CHECKING:
    from types import ModuleType
    from typing import Any

SCRIPT = ROOT / 'util' / 'check_suite_report.py'
RELAY = 'ci-reports.yml'
SHA = 'ab' * 20
REPO = 'JarryShaw/lorem'
RUN_URL = f'https://github.com/{REPO}/actions/runs/99'
WARNING = '::warning title=CI report not written::'
#: The relayed jobs whose steps are forced to succeed, each a KTLO leg, by ``(workflow stem, job)``.
KTLO_LEGS = {('unit-tests', 'test-ktlo'), ('python-compatibility', 'compatibility')}
#: The ``(KTLO)`` suffix a matrix job adds to a KTLO leg's name.
KTLO_SUFFIX = re.compile(r"\$\{\{ matrix\.ktlo && '(?P<suffix>[^']*)' \|\| '' \}\}")


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location('check_suite_report', SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


csr = load_script()


def job(name: str, conclusion: str = 'SUCCESS', *notes: tuple[str, str]) -> dict[str, Any]:
    """A check run as :data:`SUITE_QUERY` answers it, with ``(level, title)`` annotations."""
    return {'name': name, 'conclusion': conclusion,
            'annotations': {'nodes': [{'annotationLevel': level, 'title': title, 'message': ''}
                                      for level, title in notes]}}


RETRY = 'Retrying (Retry(total=4, connect=None)) after connection broken by NewConnectionError'


class TestTheAssessment(unittest.TestCase):
    """The status, and what the report lists, from the run's jobs."""

    def test_the_conclusion_sets_the_starting_status(self) -> None:
        for conclusion, status in (('success', 'success'), ('failure', 'failure'), ('timed_out', 'failure'),
                                   ('startup_failure', 'failure'), ('cancelled', 'cancelled'),
                                   ('stale', 'cancelled'), ('skipped', 'skipped'), ('neutral', 'skipped'),
                                   ('', 'failure')):
            with self.subTest(conclusion=conclusion):
                self.assertEqual(csr.assess(None, conclusion, 'push').status, status)
                self.assertEqual(csr.assess([], conclusion, 'scheduled').status, status)

    def test_a_job_that_did_not_pass_is_named_and_a_green_run_warns(self) -> None:
        nodes = [job('Python 3.11'), job('Docs build', 'FAILURE'), job('Lint', 'SKIPPED'), job('X', None)]
        found = csr.assess(nodes, 'success', 'push')
        self.assertEqual(found.status, 'warning')
        self.assertEqual(found.failed, ['`Docs build` (failure)', '`X` (unknown)'])

    def test_a_neutral_job_passes(self) -> None:
        found = csr.assess([job('Python 3.11'), job('Docs build', 'NEUTRAL')], 'success', 'push')
        self.assertEqual((found.status, found.failed), ('success', []))

    def test_on_a_push_a_passing_blocking_jobs_annotations_count_for_nothing(self) -> None:
        nodes = [job('Python 3.11', 'SUCCESS', ('WARNING', 'deprecated'))]
        found = csr.assess(nodes, 'success', 'push')
        self.assertEqual((found.status, found.warned, found.dropped), ('success', [], True))
        # Unless the run failed, when they help explain it.
        found = csr.assess(nodes, 'failure', 'push')
        self.assertEqual((found.status, found.warned), ('failure', ['`Python 3.11`: `deprecated`']))

    def test_on_a_push_a_non_blocking_legs_annotations_count(self) -> None:
        """A KTLO leg's steps are forced to succeed, so its warning is all that says one failed: each of a
        ``(KTLO)`` job's, and of any other job's, those a forced step titles so."""
        nodes = [job('Python 3.5 (KTLO)', 'SUCCESS', ('WARNING', 'tests failed')),
                 job('Python 3.6', 'SUCCESS', ('WARNING', 'cache warning'),
                     ('WARNING', 'tests failed on Python 3.6 (KTLO, non-blocking)')),
                 job('Python 3.11', 'SUCCESS', ('WARNING', 'deprecated'))]
        found = csr.assess(nodes, 'success', 'push')
        self.assertEqual((found.status, found.dropped), ('warning', True))
        self.assertEqual(found.warned, ['`Python 3.5 (KTLO)`: `tests failed`',
                                        '`Python 3.6`: `tests failed on Python 3.6 (KTLO, non-blocking)`'])

    def test_a_non_blocking_leg_is_named_by_its_job_or_its_annotation(self) -> None:
        for name, title, expected in (('Python 3.5 (KTLO)', None, True), ('Compat Python 3.7 (KTLO)', '', True),
                                      ('Python 3.5 (KTLO) on macOS', None, False), ('Python 3.5 KTLO', None, False),
                                      ('Python 3.12', 'a (KTLO, non-blocking) b', True),
                                      ('Python 3.12', '(KTLO)', False), ('Python 3.12', '(KTLO,non-blocking)', False)):
            with self.subTest(job=name, title=title):
                self.assertIs(csr.nonblocking(name, {'title': title}), expected)

    def test_on_a_schedule_they_count(self) -> None:
        nodes = [job('Compat Python 3.15', 'SUCCESS', ('WARNING', 'a'), ('NOTICE', 'b'), ('FAILURE', 'c'),
                     ('WARNING', 'a'))]
        found = csr.assess(nodes, 'success', 'scheduled')
        self.assertEqual((found.status, found.warned, found.dropped),
                         ('warning', ['`Compat Python 3.15`: `a`; `c`'], False))

    def test_an_earlier_jobs_annotation_counts_and_is_dropped_too(self) -> None:
        """Each passing job's annotations count or are dropped, not only the last one's."""
        found = csr.assess([job('Compat Python 3.15', 'SUCCESS', ('WARNING', 'a')), job('Compat Python 3.11')],
                           'success', 'scheduled')
        self.assertEqual((found.status, found.warned), ('warning', ['`Compat Python 3.15`: `a`']))
        found = csr.assess([job('Python 3.12', 'SUCCESS', ('WARNING', RETRY)), job('Python 3.11')], 'success',
                           'scheduled')
        self.assertEqual((found.status, found.dropped), ('success', True))

    def test_pips_retries_are_noise(self) -> None:
        nodes = [job('Python 3.12', 'SUCCESS', ('WARNING', RETRY))]
        found = csr.assess(nodes, 'success', 'scheduled')
        self.assertEqual((found.status, found.warned, found.dropped), ('success', [], True))
        self.assertTrue(csr.ignored({'title': '', 'message': RETRY}))
        self.assertFalse(csr.ignored({'title': 'Retrying', 'message': None}))

    def test_an_annotation_with_no_title_is_listed_by_its_message(self) -> None:
        node = job('Python 3.14')
        node['annotations']['nodes'].append({'annotationLevel': 'WARNING', 'title': None, 'message': 'deprecated'})
        found = csr.assess([node], 'success', 'scheduled')
        self.assertEqual((found.status, found.warned), ('warning', ['`Python 3.14`: `deprecated`']))

    def test_at_most_five_notes_a_job(self) -> None:
        nodes = [job('Python 3.13', 'SUCCESS', *(('WARNING', str(index)) for index in range(8)))]
        [line] = csr.assess(nodes, 'success', 'scheduled').warned
        self.assertEqual(line, '`Python 3.13`: `0`; `1`; `2`; `3`; `4`')

    def test_code_is_one_inert_line(self) -> None:
        self.assertEqual(csr.code('a `b`\n  c @someone'), "`a 'b' c @someone`")
        self.assertEqual(csr.code('x' * 300), f'`{"x" * 197}...`')
        # At most 200 characters: 200 stay whole, and 201 are cut.
        self.assertEqual(csr.code('x' * 200), f'`{"x" * 200}`')
        self.assertEqual(csr.code('x' * 201), f'`{"x" * 197}...`')

    def test_a_run_whose_legs_all_skipped_tested_nothing(self) -> None:
        legs = csr.WORKFLOWS['Unit Tests'].legs
        ran = [job('Classify changed files'), job('Project tests'), job('Required checks passed')]
        self.assertFalse(csr.tested(ran + [job('Python 3.11', 'SKIPPED'), job('Coverage', 'SKIPPED')], legs))
        self.assertTrue(csr.tested(ran + [job('Python 3.11'), job('Coverage', 'SKIPPED')], legs))
        self.assertTrue(csr.tested(ran + [job('Coverage', 'FAILURE')], legs))
        self.assertTrue(csr.tested(ran + [job('Python 3.11', 'SKIPPED'), job('Python 3.5 (KTLO)')], legs))
        self.assertTrue(csr.tested(None, legs))

    def test_each_branch_and_mode_has_its_thread(self) -> None:
        self.assertEqual(csr.thread('unit-tests', 'main', 'push'), 'unit-tests: main push runs')
        self.assertEqual(csr.thread('python-compatibility', 'develop', 'scheduled'),
                         'python-compatibility: develop scheduled runs')
        self.assertEqual(csr.thread('unit-tests', 'a b`c', 'push'), 'unit-tests: a-b-c push runs')
        self.assertEqual(csr.thread('unit-tests', '', 'push'), 'unit-tests: unknown push runs')

    def test_the_report(self) -> None:
        found = csr.assess([job('Python 3.11', 'FAILURE')], 'failure', 'push')
        self.assertEqual(csr.render('Unit Tests', 'push', 'failure', SHA, RUN_URL, found, [], False),
                         f'### Unit Tests push run\n\n[Unit Tests run]({RUN_URL}) for `{SHA[:9]}` concluded '
                         '`failure`.\n\n**Did not pass:**\n\n- `Python 3.11` (failure)')
        found = csr.assess([job('Python 3.11', 'FAILURE')], 'success', 'scheduled')
        self.assertIn('**Failed without failing the run:**', csr.render('Unit Tests', 'scheduled', 'success', SHA,
                                                                        RUN_URL, found, [], False))
        found = csr.assess([job('Python 3.11', 'SUCCESS', ('WARNING', 'deprecated'))], 'success', 'scheduled')
        self.assertTrue(csr.render('Unit Tests', 'scheduled', 'success', SHA, RUN_URL, found, [], False).endswith(
            '\n\n**Warned, in jobs that passed:**\n\n- `Python 3.11`: `deprecated`'))
        clean = csr.assess([], 'success', 'scheduled')
        cases = (
            (('not a url', 'not a sha', clean, [], False), 'The Unit Tests run concluded `success`.\n\n'
                                                           'Every job passed, with no warning.'),
            ((RUN_URL, SHA, clean, None, False), "concluded `success`.\n\n"
                                                 "The run's jobs could not be read, so none is named here."),
            ((RUN_URL, SHA, clean, [], True), 'concluded `success`.\n\nOnly the first 100 jobs were read.'),
            ((RUN_URL, SHA, clean._replace(dropped=True), [], False), 'with no warning that counts.'),
        )
        for (url, sha, assessment, nodes, more), tail in cases:
            with self.subTest(tail=tail):
                text = csr.render('Unit Tests', 'scheduled', 'success', sha, url, assessment, nodes, more)
                self.assertTrue(text.startswith('### Unit Tests scheduled run\n\n'), text)
                self.assertTrue(text.endswith(tail), text)


class TestTheSummaries(unittest.TestCase):
    """:func:`fit`, :func:`cut`, and the job summaries :func:`render` ends in."""

    def test_the_room_is_shared_smallest_first(self) -> None:
        big, small = csr.fit([('Big', 'x' * 5000), ('Small', 'short')], 3000, RUN_URL)
        self.assertTrue(small.endswith('\n\nshort\n\n</details>'), small)
        self.assertIn(f'*Trimmed to fit the comment; the whole summary is on [the run]({RUN_URL}).*', big)
        self.assertLessEqual(len(big) + len(small) + 2 * len(csr.JOIN), 3000)
        # The long one gets what the short one leaves.
        self.assertGreater(len(big), 2000)

    def test_a_summary_that_just_fits_is_whole_and_one_over_is_cut(self) -> None:
        opening, closing = '<details><summary><code>Job</code></summary>\n\n', '\n\n</details>'
        room = len(opening) + 3000 + len(closing) + len(csr.JOIN)
        self.assertEqual(csr.fit([('Job', 'x' * 3000)], room, RUN_URL), [opening + 'x' * 3000 + closing])
        [block] = csr.fit([('Job', 'x' * 3000)], room - 1, RUN_URL)
        self.assertLessEqual(len(block) + len(csr.JOIN), room - 1)

    def test_a_share_too_small_for_the_note_leaves_the_block_out(self) -> None:
        self.assertEqual(csr.fit([('Job', 'x' * 500)], 100, RUN_URL), [])

    def test_a_cut_ends_at_a_line_and_closes_its_code_fence(self) -> None:
        text = csr.cut('```\n' + 'line\n' * 100, 60)
        self.assertLessEqual(len(text), 60)
        self.assertEqual(text.count('```'), 2)
        self.assertTrue(text.endswith('line\n```'), text)
        self.assertEqual(csr.cut('short', 60), 'short')
        self.assertEqual(csr.cut('line\nline', 9), 'line\nline')
        # A fence closed before the cut is not closed again, and one closed at the cut stays within the room.
        closed = csr.cut('```\ncode\n```\n' + 'line\n' * 100, 60)
        self.assertEqual(closed.count('```'), 2, closed)
        unbroken = csr.cut('```' + 'x' * 100, 60)
        self.assertEqual((len(unbroken), unbroken.count('```')), (60, 2), unbroken)

    def test_a_cut_ends_at_a_line_only_where_one_is_near(self) -> None:
        # The only line break is far from the room's end, so the cut keeps the text past it.
        self.assertEqual(csr.cut('a\n' + 'x' * 100, 60), 'a\n' + 'x' * 54)
        # Nor where it is exactly half-way.
        self.assertEqual(csr.cut('aaaa\n' + 'b' * 11, 12), 'aaaa\nbbb')

    def test_a_name_is_escaped_and_no_summary_mentions(self) -> None:
        [block] = csr.fit([('<b>Coverage</b>', 'cc @owner')], 1000, 'not a run page')
        self.assertTrue(block.startswith('<details><summary><code>&lt;b&gt;Coverage&lt;/b&gt;</code></summary>'))
        self.assertIn('cc @' + chr(0x2060) + 'owner', block)

    def test_the_report_ends_in_them_in_the_suites_order(self) -> None:
        nodes = [job('Python 3.15'), job('Coverage')]
        found = csr.assess(nodes, 'success', 'push')
        report = csr.render('Unit Tests', 'push', 'success', SHA, RUN_URL, found, nodes, False,
                            [('Coverage', 'total'), ('Python 3.15', 'legs')], '')
        head, _, tail = report.partition('\n\n**Job summaries:**\n\n')
        self.assertEqual(head, csr.render('Unit Tests', 'push', 'success', SHA, RUN_URL, found, nodes, False))
        self.assertLess(tail.index('<code>Python 3.15'), tail.index('<code>Coverage'))
        missing = csr.render('Unit Tests', 'push', 'success', SHA, RUN_URL, found, nodes, False, [], 'HTTP 404')
        self.assertTrue(missing.endswith('\n\nThe job summaries could not be read: `HTTP 404`.'), missing)
        # Jobs that could not be read leave the summaries in the report it can write.
        unread = csr.render('Unit Tests', 'push', 'success', SHA, RUN_URL, csr.assess(None, 'success', 'push'), None,
                            False, [('Coverage', 'total')], '')
        self.assertIn('could not be read, so none is named here.\n\n**Job summaries:**\n\n<details>', unread)

    def test_summaries_that_do_not_fit_are_counted(self) -> None:
        nodes = [job('Coverage')]
        found = csr.assess(nodes, 'success', 'push')
        blocks = [(f'Job {index}', 'x' * 4000) for index in range(400)]
        report = csr.render('Unit Tests', 'push', 'success', SHA, RUN_URL, found, nodes, False, blocks, '')
        self.assertLessEqual(len(report), csr.LIMIT - csr.FOOTER)
        shown = report.count('<details>')
        self.assertTrue(0 < shown < len(blocks), shown)
        self.assertTrue(report.endswith(f'\n\n*{len(blocks) - shown} job summaries did not fit; the run holds them.*'),
                        report[-200:])

    def test_the_limit_is_the_posts(self) -> None:
        spec = importlib.util.spec_from_file_location('discussion_report', ROOT / 'util' / 'discussion_report.py')
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(csr.LIMIT, module.LIMIT)
        # FOOTER holds what the post adds: the provenance line of a run of this repository, and the marker, each
        # naming the longest status.
        env = {'GITHUB_SERVER_URL': 'https://github.com', 'GITHUB_REPOSITORY': REPO,
               'GITHUB_RUN_ID': '9' * 20, 'GITHUB_WORKFLOW': 'CI Reports', 'GITHUB_SHA': '0' * 40}
        status = max(module.STATUSES, key=len)
        self.assertLessEqual(len(module.compose('', module.provenance(env, status), status)), csr.FOOTER)


class TestTheDownload(unittest.TestCase):
    """:func:`download` reads each job's copy to a bound, and nothing a link points at."""

    def download(self, artifacts: dict[str, dict[str, str | bytes]], links: dict[str, str]) -> list[Any]:
        """What :func:`download` reads where gh wrote ``artifacts`` and each of ``links``, to its target."""
        def run(argv: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
            directory = pathlib.Path(argv[argv.index('--dir') + 1])
            for name, files in artifacts.items():
                (directory / name).mkdir()
                for file_name, content in files.items():
                    (directory / name / file_name).write_bytes(
                        content if isinstance(content, bytes) else content.encode('utf-8'))
            for link, target in links.items():
                (directory / link).symlink_to(directory / target)
            return subprocess.CompletedProcess(argv, 0, '', '')
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(csr.subprocess, 'run', run):
            found, why = csr.download(REPO, '99', '1', pathlib.Path(directory))
        self.assertEqual(why, '')
        return found

    def test_a_link_is_read_as_nothing(self) -> None:
        outside = {'job-summary.md': 'not the job\'s', 'job-summary.name': 'Not the job'}
        found = self.download(
            {'outside': outside, 'job-summary-docs-0-1': {}, 'job-summary-lint-0-1': {'job-summary.md': 'lint'}},
            {'job-summary-test-0-1': 'outside', 'job-summary-docs-0-1/job-summary.md': 'outside/job-summary.md',
             'job-summary-lint-0-1/job-summary.name': 'outside/job-summary.name'})
        self.assertEqual(found, [('lint-0', 'lint')])

    def test_a_summary_is_read_to_its_bound_and_a_name_to_its_first_line(self) -> None:
        found = self.download({'job-summary-coverage-0-1': {'job-summary.md': 'x' * (csr.MAX_SUMMARY + 1),
                                                            'job-summary.name': 'Coverage\nnot the name'}}, {})
        self.assertEqual(found, [('Coverage', 'x' * csr.MAX_SUMMARY)])

    def test_a_summary_and_a_name_not_in_utf_8_are_still_read(self) -> None:
        found = self.download({'job-summary-coverage-0-1': {'job-summary.md': b'caf\xe9',
                                                            'job-summary.name': b'Cov\xe9'}}, {})
        self.assertEqual(found, [('Cov' + chr(0xFFFD), 'caf' + chr(0xFFFD))])

    def test_gh_that_cannot_run_is_the_reason(self) -> None:
        with (tempfile.TemporaryDirectory() as directory,
              mock.patch.object(csr.subprocess, 'run', side_effect=OSError('no gh on PATH'))):
            self.assertEqual(csr.download(REPO, '99', '1', pathlib.Path(directory)),
                             ([], 'gh could not run: no gh on PATH'))

    def test_a_failed_download_gives_ghs_last_line_as_the_reason(self) -> None:
        """gh ends a failure with its reason; one that writes nothing is ``gh failed``."""
        for stderr, why in (('downloading job-summary-coverage-0-1\nHTTP 403: Forbidden\n', 'HTTP 403: Forbidden'),
                            ('', 'gh failed')):
            with self.subTest(why=why), tempfile.TemporaryDirectory() as directory, mock.patch.object(
                    csr.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, '', stderr)):
                self.assertEqual(csr.download(REPO, '99', '1', pathlib.Path(directory)), ([], why))


#: The stand-in ``gh``: ``gh api graphql -f query=... -f id=...`` and ``gh run
#: download ID --repo R --pattern P --dir D``, answered from ``$FAKE_GH_STATE``;
#: what it was asked for goes to ``$FAKE_GH_LOG``. A download writes each of the
#: state's ``artifacts`` into a folder of its name, as a pattern's does, and fails
#: as gh does where there is none.
FAKE_GH = textwrap.dedent('''\
    import json, os, pathlib, sys

    argv = sys.argv[1:]
    with open(os.environ['FAKE_GH_STATE'], encoding='utf-8') as file:
        state = json.load(file)
    if argv[:2] == ['run', 'download']:
        given = dict(zip(argv[3::2], argv[4::2]))
        with open(os.environ['FAKE_GH_LOG'], 'a', encoding='utf-8') as file:
            file.write('download %s %s %s\\n' % (argv[2], given['--repo'], given['--pattern']))
        if state.get('download_fail') or not state.get('artifacts'):
            print(state.get('download_fail') or 'no valid artifacts found to download', file=sys.stderr)
            sys.exit(1)
        for name, files in state['artifacts'].items():
            folder = pathlib.Path(given['--dir'], name)
            folder.mkdir(parents=True)
            for file_name, content in files.items():
                (folder / file_name).write_text(content, encoding='utf-8')
        sys.exit(0)
    if argv[:3] != ['api', 'graphql', '-f'] or not argv[3].startswith('query=') or argv[4] != '-f':
        sys.exit('unexpected arguments: %r' % (argv,))
    with open(os.environ['FAKE_GH_LOG'], 'a', encoding='utf-8') as file:
        file.write(argv[5] + '\\n')
    if state.get('fail'):
        print('gh: ' + state['fail'], file=sys.stderr)
        sys.exit(1)
    print(json.dumps({'data': {'node': {'checkRuns': {'pageInfo': {'hasNextPage': state.get('more', False)},
                                                      'nodes': state['nodes']}}}}))
''')


class TestTheScript(unittest.TestCase):
    """``python3 util/check_suite_report.py --report FILE``, as the step runs it."""

    def setUp(self) -> None:
        if os.name == 'nt':  # pragma: no cover
            self.skipTest('the stand-in gh is a POSIX script')
        self.tmp = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(prefix='lorem-137-')))
        bin_dir = self.tmp / 'bin'
        bin_dir.mkdir()
        (bin_dir / 'gh.py').write_text(FAKE_GH, encoding='utf-8')
        launcher = bin_dir / 'gh'
        launcher.write_text(f'#!/bin/sh\nexec \'{sys.executable}\' "$(dirname "$0")/gh.py" "$@"\n', encoding='utf-8')
        launcher.chmod(0o755)
        self.state, self.log = self.tmp / 'state.json', self.tmp / 'gh.log'
        self.output, self.report = self.tmp / 'output', self.tmp / 'report' / 'run-report.md'
        self.base = {key: value for key, value in os.environ.items() if not key.startswith(('GITHUB_', 'GH_'))}
        self.base.update(PATH=f'{bin_dir}{os.pathsep}{self.base.get("PATH", "")}', FAKE_GH_STATE=str(self.state),
                         FAKE_GH_LOG=str(self.log), GITHUB_OUTPUT=str(self.output), GH_TOKEN='token',
                         GITHUB_REPOSITORY=REPO, WORKFLOW='Unit Tests', SUITE='CS_1',
                         RUN_ID='99', RUN_ATTEMPT='2', RUN_URL=RUN_URL, RUN_EVENT='push', RUN_CONCLUSION='success',
                         HEAD_SHA=SHA, HEAD_BRANCH='main', PYTHONIOENCODING='utf-8')

    def run_script(self, nodes: list[dict[str, Any]] | None = None, fail: str = '',
                   artifacts: dict[str, dict[str, str]] | None = None, download_fail: str = '',
                   **env: str) -> tuple[subprocess.CompletedProcess[str], dict[str, str], str | None]:
        """The run, its step outputs, and the report it wrote, if any."""
        self.state.write_text(json.dumps({'nodes': nodes or [], 'fail': fail, 'artifacts': artifacts or {},
                                          'download_fail': download_fail}), encoding='utf-8')
        for path in (self.output, self.report, self.log):
            path.unlink(missing_ok=True)
        result = subprocess.run([sys.executable, '-B', str(SCRIPT), '--report', str(self.report)],  # nosec: B603
                                cwd=self.tmp, env=dict(self.base, **env), capture_output=True, text=True,
                                check=False, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        outputs = dict(line.split('=', 1) for line in self.output.read_text(encoding='utf-8').splitlines())
        self.assertEqual(sorted(outputs), ['mode', 'post', 'status', 'title'])
        report = self.report.read_text(encoding='utf-8') if self.report.exists() else None
        return result, outputs, report

    def test_a_command_line_without_the_report_exits_2(self) -> None:
        """Only a malformed command line exits 2, before anything is read or written."""
        result = subprocess.run([sys.executable, '-B', str(SCRIPT)], cwd=self.tmp, env=self.base,  # nosec: B603
                                capture_output=True, text=True, check=False, timeout=60)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertFalse(self.output.exists())

    def test_a_push_run_names_its_thread_and_status(self) -> None:
        nodes = [job('Python 3.11'), job('Coverage'), job('Docs build', 'FAILURE')]
        result, outputs, report = self.run_script(nodes, RUN_CONCLUSION='failure')
        self.assertEqual(outputs, {'post': 'true', 'title': 'unit-tests: main push runs', 'mode': 'push',
                                   'status': 'failure'})
        self.assertEqual(self.log.read_text(encoding='utf-8'),
                         f'id=CS_1\ndownload 99 {REPO} job-summary-*\n')
        self.assertIn('- `Docs build` (failure)', report)
        self.assertNotIn('::warning', result.stdout)

    def test_a_scheduled_run(self) -> None:
        _, outputs, report = self.run_script([job('Compat Python 3.15', 'SUCCESS', ('WARNING', 'w'))],
                                             WORKFLOW='Python Compatibility', RUN_EVENT='schedule')
        self.assertEqual(outputs, {'post': 'true', 'title': 'python-compatibility: main scheduled runs',
                                   'mode': 'scheduled', 'status': 'warning'})
        self.assertTrue(report.startswith('### Python Compatibility scheduled run\n'), report)
        # A dispatched run posts to the scheduled thread.
        _, outputs, _ = self.run_script([job('Compat Python 3.15')], WORKFLOW='Python Compatibility',
                                        RUN_EVENT='workflow_dispatch')
        self.assertEqual((outputs['post'], outputs['title']), ('true', 'python-compatibility: main scheduled runs'))

    def test_a_run_that_tested_nothing_posts_nothing(self) -> None:
        nodes = [job('Classify changed files'), job('Python 3.11', 'SKIPPED'), job('Coverage', 'SKIPPED')]
        result, outputs, report = self.run_script(nodes)
        self.assertEqual((outputs['post'], report), ('false', None))
        self.assertIn('nothing is posted', result.stdout)
        # Nor does a run every job of which was skipped.
        _, outputs, report = self.run_script([job('Python 3.11', 'SKIPPED')], RUN_CONCLUSION='skipped')
        self.assertEqual((outputs['post'], report), ('false', None))
        # Unless it failed.
        _, outputs, report = self.run_script(nodes + [job('Docs build', 'FAILURE')], RUN_CONCLUSION='failure')
        self.assertEqual(outputs['post'], 'true')
        self.assertIsNotNone(report)

    def test_a_pull_request_or_unknown_workflow_posts_nothing(self) -> None:
        result, outputs, report = self.run_script(RUN_EVENT='pull_request')
        self.assertEqual((outputs['post'], report, self.log.exists()), ('false', None, False))
        self.assertNotIn('::warning', result.stdout)
        result, outputs, report = self.run_script(WORKFLOW='Create Release')
        self.assertEqual((outputs['post'], report), ('false', None))
        self.assertIn(WARNING, result.stdout)

    def test_jobs_it_cannot_read_still_report_the_conclusion(self) -> None:
        result, outputs, report = self.run_script(fail='HTTP 403', RUN_CONCLUSION='failure')
        self.assertEqual((outputs['post'], outputs['status']), ('true', 'failure'))
        self.assertEqual(sum(line.startswith(WARNING) for line in result.stdout.splitlines()), 1)
        self.assertIn('HTTP 403', result.stdout)
        self.assertIn("The run's jobs could not be read", report)

    def test_a_fault_in_the_script_posts_the_conclusion_alone(self) -> None:
        nodes = [{'name': 'Python 3.11', 'conclusion': 'SUCCESS', 'annotations': 'not a connection'}]
        result, outputs, report = self.run_script(nodes)
        self.assertEqual(outputs['post'], 'true')
        self.assertIn(f'{WARNING}AttributeError: ', result.stdout)
        self.assertEqual(report, '### Unit Tests run, which concluded `success`\n')

    def test_each_jobs_summary_is_its_latest_attempts_up_to_the_runs(self) -> None:
        """A re-run's upload lands beside the earlier attempt's; a job the re-run kept keeps its own."""
        artifacts = {
            'job-summary-coverage-0-1': {'job-summary.md': 'first attempt\n', 'job-summary.name': 'Coverage\n'},
            'job-summary-coverage-0-2': {'job-summary.md': 'total @owner\n', 'job-summary.name': 'Coverage\n'},
            'job-summary-coverage-0-3': {'job-summary.md': 'a later attempt\n', 'job-summary.name': 'Coverage\n'},
            'job-summary-coverage-0': {'job-summary.md': 'no attempt\n'},
            'job-summary-kept-0-1': {'job-summary.md': 'kept\n'},
            'job-summary-blank-0-2': {'job-summary.md': ' \n', 'job-summary.name': 'Blank\n'},
        }
        result, outputs, report = self.run_script([job('Python 3.15'), job('Coverage')], artifacts=artifacts)
        self.assertEqual(outputs['post'], 'true')
        self.assertNotIn('::warning', result.stdout)
        _, _, tail = report.partition('\n\n**Job summaries:**\n\n')
        self.assertEqual(tail, '<details><summary><code>Coverage</code></summary>\n\ntotal @' + chr(0x2060)
                         + 'owner\n\n</details>\n\n<details><summary><code>kept-0</code></summary>\n\nkept\n\n'
                         '</details>\n')
        # Attempts compare as numbers, where their names put the tenth before the second.
        artifacts = {f'job-summary-coverage-0-{number}': {'job-summary.md': f'attempt {number}\n'}
                     for number in (2, 10)}
        _, _, report = self.run_script([job('Coverage')], artifacts=artifacts, RUN_ATTEMPT='10')
        self.assertTrue(report.endswith('<code>coverage-0</code></summary>\n\nattempt 10\n\n</details>\n'), report)

    def test_no_summary_is_no_warning_and_one_it_cannot_read_is_one(self) -> None:
        result, _, report = self.run_script([job('Python 3.15')])
        self.assertNotIn('::warning', result.stdout)
        self.assertNotIn('job summaries', report)
        for env, why in (({'download_fail': 'HTTP 404: Not Found'}, 'HTTP 404: Not Found'),
                         ({'RUN_ATTEMPT': ''}, "the run attempt '' is not a number"),
                         ({'RUN_ID': 'x'}, "the run id 'x' is not a number")):
            with self.subTest(why=why):
                result, outputs, report = self.run_script([job('Python 3.15')], **env)
                self.assertEqual(outputs['post'], 'true')
                self.assertEqual([line for line in result.stdout.splitlines() if line.startswith(WARNING)],
                                 [f'{WARNING}The job summaries could not be read: {why}'])
                self.assertTrue(report.endswith(f'\n\nThe job summaries could not be read: `{why}`.\n'), report)


class TestTheRelay(unittest.TestCase):
    """:file:`.github/workflows/ci-reports.yml`."""

    def setUp(self) -> None:
        if not WORKFLOWS.is_dir():
            self.skipTest('.github/ is not shipped in the source distribution')
        self.spec = load(RELAY)
        self.job = self.spec['jobs']['discussion']

    def test_it_relays_each_reported_workflow_by_its_name(self) -> None:
        relayed = self.spec['on']['workflow_run']
        self.assertEqual(relayed['types'], ['completed'])
        self.assertEqual(sorted(relayed['workflows']), sorted(csr.WORKFLOWS))
        for name, workflow in csr.WORKFLOWS.items():
            with self.subTest(workflow=name):
                self.assertEqual(load(f'{workflow.stem}.yml')['name'], name)

    def test_only_push_and_scheduled_runs_post(self) -> None:
        self.assertEqual(self.job['if'], "${{ github.event.workflow_run.event == 'push' || "
                                         "github.event.workflow_run.event == 'schedule' }}")
        self.assertEqual(set(self.spec['on']), {'workflow_run'})

    def test_each_relayed_run_has_its_own_group(self) -> None:
        self.assertEqual(self.spec['concurrency'], {'group': 'ci-reports-${{ github.event.workflow_run.id }}',
                                                    'cancel-in-progress': False})

    def test_it_checks_out_the_default_branchs_scripts_alone(self) -> None:
        uses = [step for step in self.job['steps'] if 'uses' in step]
        # The checkout and its second attempt.
        self.assertEqual(len(uses), 2)
        self.assertEqual((uses[1]['uses'], uses[1]['with']), (uses[0]['uses'], uses[0]['with']))
        self.assertTrue(pinned(uses[0]['uses'], 'actions/checkout'))
        self.assertEqual(uses[0]['with'], {
            'sparse-checkout': 'util/_actions.py\nutil/check_suite_report.py\nutil/discussion_report.py\n',
            'sparse-checkout-cone-mode': False, 'persist-credentials': False})
        self.assertNotIn('head_sha }}', json.dumps(uses))

    def test_it_reads_the_runs_artifacts_and_writes_nothing_else(self) -> None:
        self.assertEqual(self.spec['permissions'], {})
        self.assertEqual(self.job['permissions'], {'actions': 'read', 'checks': 'read', 'contents': 'read',
                                                   'discussions': 'write'})

    def test_the_report_step_hands_the_script_every_field_it_reads(self) -> None:
        [report] = [step for step in self.job['steps'] if step.get('id') == 'report']
        self.assertIs(report['continue-on-error'], True)
        source = SCRIPT.read_text(encoding='utf-8')
        read = set(re.findall(r"env\.get\('([A-Z_]+)'", source)) | {'GH_TOKEN'}
        self.assertEqual(set(report['env']), read)
        for key, field in (('WORKFLOW', 'name'), ('SUITE', 'check_suite_node_id'), ('RUN_ID', 'id'),
                           ('RUN_ATTEMPT', 'run_attempt'), ('RUN_URL', 'html_url'),
                           ('RUN_EVENT', 'event'), ('RUN_CONCLUSION', 'conclusion'), ('HEAD_SHA', 'head_sha'),
                           ('HEAD_BRANCH', 'head_branch')):
            with self.subTest(env=key):
                self.assertEqual(report['env'][key], f'${{{{ github.event.workflow_run.{field} }}}}')

    def test_each_pattern_names_the_legs(self) -> None:
        """Unit Tests' legs are the jobs ``changes``' ``code`` gates, its KTLO tier's among them; Compatibility's
        are its ``Compat`` legs."""
        expected = {'Unit Tests': {'test', 'test-ktlo', 'coverage', 'platforms'},
                    'Python Compatibility': {'compatibility'}}
        for name, workflow in csr.WORKFLOWS.items():
            jobs = load(f'{workflow.stem}.yml')['jobs']
            named = {job_id for job_id, spec in jobs.items()
                     if workflow.legs.match(re.sub(r'\$\{\{[^}]*\}\}', '3.15', str(spec.get('name', job_id))))}
            with self.subTest(workflow=name):
                self.assertEqual(named, expected[name])
        gated = {job_id for job_id, spec in load('unit-tests.yml')['jobs'].items()
                 if 'needs.changes.outputs.code' in str(spec.get('if', ''))}
        self.assertEqual(gated, expected['Unit Tests'])

    def test_the_ktlo_legs_are_named_as_non_blocking(self) -> None:
        """On a push, a leg's warning counts only where :func:`nonblocking` reads its job's name as a KTLO leg's:
        each KTLO leg's, and with ``matrix.ktlo`` unset, the one job running KTLO legs alone."""
        for ktlo, expected in ((True, KTLO_LEGS), (False, {('unit-tests', 'test-ktlo')})):
            found = set()
            for workflow in csr.WORKFLOWS.values():
                for job_id, spec in load(f'{workflow.stem}.yml')['jobs'].items():
                    name = KTLO_SUFFIX.sub(lambda match: match['suffix'] if ktlo else '', str(spec.get('name', job_id)))
                    if csr.nonblocking(re.sub(r'\$\{\{[^}]*\}\}', '3.5', name), {}):
                        found.add((workflow.stem, job_id))
            with self.subTest(ktlo=ktlo):
                self.assertEqual(found, expected)


class TestTheCopies(unittest.TestCase):
    """The relayed workflows copy each summary a script writes, and upload it by attempt."""

    def setUp(self) -> None:
        if not WORKFLOWS.is_dir():
            self.skipTest('.github/ is not shipped in the source distribution')
        self.documents = {workflow.stem: load(f'{workflow.stem}.yml') for workflow in csr.WORKFLOWS.values()}

    def test_each_step_writing_a_summary_copies_it_but_one_running_the_tests(self) -> None:
        self.assertEqual(copy_problems(self.documents), [])
        # The KTLO legs' summaries, from util/leg_summary.py, beside the coverage report, and the floor check's
        # on a supported leg (#225).
        self.assertEqual(copying(self.documents), {('unit-tests', 'coverage'), ('unit-tests', 'test'), *KTLO_LEGS})

    def test_a_missing_or_a_stray_copy_is_caught(self) -> None:
        documents = copy.deepcopy(self.documents)
        [report] = [step for step in documents['unit-tests']['jobs']['coverage']['steps']
                    if step.get('id') == 'report']
        del report['env']['JOB_SUMMARY_COPY']
        [compare] = [step for step in documents['unit-tests']['jobs']['coverage']['steps']
                     if step.get('name') == 'Compare with the base']
        compare['env']['JOB_SUMMARY_COPY'] = '${{ runner.temp }}/job-summary.md'
        [ktlo] = [step for step in documents['python-compatibility']['jobs']['compatibility']['steps']
                  if step.get('name') == 'KTLO summary']
        del ktlo['env']['JOB_SUMMARY_COPY']
        self.assertEqual(copy_problems(documents), [
            'unit-tests coverage: Report coverage writes a summary through coverage_report.py and copies none',
            'unit-tests coverage: Compare with the base runs the tests and copies their summaries',
            'python-compatibility compatibility: KTLO summary writes a summary through leg_summary.py and copies none'])

    def test_a_script_counts_where_python_runs_it_not_where_a_step_names_it(self) -> None:
        """Python Compatibility's ``Compile the util scripts`` names util/leg_summary.py to compile it, and runs
        nothing that writes a summary."""
        named = {(stem, job_id, step.get('name')) for stem, document in self.documents.items()
                 for job_id, spec in document['jobs'].items() for step in spec.get('steps', [])
                 if set(NAMES.findall(str(step.get('run', '')))) & WRITERS
                 and not set(RUNS.findall(str(step.get('run', '')))) & WRITERS}
        self.assertEqual(named, {('python-compatibility', 'compatibility', 'Compile the util scripts')})
        for run, scripts in (('BASE_SHA="$b" python util/cap_file_size.py python util/coverage_report.py --base x',
                              ['cap_file_size', 'coverage_report']),
                             ('python3 -B util/leg_summary.py ktlo', ['leg_summary']),
                             ('GITHUB_WORKFLOW="$W" python3 util/discussion_report.py --category "$C"',
                              ['discussion_report']),
                             ('set -- util/_actions.py util/leg_summary.py', []),
                             ('python -m compileall -q -f util/leg_summary.py', [])):
            with self.subTest(run=run):
                self.assertEqual(RUNS.findall(run), scripts)

    def test_each_copying_job_ends_in_naming_and_uploading_it(self) -> None:
        """Both run whatever failed, and fail no job, which ``required-checks`` may need."""
        for stem, job_id in sorted(copying(self.documents)):
            with self.subTest(workflow=stem, job=job_id):
                spec = self.documents[stem]['jobs'][job_id]
                name, upload = spec['steps'][-2:]
                self.assertEqual((name['name'], name['if'], name['continue-on-error']),
                                 ('Name the job summary', '${{ always() }}', True))
                self.assertEqual(name['env'], {'JOB_NAME': spec['name']})
                self.assertEqual(name['run'], 'if [ -s "$RUNNER_TEMP/job-summary.md" ]; then printf \'%s\\n\' '
                                              '"$JOB_NAME" > "$RUNNER_TEMP/job-summary.name"; fi')
                self.assertEqual((upload['name'], upload['if'], upload['continue-on-error']),
                                 ('Upload the job summary', '${{ always() }}', True))
                self.assertTrue(pinned(upload['uses'], 'actions/upload-artifact'))
                self.assertEqual(upload['with'], {
                    'name': 'job-summary-${{ github.job }}-${{ strategy.job-index }}-${{ github.run_attempt }}',
                    'path': '${{ runner.temp }}/job-summary.md\n${{ runner.temp }}/job-summary.name\n',
                    'if-no-files-found': 'ignore', 'retention-days': 7})
                self.assertTrue(csr.UPLOAD.fullmatch(upload['with']['name'].replace(
                    '${{ github.job }}', job_id).replace('${{ strategy.job-index }}', '0').replace(
                    '${{ github.run_attempt }}', '1')))


#: The :file:`util/` scripts that write a step summary through :file:`util/_actions.py`.
WRITERS = frozenset(path.stem for path in (ROOT / 'util').glob('*.py')
                    if re.search(r'\b_actions\.(?:summary|open_summary)\(', path.read_text(encoding='utf-8')))
#: A :file:`util/` script a ``run:`` names, and one it runs: ``python`` or ``python3``, its flags, then the script.
NAMES = re.compile(r'\butil/(\w+)\.py\b')
RUNS = re.compile(r'\bpython3? (?:-\S+ )*util/(\w+)\.py\b')


def copy_problems(documents: dict[str, Any]) -> list[str]:
    """Each step of ``documents`` that writes a summary through a script and copies none, or runs the tests
    and copies theirs, which a test writing a summary would write into."""
    wrong = []
    for stem, document in documents.items():
        for job_id, spec in document['jobs'].items():
            for step in spec.get('steps', []):
                run, where = str(step.get('run', '')), f"{stem} {job_id}: {step.get('name') or step.get('uses')}"
                copies = 'JOB_SUMMARY_COPY' in (step.get('env') or {})
                if TESTS.search(run):
                    if copies:
                        wrong.append(f'{where} runs the tests and copies their summaries')
                    continue
                for script in sorted(set(RUNS.findall(run)) & WRITERS):
                    if not copies:
                        wrong.append(f'{where} writes a summary through {script}.py and copies none')
    return wrong


def copying(documents: dict[str, Any]) -> set[tuple[str, str]]:
    """Each ``(workflow stem, job)`` of ``documents`` with a step setting ``JOB_SUMMARY_COPY``."""
    return {(stem, job_id) for stem, document in documents.items() for job_id, spec in document['jobs'].items()
            if any('JOB_SUMMARY_COPY' in (step.get('env') or {}) for step in spec.get('steps', []))}


if __name__ == '__main__':
    unittest.main()
