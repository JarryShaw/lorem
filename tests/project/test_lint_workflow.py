# -*- coding: utf-8 -*-
"""#165: Lint runs the linters through the Makefile, and actionlint, which blocks.

* :class:`TestTheWorkflow` -- Lint runs on pull requests, weekly and on dispatch, in one job named ``Lint``, the
  context both rulesets require, on ``latest``.
* :class:`TestTheLinters` -- bandit, mypy, vermin and pylint are advisory, and pycodestyle blocks below them. Each
  runs its Makefile target with ``RUN=`` and exits with its status, run with a stand-in ``make``. pylint, mypy and
  vermin lint for the ``requires-python`` floor, mypy for the oldest it accepts if newer, pycodestyle and pylint read
  one line length, and Unit Tests runs no linter.
* :class:`TestActionlint` -- one release, pinned by version and checksum, verified before it runs: run with a
  stand-in ``curl`` and ``tar``, a download failing the checksum fails the step before it unpacks. It blocks, lints
  every workflow, and no finding skips a step after it. Each ``-ignore`` hides one false positive, and only while a
  workflow triggers it.
* :class:`TestTheFindings` -- what Lint found on the tree stays fixed: every setup-python is one pinned release, and
  each ``# nosec`` in ``lorem/`` names its bandit tests and a reason.

The workflow tests read it with PyYAML and skip without it, and the steps run under ``bash``. The source
distribution ships no ``.github/`` and no Makefile, so those tests skip there.

"""

import configparser
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from tests._bash import bash_argv
from tests.project.test_ci_workflows import (BASH, ROOT, WORKFLOWS, names, steps, text, workflow,
                                             yaml)
from tests.project.test_isort_clean import recipe

WORKFLOW = 'lint.yml'
JOB = 'lint'
#: The linter steps, in order, each with the Makefile target it runs.
ADVISORY = (('bandit', 'bandit'), ('mypy', 'mypy'), ('vermin', 'vermin-ci'), ('pylint', 'pylint'))
BLOCKING = (('pycodestyle', 'pycodestyle'),)
#: The step that lints the workflows, which runs no Makefile target.
ACTIONLINT = 'actionlint'
#: What each linter step's stand-in ``make`` prints, and what its summary block must then show.
OUTPUTS = {
    'bandit': ('Run metrics:\n\tTotal issues (by severity):\n\t\tLow: 1', 'Low: 1'),
    'mypy': ('lorem/__init__.py:1:1: error: Bad  [misc]\nFound 1 error in 1 file (checked 1 source file)',
             'Found 1 error in 1 file'),
    'vermin': ('Minimum required versions: 3.6\nIncompatible versions:     2.x', 'Minimum required versions: 3.6'),
    'pylint': ('lorem/__init__.py:1:0: W0102: Dangerous default value {} as argument (dangerous-default-value)',
               '      1 W'),
    'pycodestyle': ('lorem/__init__.py:1:1: E501 line too long (121 > 120 characters)', '      1 E501'),
}
#: A stand-in ``make``: it logs its arguments as a line of ``$CALLS``, prints ``$OUTPUT``, and fails as make
#: fails a recipe, with its own error line last and status 2, where ``$FAIL`` is set.
MAKE = '''#!/bin/sh
printf 'make %s\\n' "$*" >> "$CALLS"
printf '%s\\n' "$OUTPUT"
[ -z "$FAIL" ] || { echo "make: *** [Makefile:1: $1] Error 1" >&2; exit 2; }
'''
#: Each ``-ignore`` pattern actionlint may pass, with a message it must hide and messages it must not. A pattern is
#: matched against the message alone.
IGNORES = {
    # rhysd/actionlint#657: GitHub documents ``concurrency.queue``, which milestone.yml and project-status.yml
    # set; the pinned actionlint does not know the key.
    r'^unexpected key "queue" for "concurrency" section\.': (
        'unexpected key "queue" for "concurrency" section. expected one of "cancel-in-progress", "group"',
        (
            'unexpected key "queues" for "concurrency" section. expected one of "cancel-in-progress", "group"',
            'unexpected key "queue" for "job" section. expected one of "runs-on"',
            'unexpected key "group" for "concurrency" section',
        ),
    ),
    # GitHub documents ``status_changed`` for ``issues``, which project-status.yml listens for (#137); the pinned
    # actionlint does not know the type.
    r'^invalid activity type "status_changed" for "issues" Webhook event\.': (
        'invalid activity type "status_changed" for "issues" Webhook event. available types are "assigned", "closed"',
        (
            'invalid activity type "status_changed" for "pull_request" Webhook event. available types are '
            '"assigned"',
            'invalid activity type "status_change" for "issues" Webhook event. available types are "assigned"',
            'invalid activity type "opend" for "issues" Webhook event. available types are "assigned"',
        ),
    ),
}
#: The ``if:`` values under which a step still runs after an earlier step failed.
RUNS_AFTER_A_FAILURE = frozenset({'${{ !cancelled() }}', '${{ always() }}'})
#: The guard on the run report's steps, after actionlint: they skip a pull request alone.
REPORTS = "${{ !cancelled() && github.event_name != 'pull_request' }}"
#: An ``-ignore`` argument in the actionlint step's script, quoted either way.
IGNORE = re.compile(r'''-ignore\s+(?P<quote>['"])(?P<pattern>.*?)(?P=quote)''')
#: Stand-ins for what the actionlint step runs, each logging its name and arguments as a line of ``$CALLS``:
#: ``curl`` writes :data:`DOWNLOAD` to its ``-o``, ``tar`` puts the ``actionlint`` beside it into its ``-C``
#: directory, and that one finds nothing.
STAND_INS = {
    'curl': 'while [ $# -gt 1 ]; do [ "$1" != -o ] || out=$2; shift; done\nprintf %s "$DOWNLOAD" > "$out"\n',
    'tar': 'while [ $# -gt 1 ]; do [ "$1" != -C ] || dir=$2; shift; done\ncp "${0%/*}/actionlint" "$dir/actionlint"\n',
    'actionlint': '',
}
#: What the stand-in ``curl`` downloads.
DOWNLOAD = 'a stand-in for the actionlint release archive\n'
#: A ``NAME = value`` variable line of the Makefile.
VARIABLE = re.compile(r'(?m)^(?P<name>[A-Z_]+) = (?P<value>.*)$')
#: The oldest ``python_version`` mypy accepts, which :file:`mypy.ini` targets while the floor is older (#226).
MYPY_OLDEST = (3, 10)
#: A ``# nosec`` naming its bandit tests, then the reason they do not apply in a comment of its own: bandit reads
#: every word up to the next ``#`` as a test.
NOSEC = re.compile(r'#\s*nosec: B\d{3}(?:, B\d{3})* # \S')
#: A ``uses:`` of setup-python, pinned to a commit with its release beside it.
SETUP_PYTHON = re.compile(r'(?m)^\s*(?:-\s+)?uses:\s*actions/setup-python@(?P<sha>[0-9a-f]{40}) # (?P<version>v\S+)$')

needs_tree = unittest.skipUnless(os.path.isdir(WORKFLOWS), 'the sdist ships no .github/')
needs_yaml = unittest.skipUnless(yaml is not None, 'reading the workflows needs PyYAML')
needs_bash = unittest.skipIf(BASH is None or os.name == 'nt', 'the steps run under bash')


def lint():
    return workflow(WORKFLOW)


def named(name):
    """The step ``name`` of Lint's ``lint`` job, which must be the only one so named."""
    found = [entry for entry in steps(lint()['jobs'][JOB]) if entry.get('name') == name]
    if len(found) != 1:
        raise AssertionError('expected one {!r} step in {}:{}, found {}'.format(name, WORKFLOW, JOB, len(found)))
    return found[0]


def read(name):
    """The file ``name`` under :data:`ROOT`, or skip the test where it is not shipped."""
    path = os.path.join(ROOT, name)
    if not os.path.isfile(path):
        raise unittest.SkipTest('{} is not shipped in the source distribution'.format(name))
    with open(path, encoding='utf-8') as file:
        return file.read()


def variables():
    """The Makefile's ``NAME = value`` variables."""
    return {match.group('name'): match.group('value') for match in VARIABLE.finditer(read('Makefile'))}


def flag(flags, name):
    """The value of ``--name=value`` in ``flags``, which must hold it once."""
    found = re.findall(r'(?:^|\s){}=(\S+)'.format(re.escape(name)), flags)
    if len(found) != 1:
        raise AssertionError('expected one {}= in {!r}, found {}'.format(name, flags, found))
    return found[0]


def floor():
    """``requires-python``'s floor, from :file:`pyproject.toml`'s ``>=X.Y``."""
    found = re.search(r'(?m)^requires-python = ">=(\d+\.\d+)"$', read('pyproject.toml'))
    if found is None:
        raise AssertionError('pyproject.toml has no requires-python = ">=X.Y"')
    return found.group(1)


def package_lines():
    """Each line of every module in ``lorem/``, as ``(path, number, line)``."""
    for directory, _, files in os.walk(os.path.join(ROOT, 'lorem')):
        for name in sorted(files):
            if name.endswith('.py'):
                path = os.path.join(directory, name)
                with open(path, encoding='utf-8') as file:
                    for number, line in enumerate(file.read().splitlines(), 1):
                        yield os.path.relpath(path, ROOT), number, line


class StepTest(unittest.TestCase):
    """Runs a step's script as a ``run:`` step with no ``shell:`` runs it, in a fresh directory."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='lorem-165-')
        self.addCleanup(shutil.rmtree, self.tmp)
        for name in ('bin', 'runner'):
            os.mkdir(os.path.join(self.tmp, name))

    def stand_in(self, name, body):
        """Write ``bin/<name>``, a script running ``body``."""
        path = os.path.join(self.tmp, 'bin', name)
        with open(path, 'w', encoding='utf-8') as file:
            file.write(body)
        os.chmod(path, 0o755)

    def run_step(self, script, **env):
        """``script``'s exit status and output, under ``bash -e`` without startup files, ``bin/`` first on ``PATH``."""
        env = dict({'PATH': '{}:/usr/bin:/bin'.format(os.path.join(self.tmp, 'bin')), 'LC_ALL': 'C',
                    'RUNNER_TEMP': os.path.join(self.tmp, 'runner'),
                    'GITHUB_STEP_SUMMARY': os.path.join(self.tmp, 'summary.md'),
                    'CALLS': os.path.join(self.tmp, 'calls')}, **env)
        for name in ('calls', 'summary.md', os.path.join('runner', 'lint-summary.md')):
            with open(os.path.join(self.tmp, name), 'w', encoding='utf-8'):
                pass
        result = subprocess.run(bash_argv('-e', '-c', script, executable=BASH), cwd=self.tmp, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True,
                                timeout=60, check=False)
        return result.returncode, result.stdout

    def written(self, name):
        with open(os.path.join(self.tmp, name), encoding='utf-8') as file:
            return file.read()


@needs_tree
@needs_yaml
class TestTheWorkflow(unittest.TestCase):
    """When Lint runs, and on what."""

    def test_it_runs_on_pull_requests_weekly_and_on_dispatch(self):
        """No ``push``: the pull request already linted the commit."""
        on = lint()['on']
        self.assertEqual(set(on), {'pull_request', 'schedule', 'workflow_dispatch'})
        self.assertEqual(on['pull_request'], {'branches': ['main', 'develop']})
        (entry,) = on['schedule']
        self.assertRegex(entry['cron'], r'^\d+ \d+ \* \* [0-6]$')

    def test_only_a_pull_requests_runs_are_superseded(self):
        self.assertEqual(lint()['concurrency'], {
            'group': "lint-${{ github.event_name == 'pull_request' && github.ref || github.run_id }}",
            'cancel-in-progress': "${{ github.event_name == 'pull_request' }}",
        })

    def test_one_job_reports_the_required_context(self):
        """Both rulesets name ``Lint``, so a rename leaves their required check pending."""
        spec = lint()
        self.assertEqual(spec['name'], 'Lint')
        self.assertEqual(set(spec['jobs']), {JOB, 'discussion'})
        self.assertEqual(spec['jobs'][JOB]['name'], 'Lint')
        self.assertNotIn('if', spec['jobs'][JOB])

    def test_it_lints_on_latest(self):
        job = lint()['jobs'][JOB]
        (setup,) = [entry for entry in steps(job) if str(entry.get('uses', '')).startswith('actions/setup-python@')]
        self.assertEqual(setup['with']['python-version'], '${{ steps.python-versions.outputs.latest }}')
        (read_versions,) = [entry for entry in steps(job) if entry.get('id') == 'python-versions']
        self.assertEqual(read_versions['run'], 'python3 util/python_versions.py --github-output')


@needs_tree
@needs_yaml
class TestTheLinters(StepTest):
    """Each linter runs its Makefile target, advisory ones first."""

    def test_the_linters_run_advisory_first_then_blocking_then_actionlint(self):
        found = [entry.get('name') for entry in steps(lint()['jobs'][JOB])]
        start = found.index(ADVISORY[0][0])
        self.assertEqual(found[start:found.index(ACTIONLINT) + 1],
                         [name for name, _ in ADVISORY + BLOCKING] + [ACTIONLINT])

    def test_only_the_advisory_steps_continue_on_error(self):
        for name, _ in ADVISORY:
            with self.subTest(step=name):
                self.assertIs(named(name).get('continue-on-error'), True)
        for name in [name for name, _ in BLOCKING] + [ACTIONLINT]:
            with self.subTest(step=name):
                self.assertNotIn('continue-on-error', named(name))

    def test_each_runs_its_makefile_target(self):
        """Each target's whole recipe is its linter, with its flag set, over the paths it lints."""
        makefile = read('Makefile')
        phony = makefile.partition('.PHONY:')[2].splitlines()[0].split()
        for name, target in ADVISORY + BLOCKING:
            with self.subTest(step=name):
                lines = named(name)['run'].splitlines()
                index = lines.index('make {} RUN= 2>&1 | tee {}.log'.format(target, name))
                self.assertEqual(lines[index + 1], 'status=${PIPESTATUS[0]}')
                self.assertEqual([line for line in lines if line.strip()][-1], 'exit "$status"')
                self.assertIn(target, phony)
                paths = 'lorem $(VERMIN_TESTS)' if target == 'vermin-ci' else 'lorem'
                self.assertEqual([line for _, line in recipe(makefile, target)],
                                 ['$(RUN) {0} $({1}_FLAGS) {2}'.format(name, name.upper(), paths)])

    @needs_bash
    def test_each_exits_with_its_targets_status_and_summarises_the_linters_verdict(self):
        """Each step under ``bash -e``, with a stand-in ``make`` that passes, then fails as make does."""
        self.stand_in('make', MAKE)
        for name, target in ADVISORY + BLOCKING:
            output, verdict = OUTPUTS[name]
            for fail, status in (('', 0), ('1', 2)):
                with self.subTest(step=name, status=status):
                    got, log = self.run_step(named(name)['run'], OUTPUT=output, FAIL=fail)
                    self.assertEqual(got, status, log)
                    self.assertEqual(self.written('calls'), 'make {} RUN=\n'.format(target))
                    summary = self.written('summary.md')
                    self.assertTrue(summary.startswith('### {}\n```\n'.format(name)), summary)
                    self.assertIn(verdict, summary)
                    self.assertNotIn('make: ***', summary)
                    self.assertEqual(self.written(os.path.join('runner', 'lint-summary.md')), summary)

    @needs_bash
    def test_a_log_without_a_verdict_says_so(self):
        """The fault case: a linter that printed nothing gets a placeholder, not an empty block."""
        self.stand_in('make', MAKE)
        for name, placeholder in (('bandit', 'no run metrics in output'), ('mypy', 'no verdict in output'),
                                  ('vermin', 'no verdict in output'), ('pylint', 'none'), ('pycodestyle', 'none')):
            with self.subTest(step=name):
                got, log = self.run_step(named(name)['run'], OUTPUT='', FAIL='1')
                self.assertEqual(got, 2, log)
                self.assertRegex(self.written('summary.md'), r'\n{}\n```\n$'.format(re.escape(placeholder)))

    def test_the_install_step_installs_every_linter_and_no_lorem(self):
        """lorem depends on nothing, so the linters read it from the checkout."""
        run = named('Install lint tools')['run']
        installed = re.fullmatch(r'python -m pip install -U ([a-z ]+)', run)
        self.assertIsNotNone(installed, run)
        self.assertEqual(installed.group(1).split(), sorted(name for name, _ in ADVISORY + BLOCKING))

    def test_pylint_mypy_and_vermin_lint_for_the_requires_python_floor(self):
        """pylint and mypy otherwise assume the Python they run on; vermin's ``-`` checks only that nothing needs
        newer. mypy takes :data:`MYPY_OLDEST` where the floor is older."""
        self.assertEqual(flag(variables()['PYLINT_FLAGS'], '--py-version'), floor())
        mypy = configparser.ConfigParser()
        mypy.read_string(read('mypy.ini'))
        oldest = max(tuple(map(int, floor().split('.'))), MYPY_OLDEST)
        self.assertEqual(mypy.get('mypy', 'python_version'), '.'.join(map(str, oldest)))
        self.assertNotRegex(variables()['MYPY_FLAGS'], r'(?:^|\s)--python-version\b')
        self.assertRegex(read('vermin.ini'), r'(?m)^targets = {}-$'.format(re.escape(floor())))
        self.assertNotRegex(variables()['VERMIN_FLAGS'], r'(?:^|\s)(?:-t|--target)\b')

    def test_pycodestyle_and_pylint_read_one_line_length(self):
        found = variables()
        self.assertEqual(flag(found['PYCODESTYLE_FLAGS'], '--max-line-length'), '120')
        self.assertEqual(flag(found['PYLINT_FLAGS'], '--max-line-length'), '120')

    def test_unit_tests_runs_no_linter(self):
        for job_id, job in workflow('unit-tests.yml')['jobs'].items():
            for entry in steps(job):
                with self.subTest(job=job_id, step=entry.get('name')):
                    for tool in [name for name, _ in ADVISORY + BLOCKING] + [ACTIONLINT]:
                        self.assertNotRegex(str(entry.get('run', '')), r'\b{}\b'.format(tool))


@needs_tree
@needs_yaml
class TestActionlint(StepTest):
    """actionlint runs a verified release, blocks, and ignores only known false positives."""

    def test_the_version_and_checksum_are_pinned(self):
        env = named(ACTIONLINT)['env']
        self.assertRegex(str(env['ACTIONLINT_VERSION']), r'^\d+\.\d+\.\d+$')
        self.assertRegex(str(env['ACTIONLINT_SHA256']), r'^[0-9a-f]{64}$')

    def test_it_downloads_verifies_unpacks_then_runs(self):
        script = named(ACTIONLINT)['run']
        order = [
            ('download', r'curl\b.*releases/download/v\$\{ACTIONLINT_VERSION\}/'),
            ('verify', r'\$ACTIONLINT_SHA256\b.*\|\s*sha256sum -c -'),
            ('unpack', r'tar -xzf\b'),
            ('run', r'"\$RUNNER_TEMP/actionlint" -oneline\b'),
        ]
        positions = []
        for what, pattern in order:
            match = re.search(pattern, script, re.S)
            self.assertIsNotNone(match, 'the step does not {}: {!r}'.format(what, pattern))
            positions.append(match.start())
        self.assertEqual(positions, sorted(positions), 'download, verify, unpack and run are out of order')
        # sha256sum ends its pipe, so its status is the line's, and nothing may discard it.
        self.assertNotRegex(script, r'sha256sum -c -(?:[^\n]*\\\n)*[^\n]*\|\|')

    @needs_bash
    @unittest.skipIf(shutil.which('sha256sum') is None, 'the step verifies with sha256sum')
    def test_a_download_failing_its_checksum_fails_the_step_before_it_unpacks(self):
        """The step with :data:`STAND_INS` on ``PATH``: given the download's own checksum it runs through, given
        the pinned one it stops."""
        step = named(ACTIONLINT)
        self.assertNotIn('shell', step)
        for name, body in STAND_INS.items():
            self.stand_in(name, '#!/bin/sh\nprintf \'{} %s\\n\' "$*" >> "$CALLS"\n{}'.format(name, body))
        env = {name: str(value) for name, value in step['env'].items()}
        env.update(DOWNLOAD=DOWNLOAD, PATH='{}:{}:/usr/bin:/bin'.format(
            os.path.join(self.tmp, 'bin'), os.path.dirname(shutil.which('sha256sum'))))
        own = hashlib.sha256(DOWNLOAD.encode('utf-8')).hexdigest()
        self.assertNotEqual(own, env['ACTIONLINT_SHA256'])
        for checksum, status, ran in ((own, 0, ['curl', 'tar', 'actionlint', 'actionlint']),
                                      (env['ACTIONLINT_SHA256'], 1, ['curl'])):
            with self.subTest(checksum=checksum):
                got, log = self.run_step(step['run'], **dict(env, ACTIONLINT_SHA256=checksum))
                self.assertEqual(got, status, log)
                self.assertEqual([call.split()[0] for call in self.written('calls').splitlines()], ran)

    def test_it_bounds_its_time(self):
        minutes = named(ACTIONLINT).get('timeout-minutes')
        self.assertIsInstance(minutes, int)
        self.assertLess(minutes, lint()['jobs'][JOB]['timeout-minutes'])

    def test_it_lints_every_workflow_and_exits_with_actionlints_status(self):
        """Every workflow, create-release.yml and conda-dry-run.yml included (#138)."""
        script = named(ACTIONLINT)['run']
        # The command with its continuation lines, up to the end of its last line.
        run = re.search(r'"\$RUNNER_TEMP/actionlint" -oneline\b(?:[^\n]*\\\n)*[^\n]*\n', script)
        self.assertIsNotNone(run, 'the step does not run actionlint')
        self.assertTrue(run.group(0).endswith(' .github/workflows/*.yml 2>&1 | tee actionlint.log\n'), run.group(0))
        self.assertNotRegex(run.group(0), r'\|\|')
        self.assertNotRegex(script, r'"\$@"|create-release')
        after = script[run.end():].splitlines()
        self.assertEqual(after[0].strip(), 'status=${PIPESTATUS[0]}')
        self.assertEqual([line for line in after if line.strip()][-1].strip(), 'exit "$status"')

    def test_it_runs_after_a_failed_setup_and_a_finding_skips_nothing(self):
        self.assertIn(named(ACTIONLINT).get('if'), RUNS_AFTER_A_FAILURE)
        found = steps(lint()['jobs'][JOB])
        index = next(i for i, entry in enumerate(found) if entry.get('name') == ACTIONLINT)
        skipped = [entry.get('name') or entry.get('uses') for entry in found[index + 1:]
                   if entry.get('if') not in RUNS_AFTER_A_FAILURE | {REPORTS}]
        self.assertEqual(skipped, [], 'a finding would skip these steps; move actionlint below them')

    def test_every_ignore_is_a_known_one(self):
        patterns = [match.group('pattern') for match in IGNORE.finditer(named(ACTIONLINT)['run'])]
        self.assertEqual(sorted(patterns), sorted(IGNORES))

    def test_each_ignore_hides_only_its_message(self):
        for pattern, (hidden, shown) in IGNORES.items():
            with self.subTest(pattern=pattern):
                self.assertRegex(hidden, pattern)
                for message in shown:
                    self.assertNotRegex(message, pattern)

    def test_a_workflow_still_sets_concurrency_queue(self):
        users = []
        for name in names():
            spec = workflow(name)
            blocks = [spec.get('concurrency')] + [(job or {}).get('concurrency') for job in spec['jobs'].values()]
            if any(isinstance(block, dict) and 'queue' in block for block in blocks):
                users.append(name)
        self.assertTrue(users, 'no workflow sets concurrency.queue; drop its -ignore pattern from Lint')

    def test_a_workflow_still_listens_for_status_changed(self):
        users = []
        for name in names():
            on = workflow(name)['on']
            issues = on.get('issues') if isinstance(on, dict) else None
            types = issues.get('types') if isinstance(issues, dict) else None
            if 'status_changed' in ([types] if isinstance(types, str) else types or []):
                users.append(name)
        self.assertTrue(users, 'no workflow listens for issues status_changed; drop its -ignore pattern from Lint')


class TestTheFindings(unittest.TestCase):
    """What Lint found on the tree stays fixed."""

    @needs_tree
    def test_every_setup_python_is_one_pinned_release(self):
        """actionlint fails a setup-python too old to run, and one release lets a bump move every pin."""
        found = {}
        for name in names():
            for match in SETUP_PYTHON.finditer(text(name)):
                found.setdefault((match.group('sha'), match.group('version')), []).append(name)
        self.assertIn(WORKFLOW, [name for users in found.values() for name in users])
        self.assertEqual(len(found), 1, found)
        uses = sum(len(re.findall(r'(?m)^\s*(?:-\s+)?uses:\s*actions/setup-python@', text(name))) for name in names())
        self.assertEqual(uses, len(next(iter(found.values()))), 'a setup-python is pinned some other way')

    def test_every_nosec_names_its_test_and_a_reason(self):
        for path, number, line in package_lines():
            if re.search(r'#\s*nosec\b', line):
                with self.subTest(file=path, line=number):
                    self.assertRegex(line, NOSEC)


if __name__ == '__main__':
    unittest.main()
