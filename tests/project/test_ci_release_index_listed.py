# -*- coding: utf-8 -*-
""":file:`util/index_listed.py` (#138) fails the ``pypi`` job where the index does not list a file it uploaded.

* :class:`TestTheCheck` runs ``main`` over a stand-in index, its ``fetch`` replaced and its waits skipped: a file
  listed, one listed only after the index's lag, one never listed, an index that cannot be read, a re-run, whose file
  the index holds with other bytes, and an index that stalls past the check's deadline, which a stalled read's thread
  outlives without holding the exit. The deadline holds the waits and two stalled reads. ``ANNOTATION_LEVEL`` sets
  the annotations' level, and any level but ``error`` and ``warning`` stops before a read.
* :class:`TestFetch` reads the page through :mod:`urllib` at its timeout, and a failure, a reply cut short or a
  garbled status line among them.
* :class:`TestTheSteps` holds the ``pypi`` job of :file:`.github/workflows/create-release.yml` to a check of each
  index after the GitHub upload, each capped a minute past the deadline, inside the job's cap, with the TestPyPI
  upload capped too and its check warning. It reads :file:`.github/`, which the source distribution does not ship,
  so it skips there.

"""

#: Test tier (#172): drives util/index_listed.py, which runs on one interpreter.
__tier__ = 'LATEST'

import contextlib
import hashlib
import http.client
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from tests.project import test_ci_release as workflows
from tests.project.test_ci_release_scripts import UTIL, script

URL = 'https://pypi.org/simple/python-lorem/'
WHEEL = 'python_lorem-1.4.0-py3-none-any.whl'
SDIST = 'python_lorem-1.4.0.tar.gz'
CHECKS = ('Check PyPI lists the files', 'Check TestPyPI lists the files')
#: The last step, handing the wheel to the KTLO legs (#225), capped as the TestPyPI upload is.
KTLO_WHEEL = 'Upload the wheel for the KTLO legs'
#: Each check's annotation level: the TestPyPI one is non-blocking, so it warns.
LEVELS = {CHECKS[0]: 'error', CHECKS[1]: 'warning'}
#: The fewest minutes the ``pypi`` job may keep beside the capped steps', for the other steps, which take under one.
REST = 5
#: Seconds a TestPyPI upload of a few hundred kilobytes takes at the slowest, whose cap is near 10 times it.
SLOWEST_UPLOAD = 6
#: Seconds ``fetch`` gives a read, which the deadline makes room for twice.
TIMEOUT = 60
#: ``main`` of the :file:`util/index_listed.py` under ``argv[1]``, its ``DEADLINE`` one second.
CHILD = ('import importlib.util, sys; sys.path.insert(0, sys.argv[1]); '
         "spec = importlib.util.spec_from_file_location('index_listed', sys.argv[1] + '/index_listed.py'); "
         'module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module); '
         'module.DEADLINE = 1; sys.exit(module.main([]))')
#: The environment a check reads besides its index and its files, as the PyPI check's step sets it.
LEVEL = {'ANNOTATION_LEVEL': 'error'}


def page(*names):
    """The project's page as the simple API's JSON form gives it, listing ``names``."""
    return {'meta': {'api-version': '1.4'}, 'name': 'python-lorem',
            'files': [{'filename': name, 'hashes': {'sha256': '0f3a3b4cb34e034e'}} for name in names]}


class Patched(unittest.TestCase):

    def setUp(self):
        self.index_listed = script('index_listed')

    def patched(self, *patches):
        """Each of ``patches`` entered, and left at the test's end."""
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        return [stack.enter_context(patch) for patch in patches]


class TestTheCheck(Patched):
    """``main`` as the step runs it, over the replies ``fetch`` is given."""

    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory(prefix='lorem-138-')
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        os.mkdir(os.path.join(self.root, 'dist'))
        for name in (WHEEL, SDIST):
            with open(os.path.join(self.root, 'dist', name), 'wb') as file:
                file.write(name.encode())
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)

    def check(self, *replies, files='dist/*', level='error', index='https://pypi.org/simple/'):
        """The exit status, the output, the URLs read and the waits, with ``fetch`` answering ``replies``."""
        printed = io.StringIO()
        env = {'LOREM_INDEX_URL': index, 'LOREM_FILES': files, 'ANNOTATION_LEVEL': level}
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.dict(os.environ, env))
            stack.enter_context(contextlib.redirect_stdout(printed))
            fetch = stack.enter_context(mock.patch.object(self.index_listed, 'fetch', side_effect=replies))
            sleep = stack.enter_context(mock.patch.object(self.index_listed.time, 'sleep'))
            status = self.index_listed.main([])
        for call in sleep.call_args_list:
            self.assertEqual(call, mock.call(self.index_listed.DELAY))
        return status, printed.getvalue(), [call[0][0] for call in fetch.call_args_list], sleep.call_count

    def test_the_project_is_the_one_pypi_publishes(self):
        self.assertEqual(self.index_listed.PROJECT, 'python-lorem')

    def test_files_listed_pass_at_the_first_read(self):
        status, printed, urls, waits = self.check((200, page(SDIST, WHEEL)))
        self.assertEqual((status, urls, waits), (0, [URL], 0))
        self.assertEqual(printed.splitlines(), [WHEEL + ' is on pypi.org', SDIST + ' is on pypi.org'])

    def test_a_file_never_listed_fails_after_every_read(self):
        # PyPI holds another wheel's bytes, so it never lists this one.
        attempts = self.index_listed.ATTEMPTS
        listing = (200, page('python_lorem-1.4.0-py2.py3-none-any.whl', SDIST))
        status, printed, urls, waits = self.check(*[listing] * attempts)
        self.assertEqual((status, urls, waits), (1, [URL] * attempts, attempts - 1))
        self.assertIn('::error title={} is not on pypi.org::{} does not list it after {} reads'.format(
            WHEEL, URL, attempts), printed)
        self.assertIn(SDIST + ' is on pypi.org', printed)
        self.assertEqual(printed.count('::error'), 1)

    def test_the_testpypi_check_warns_instead(self):
        # The TestPyPI check is non-blocking, so its annotations must not show red on a green run.
        listing = (200, page(SDIST))
        status, printed, _, _ = self.check(*[listing] * self.index_listed.ATTEMPTS, level='warning',
                                           index='https://test.pypi.org/simple/')
        self.assertEqual(status, 1)
        self.assertIn('::warning title={} is not on test.pypi.org::'.format(WHEEL), printed)
        self.assertNotIn('::error', printed)
        for files, message in (('nowhere/*', "'nowhere/*' matches no file"), ('', 'LOREM_FILES names no file')):
            with self.subTest(files=files):
                status, printed, _, _ = self.check(files=files, level='warning')
                self.assertEqual(status, 1)
                self.assertIn('::warning title=Nothing to check::' + message, printed)
                self.assertNotIn('::error', printed)

    def test_an_unknown_level_stops_before_any_read(self):
        for level in ('notice', 'Error', ''):
            with self.subTest(level=level):
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr):
                    status, printed, urls, _ = self.check(level=level)
                self.assertEqual((status, printed, urls), (2, '', []))
                self.assertEqual(stderr.getvalue(), 'ANNOTATION_LEVEL is {!r}, not one of error, warning.\n'.format(
                    level))

    def test_a_lagging_index_passes_once_it_lists_the_files(self):
        # A reply other than a 200 lists nothing, though its page parses.
        attempts = self.index_listed.ATTEMPTS
        replies = ((200, page()), (503, None), (203, page(WHEEL, SDIST)), (200, page(WHEEL)), (200, page(WHEEL, SDIST)))
        status, printed, urls, waits = self.check(*replies)
        self.assertEqual((status, urls, waits), (0, [URL] * 5, 4))
        for read, status, missing in ((2, 503, 2), (3, 203, 2), (4, 200, 1)):
            with self.subTest(read=read):
                self.assertIn('{}: HTTP {}, {} of 2 files not listed (read {} of {})'.format(
                    URL, status, missing, read, attempts), printed)
        self.assertNotIn('::error', printed)

    def test_an_unreadable_index_leaves_the_files_unchecked(self):
        attempts = self.index_listed.ATTEMPTS
        testpypi = 'https://test.pypi.org/simple/python-lorem/'
        status, printed, urls, _ = self.check(*[(0, None)] * attempts, files='dist/*.whl',
                                              index='https://test.pypi.org/simple')
        self.assertEqual((status, urls), (1, [testpypi] * attempts))
        self.assertIn('::error title={} unchecked on test.pypi.org::{} answered HTTP nothing to the last of {} '
                      'reads'.format(WHEEL, testpypi, attempts), printed)
        self.assertIn('{}: HTTP unread, 1 of 1 files not listed (read 1 of {})'.format(testpypi, attempts), printed)
        # A status read, if not a 200, is the one named.
        status, printed, _, _ = self.check(*[(503, None)] * attempts, files='dist/*.whl')
        self.assertEqual(status, 1)
        self.assertIn('::error title={} unchecked on pypi.org::{} answered HTTP 503 to the last of {} reads'.format(
            WHEEL, URL, attempts), printed)

    def test_a_re_run_passes_on_the_files_already_there(self):
        # The rebuild's bytes are not the earlier upload's, which skip-existing kept.
        listing = page(WHEEL, SDIST)
        with open(os.path.join(self.root, 'dist', WHEEL), 'rb') as file:
            rebuilt = hashlib.sha256(file.read()).hexdigest()
        self.assertNotEqual(rebuilt, listing['files'][0]['hashes']['sha256'])
        self.assertEqual(self.check((200, listing))[0], 0)

    def test_a_read_past_the_deadline_ends_the_check(self):
        # A read's timeout holds per address, so a stalled index holds each of the reads that long.
        clock = [0.0]

        def stalled(url):  # pylint: disable=unused-argument
            clock[0] += 3600
            return 0, None

        def wait(seconds):
            clock[0] += seconds

        printed = io.StringIO()
        env = dict(LEVEL, LOREM_INDEX_URL='https://pypi.org/simple/', LOREM_FILES='dist/*.whl')
        fetch, sleep = self.patched(mock.patch.object(self.index_listed, 'fetch', side_effect=stalled),
                                    mock.patch.object(self.index_listed.time, 'sleep', side_effect=wait))
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(printed), \
                mock.patch.object(self.index_listed.time, 'monotonic', side_effect=lambda: clock[0]):
            status = self.index_listed.main([])
        self.assertEqual((status, [call[0][0] for call in fetch.call_args_list], sleep.call_count), (1, [URL], 0))
        self.assertIn("::error title={} unchecked on pypi.org::{}: the check's {} s ran out after 1 of {} reads, so "
                      'whether the index will list the file is unknown.'.format(
                          WHEEL, URL, self.index_listed.DEADLINE, self.index_listed.ATTEMPTS), printed.getvalue())

    def test_the_reads_and_the_waits_stop_at_the_deadline(self):
        # Each read takes the index's lag; the deadline falls inside the second wait, which is cut short.
        deadline, delay = self.index_listed.DEADLINE, self.index_listed.DELAY
        cost = (deadline - 1.5 * delay) / 2
        clock = [0.0]

        def lagging(url):  # pylint: disable=unused-argument
            clock[0] += cost
            return 200, page()

        def wait(seconds):
            clock[0] += seconds

        printed = io.StringIO()
        env = dict(LEVEL, LOREM_INDEX_URL='https://pypi.org/simple/', LOREM_FILES='dist/*.whl')
        read, sleep = self.patched(mock.patch.object(self.index_listed, 'fetch', side_effect=lagging),
                                   mock.patch.object(self.index_listed, 'read', wraps=self.index_listed.read),
                                   mock.patch.object(self.index_listed.time, 'sleep', side_effect=wait))[1:]
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(printed), \
                mock.patch.object(self.index_listed.time, 'monotonic', side_effect=lambda: clock[0]):
            status = self.index_listed.main([])
        self.assertEqual([call[0][1] for call in read.call_args_list], [deadline, deadline - cost - delay])
        self.assertEqual([call[0][0] for call in sleep.call_args_list], [delay, deadline - 2 * cost - delay])
        self.assertEqual((status, clock[0]), (1, deadline))
        self.assertIn("::error title={} unchecked on pypi.org::{}: the check's {} s ran out after 2 of {} reads, so "
                      'whether the index will list the file is unknown.'.format(
                          WHEEL, URL, deadline, self.index_listed.ATTEMPTS), printed.getvalue())

    def test_the_deadline_holds_the_waits_and_two_stalled_reads(self):
        # The waits, and two reads that each lose their timeout to an address that drops packets.
        self.assertGreaterEqual(self.index_listed.DEADLINE,
                                (self.index_listed.ATTEMPTS - 1) * self.index_listed.DELAY + 2 * TIMEOUT)

    def test_a_stalled_read_does_not_hold_the_exit(self):
        # The read's thread is a daemon: any other would keep the script alive for the read's 60 s timeout.
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(server.close)
        server.bind(('127.0.0.1', 0))
        server.listen(1)  # listens, and never answers
        root = 'http://127.0.0.1:{}/simple/'.format(server.getsockname()[1])
        env = dict(os.environ, LOREM_INDEX_URL=root, LOREM_FILES='dist/*.whl', **LEVEL)
        start = time.monotonic()
        result = subprocess.run([sys.executable, '-B', '-c', CHILD, UTIL], cwd=self.root, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=20)
        elapsed = time.monotonic() - start
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertLess(elapsed, 10)
        self.assertIn("::{}python-lorem/: the check's 1 s ran out after 1 of {} reads".format(
            root, self.index_listed.ATTEMPTS), result.stdout)

    def test_a_read_waits_for_its_answer_and_gives_none_past_its_seconds(self):
        """``read`` waits up to its seconds for ``fetch``'s answer, and gives ``(0, None)`` past them."""
        release = threading.Event()
        self.addCleanup(release.set)

        def slow(url):  # pylint: disable=unused-argument
            time.sleep(0.2)
            return 200, page(WHEEL)

        def stalled(url):  # pylint: disable=unused-argument
            release.wait(60)
            return 200, page(WHEEL)

        with mock.patch.object(self.index_listed, 'fetch', side_effect=slow):
            self.assertEqual(self.index_listed.read(URL, 10), (200, page(WHEEL)))
        with mock.patch.object(self.index_listed, 'fetch', side_effect=stalled):
            self.assertEqual(self.index_listed.read(URL, 0.05), (0, None))

    def test_a_stalled_read_is_given_up_at_the_deadline(self):
        # The read would list both files, had the check waited for it.
        release = threading.Event()
        self.addCleanup(release.set)

        def stalled(url):  # pylint: disable=unused-argument
            release.wait(60)
            return 200, page(WHEEL, SDIST)

        printed = io.StringIO()
        env = dict(LEVEL, LOREM_INDEX_URL='https://pypi.org/simple/', LOREM_FILES='dist/*')
        fetch, _ = self.patched(mock.patch.object(self.index_listed, 'fetch', side_effect=stalled),
                                mock.patch.object(self.index_listed, 'DEADLINE', 0.5))
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(printed):
            start = time.monotonic()
            status = self.index_listed.main([])
            elapsed = time.monotonic() - start
        self.assertEqual((status, fetch.call_count), (1, 1))
        self.assertLess(elapsed, 10)
        self.assertEqual(printed.getvalue().count("::{}: the check's 0.5 s ran out after 1 of {} reads".format(
            URL, self.index_listed.ATTEMPTS)), 2)

    def test_nothing_to_check_fails_before_any_read(self):
        for files, message in (('nowhere/*', "'nowhere/*' matches no file"), ('', 'LOREM_FILES names no file')):
            with self.subTest(files=files):
                status, printed, urls, _ = self.check(files=files)
                self.assertEqual((status, urls), (1, []))
                self.assertIn('::error title=Nothing to check::' + message, printed)

    def test_only_file_names_are_read_from_the_page(self):
        for reply in (None, [], {'files': None}, {'files': [None, {}, {'filename': 3}]}):
            with self.subTest(reply=reply):
                self.assertEqual(self.index_listed.listed(reply), set())
        self.assertEqual(self.index_listed.listed(page(WHEEL)), {WHEEL})

    def test_the_script_runs_as_the_step_runs_it(self):
        result = subprocess.run([sys.executable, '-B', os.path.join(UTIL, 'index_listed.py'), '--help'],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('usage: index_listed.py', result.stdout)


class TestFetch(Patched):
    """``fetch`` through :mod:`urllib`."""

    def test_it_asks_for_the_json_form_afresh(self):
        reply = mock.MagicMock(status=200)
        reply.__enter__.return_value = reply
        reply.read.return_value = json.dumps(page(WHEEL)).encode()
        with mock.patch.object(self.index_listed.urllib.request, 'urlopen', return_value=reply) as urlopen:
            self.assertEqual(self.index_listed.fetch(URL), (200, page(WHEEL)))
        request = urlopen.call_args[0][0]
        self.assertEqual(request.full_url, URL)
        self.assertEqual(request.get_header('Accept'), 'application/vnd.pypi.simple.v1+json')
        self.assertEqual(request.get_header('Cache-control'), 'max-age=0')
        self.assertEqual(urlopen.call_args[1], {'timeout': TIMEOUT})

    def test_a_failure_reads_as_its_status_or_nothing(self):
        error = self.index_listed.urllib.error
        # With a body, as urlopen raises it, so it closes on every Python: an unclosed one warns when collected.
        refused = error.HTTPError(URL, 404, 'Not Found', {}, io.BytesIO())
        self.addCleanup(refused.close)
        for failure, expected in ((refused, (404, None)), (error.URLError('down'), (0, None)),
                                  (TimeoutError(), (0, None)), (http.client.BadStatusLine('garbage'), (0, None))):
            with self.subTest(error=type(failure).__name__):
                with mock.patch.object(self.index_listed.urllib.request, 'urlopen', side_effect=failure):
                    self.assertEqual(self.index_listed.fetch(URL), expected)
        # A reply cut short fails as its body is read, with an HTTPException, which is no OSError.
        cut = mock.MagicMock(status=200)
        cut.__enter__.return_value = cut
        cut.read.side_effect = http.client.IncompleteRead(b'{"files": [', 89)
        with self.subTest(error='IncompleteRead'), \
                mock.patch.object(self.index_listed.urllib.request, 'urlopen', return_value=cut):
            self.assertEqual(self.index_listed.fetch(URL), (0, None))
        garbled = mock.MagicMock(status=200)
        garbled.__enter__.return_value = garbled
        garbled.read.return_value = b'<html>'
        with self.subTest(error='JSONDecodeError'), \
                mock.patch.object(self.index_listed.urllib.request, 'urlopen', return_value=garbled):
            self.assertEqual(self.index_listed.fetch(URL), (0, None))
        with tempfile.TemporaryDirectory(prefix='lorem-138-') as tmp:
            page_path = os.path.join(tmp, 'page')
            with open(page_path, 'w', encoding='utf-8') as file:
                file.write('<html>')
            self.assertEqual(self.index_listed.fetch('file://' + page_path)[1], None)

    def test_a_refused_read_closes_its_reply(self):
        """An HTTPError carries the refused reply, which ``fetch`` closes once it has the status."""
        body = io.BytesIO(b'{"message": "Not Found"}')
        refused = self.index_listed.urllib.error.HTTPError(URL, 404, 'Not Found', {}, body)
        self.addCleanup(refused.close)
        with mock.patch.object(self.index_listed.urllib.request, 'urlopen', side_effect=refused):
            self.assertEqual(self.index_listed.fetch(URL), (404, None))
        self.assertTrue(body.closed)


class TestTheSteps(Patched):
    """The checks in the ``pypi`` job: after the GitHub upload, the TestPyPI one non-blocking as its upload is."""

    def setUp(self):
        super().setUp()
        self.job = workflows.load(workflows.NAME)['jobs']['pypi']
        self.steps = self.job['steps']
        self.names = [step.get('name') for step in self.steps]

    def step(self, name):
        return self.steps[self.names.index(name)]

    def test_each_check_follows_the_github_upload(self):
        # An index the job cannot read must not hold back the GitHub upload.
        upload = self.step('Upload package to GitHub Release')
        for publish, check, index in (('Publish to PyPI', CHECKS[0], 'https://pypi.org/simple/'),
                                      ('Publish package to TestPyPI', CHECKS[1], 'https://test.pypi.org/simple/')):
            with self.subTest(index=index):
                self.assertLess(self.names.index(publish), self.names.index(upload['name']))
                self.assertGreater(self.names.index(check), self.names.index(upload['name']))
                self.assertIs(self.step(publish)['with']['skip-existing'], True)
                step = self.step(check)
                self.assertEqual(step['run'], 'python3 util/index_listed.py')
                self.assertEqual(step['env'], {'LOREM_INDEX_URL': index, 'LOREM_FILES': upload['env']['LOREM_ASSETS'],
                                               'ANNOTATION_LEVEL': LEVELS[check]})

    def test_each_check_ends_inside_its_cap_and_the_jobs(self):
        # The script's deadline a minute inside each check's cap, which fails the step and not the job.
        caps = [self.step(name)['timeout-minutes'] for name in CHECKS]
        for name, cap in zip(CHECKS, caps):
            with self.subTest(step=name):
                self.assertEqual(cap * 60 - self.index_listed.DEADLINE, 60)
        upload = self.step('Publish package to TestPyPI')['timeout-minutes']
        ktlo = self.step(KTLO_WHEEL)['timeout-minutes']
        self.assertGreaterEqual(self.job['timeout-minutes'] - sum(caps) - upload - ktlo, REST)

    def test_a_stalled_testpypi_upload_fails_before_the_github_upload(self):
        # A job past its cap is cancelled, which continue-on-error does not contain; a step past its own fails.
        step = self.step('Publish package to TestPyPI')
        cap = step['timeout-minutes']
        self.assertIsInstance(cap, int)
        self.assertGreaterEqual(cap * 60, 10 * SLOWEST_UPLOAD)
        self.assertIs(step['continue-on-error'], True)
        self.assertLess(self.names.index(step['name']), self.names.index('Upload package to GitHub Release'))
        others = [entry for entry in self.steps if entry is not step and entry.get('name') not in CHECKS]
        self.assertEqual([entry.get('name') for entry in others if 'timeout-minutes' in entry], [KTLO_WHEEL])
        # The KTLO legs' wheel (#225), last and non-blocking, fails its step past its cap too.
        wheel = self.step(KTLO_WHEEL)
        self.assertEqual((self.names.index(KTLO_WHEEL), wheel['continue-on-error']), (len(self.steps) - 1, True))

    def test_only_the_pypi_check_fails_the_job(self):
        self.assertEqual(set(self.step(CHECKS[0])) - {'name', 'env', 'run', 'timeout-minutes'}, set())
        for name, level in LEVELS.items():
            with self.subTest(step=name):
                self.assertEqual(self.step(name)['env']['ANNOTATION_LEVEL'], level)
        testpypi = self.step('Publish package to TestPyPI')
        check = self.step(CHECKS[1])
        self.assertIs(testpypi['continue-on-error'], True)
        self.assertIs(check['continue-on-error'], True)
        self.assertEqual(check['if'], "${{ steps.%s.outcome == 'success' }}" % testpypi['id'])


if __name__ == '__main__':
    unittest.main()
