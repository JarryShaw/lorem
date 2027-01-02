# -*- coding: utf-8 -*-
"""#166: each step of Unit Tests and Python Compatibility that runs the tests caps the size of what they write.

Ported from DictDumper#435.

* :class:`TestTheSteps`: each line of a ``run:`` that runs the tests --
  :mod:`unittest`, directly or under ``coverage run``, or
  ``util/coverage_report.py --base``, which runs the base's -- runs them as
  ``python util/cap_file_size.py ...``, but the line under the ``platforms`` job's
  Windows branch, since Windows has no ``RLIMIT_FSIZE``.
* :class:`TestTheScript`: :file:`util/cap_file_size.py` caps the soft and hard
  limits at its ``LIMIT``, keeps a lower hard one, and execs the command, whose
  exit status is the step's, and which ``SIGXFSZ`` kills unless it is Python. The
  KTLO legs run the script, so it keeps to the floor and these run on every leg.

The source distribution does not ship :file:`.github/`, so :class:`TestTheSteps`
skips there, as it does without PyYAML, and :class:`TestTheScript` skips where
there is no :mod:`resource`.

"""

#: Test tier (#172): util/cap_file_size.py runs every leg's tests, on that leg's interpreter.
__tier__ = 'ALL'

import copy
import importlib.util
import os
import re
import shutil
import signal
import subprocess  # nosec B404
import sys
import tempfile
import unittest

from tests._workflow_files import ROOT, needs_tree, needs_yaml, steps, workflow

SCRIPT = os.path.join(ROOT, 'util', 'cap_file_size.py')
#: The workflows whose test steps are capped.
CAPPED_WORKFLOWS = ('unit-tests.yml', 'python-compatibility.yml')
#: A command that runs the tests: :mod:`unittest`, directly or under coverage, or the base's.
TESTS = re.compile(r'-m\s*unittest\b|\butil/coverage_report\.py --base\b')
#: The cap, opening a command: after an optional ``if !`` and the command's variables.
CAPPED = re.compile(r'(?:if ! )?(?:[A-Z_]+=\S+ )*python util/cap_file_size\.py \S')
#: The branch of the job below that runs where the cap cannot.
WINDOWS = 'if [ "$RUNNER_OS" = "Windows" ]; then'
UNCAPPED_JOB = ('unit-tests.yml', 'platforms')
#: The suite's plain command, which the coverage leg runs under coverage instead.
SUITE = 'python -m unittest discover -s tests -t . -v'
#: A hard limit well under the script's, for a child to write past.
SMALL = 1 << 20


def uncapped(documents):
    """Each line of ``documents``' ``run:`` steps that runs the tests without the cap, as ``file job: line``."""
    found = []
    for name, document in sorted(documents.items()):
        for job_id, spec in (document.get('jobs') or {}).items():
            for step in steps(spec):
                windows = False
                for line in str(step.get('run', '')).splitlines():
                    line = line.strip()
                    if line == WINDOWS:
                        windows = True
                    elif line in ('else', 'fi'):
                        windows = False
                    if line.startswith('#') or not TESTS.search(line) or CAPPED.match(line):
                        continue
                    if not (windows and (name, job_id) == UNCAPPED_JOB):
                        found.append('{} {}: {}'.format(name, job_id, line))
    return found


def running_tests(documents):
    """Each ``(file, job)`` of ``documents`` with a step that runs the tests."""
    return {(name, job_id) for name, document in documents.items()
            for job_id, spec in (document.get('jobs') or {}).items()
            if any(TESTS.search(str(step.get('run', ''))) for step in steps(spec))}


@needs_tree
@needs_yaml
class TestTheSteps(unittest.TestCase):
    """Every test step runs under :file:`util/cap_file_size.py`."""

    def setUp(self):
        self.documents = {name: workflow(name) for name in CAPPED_WORKFLOWS}

    def test_every_test_step_runs_under_the_cap(self):
        self.assertEqual(uncapped(self.documents), [])

    def test_the_scan_finds_each_test_step(self):
        self.assertEqual(running_tests(self.documents), {('unit-tests.yml', job) for job in (
            'test', 'test-ktlo', 'coverage', 'platforms', 'project-tests', 'gate', 'sdist-tests')})

    def test_the_windows_branch_alone_runs_uncapped(self):
        [step] = [step for step in steps(self.documents['unit-tests.yml']['jobs']['platforms'])
                  if TESTS.search(str(step.get('run', '')))]
        lines = [line.strip() for line in step['run'].splitlines()]
        start = lines.index(WINDOWS)
        self.assertEqual(lines[start:], [WINDOWS, SUITE, 'else', 'python util/cap_file_size.py ' + SUITE, 'fi'])

    def test_an_uncapped_step_is_caught(self):
        documents = copy.deepcopy(self.documents)
        documents['python-compatibility.yml']['jobs']['compatibility']['steps'].extend(
            {'name': 'Run the tests', 'run': run} for run in (
                SUITE, 'python -munittest tests', 'python3 -m unittest -v tests.project'))
        jobs = documents['unit-tests.yml']['jobs']
        for job_id in ('test-ktlo', 'gate'):
            [found] = [step for step in steps(jobs[job_id]) if TESTS.search(str(step.get('run', '')))]
            found['run'] = found['run'].replace('python util/cap_file_size.py ', '')
        [compare] = [step for step in steps(jobs['coverage']) if step.get('name') == 'Compare with the base']
        compare['run'] = compare['run'].replace('python util/cap_file_size.py ', '')
        [tests] = [step for step in steps(jobs['test']) if step.get('id') == 'tests']
        jobs['project-tests']['steps'].append({'run': tests['run'].replace(
            'if [ "$COVERAGE" = "true" ]; then', WINDOWS).replace('python util/cap_file_size.py ', '')})
        self.assertEqual(sorted(uncapped(documents)), sorted([
            'python-compatibility.yml compatibility: ' + SUITE,
            'python-compatibility.yml compatibility: python -munittest tests',
            'python-compatibility.yml compatibility: python3 -m unittest -v tests.project',
            'unit-tests.yml test-ktlo: ' + SUITE,
            'unit-tests.yml coverage: BASE_SHA="$base" python util/coverage_report.py --base "$RUNNER_TEMP/base"',
            'unit-tests.yml project-tests: python -m coverage run --parallel-mode -m unittest discover -s tests -t .',
            'unit-tests.yml project-tests: ' + SUITE,
            'unit-tests.yml gate: ' + SUITE,
        ]))


@unittest.skipIf(importlib.util.find_spec('resource') is None, 'no resource module, as on Windows')
class TestTheScript(unittest.TestCase):
    """``python util/cap_file_size.py COMMAND ...``, as a step runs it."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='lorem-166-')
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    @staticmethod
    def script():
        spec = importlib.util.spec_from_file_location('cap_file_size', SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def run_capped(self, *command, hard=0):
        """``command`` under the script, its process given the hard limit ``hard`` first where it is set."""
        def lower():  # pragma: no cover - runs in the child
            import resource  # pylint: disable=import-outside-toplevel
            resource.setrlimit(resource.RLIMIT_FSIZE, (hard, hard))

        return subprocess.run([sys.executable, '-B', SCRIPT] + list(command), cwd=self.tmp,  # nosec B603
                              preexec_fn=lower if hard else None, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, timeout=60)

    def test_it_caps_soft_and_hard_at_the_limit(self):
        import resource  # pylint: disable=import-outside-toplevel
        limit = self.script().LIMIT
        _, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
        expected = limit if hard == resource.RLIM_INFINITY else min(limit, hard)
        read = 'import resource; print(*resource.getrlimit(resource.RLIMIT_FSIZE))'
        done = self.run_capped(sys.executable, '-c', read)
        self.assertEqual((done.returncode, done.stdout), (0, '{0} {0}\n'.format(expected)), done.stderr)
        self.assertEqual(limit, 2 * 1024 ** 3)

    def test_a_lower_hard_limit_is_kept_and_a_python_write_past_it_raises(self):
        write = 'open("big", "wb").write(bytes({}))'.format(2 * SMALL)
        done = self.run_capped(sys.executable, '-c', write, hard=SMALL)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn('File too large', done.stderr)
        self.assertEqual(os.path.getsize(os.path.join(self.tmp, 'big')), SMALL)

    def test_the_signal_kills_any_other_program(self):
        dd = shutil.which('dd')
        if dd is None:
            self.skipTest('no dd to write with')
        done = self.run_capped(dd, 'if=/dev/zero', 'of=big', 'bs={}'.format(SMALL), 'count=2', hard=SMALL)
        self.assertEqual(done.returncode, -signal.SIGXFSZ, done.stderr)

    def test_the_exit_status_is_the_commands(self):
        done = self.run_capped(sys.executable, '-c', 'raise SystemExit(7)')
        self.assertEqual(done.returncode, 7)

    def test_no_command_is_a_usage_error(self):
        done = self.run_capped()
        self.assertEqual(done.returncode, 2)
        self.assertEqual(done.stderr, 'usage: cap_file_size.py COMMAND [ARGUMENT ...]\n')


if __name__ == '__main__':
    unittest.main()
