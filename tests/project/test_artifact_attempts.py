# -*- coding: utf-8 -*-
"""#137: a job reads the artifact the latest attempt of its run uploaded.

A re-run's upload lands beside the earlier attempt's under the same name, and
neither download picks by attempt: ``actions/download-artifact`` takes the highest
artifact id, ``gh run download --name`` the first listed, and ids do not follow
upload time. So each artifact a job reads from its own run, or from the run a
``workflow_run`` reports, is uploaded as ``<name>-${{ github.run_attempt }}`` and
read as ``<name>-*``, and the reader takes the highest attempt up to that run's
own, as Unit Tests' ``coverage`` job reads the coverage data. Lint's and Python
Versions' ``discussion`` jobs take the attempt their producing job names instead.

* :class:`TestNoBareName`: no ``actions/download-artifact`` step and no ``gh run
  download`` in :file:`.github/workflows/` reads by name, or by a pattern other
  than an upload's name with ``*`` for its attempt, and every upload is named by
  attempt but those :data:`UNREAD` names, which no job reads. A called workflow's
  jobs upload into their caller's run, so no two workflows of one run upload under
  one name, and a read there takes one name of any of them (#203).
* :class:`TestTheLatestAttempt`: each reader, run under ``bash`` over the layout its
  download writes, takes the highest attempt up to the run's own, past a later
  attempt and a name that is no attempt. :data:`COVERAGE`, :data:`NAMED` and
  :data:`OTHER_RUN` name the readers it does not run;
  :mod:`tests.project.test_report_attempt` runs the ``discussion`` jobs'.

The source distribution does not ship :file:`.github/`, so each skips there, as it
does without PyYAML. Ported from DictDumper's.

"""

from __future__ import annotations

#: Test tier (#172): reads the workflows and runs their readers under bash, a question about the tree.
__tier__ = 'LATEST'

import fnmatch
import os
import pathlib
import re
import shlex
import shutil
import subprocess  # nosec: B404
import sys
import tempfile
import unittest
from typing import TYPE_CHECKING

from tests import _workflows
from tests._bash import bash_argv
from util import check_suite_report

if TYPE_CHECKING:
    from typing import Any

#: The suffix naming an upload by attempt.
ATTEMPT = '-${{ github.run_attempt }}'
#: A ``gh run download`` and the rest of its command, its continued lines included.
GH = re.compile(r'\bgh run download\b(?P<args>(?:\\\n|[^\n])*)')
#: How a step names its own run's id.
OWN_RUN = ('$GITHUB_RUN_ID', '${GITHUB_RUN_ID}', '${{ github.run_id }}')
#: The ``gh run download`` options taking a value, and the kind of read each names.
GH_OPTIONS = {'--name': 'name', '-n': 'name', '--pattern': 'pattern', '-p': 'pattern',
              '--dir': None, '-D': None, '--repo': None, '-R': None}
#: The step after a ``download-artifact`` read by pattern, which takes the attempt.
PICK = "Pick the latest attempt's "
#: Each reader taking an attempt, by workflow and job: the file its artifact holds, and
#: where the latest attempt's lands, in the workspace or ``$RUNNER_TEMP``, or ``None``
#: for the directory the step outputs as ``dir``.
READERS = {
    ('conda-dry-run.yml', 'conda-test'): ('lorem-1.4.0-py_0.conda', '$RUNNER_TEMP/conda-channel/noarch'),
    ('create-release.yml', 'conda-test'): ('lorem-1.4.0-py_0.conda', '$RUNNER_TEMP/conda-channel/noarch'),
    ('create-release.yml', 'conda'): ('lorem-1.4.0-py_0.conda', None),
    ('create-release.yml', 'pypi-ktlo'): ('python_lorem-1.4.0-py3-none-any.whl', '$RUNNER_TEMP/wheel'),
    ('cron-issue-pr-kinds.yml', 'pr'): ('kinds.json', '$RUNNER_TEMP/kinds'),
    ('cron-python-versions.yml', 'pr'): ('plan.json', '$RUNNER_TEMP/proposal'),
    ('deploy-pages.yml', 'publish-pages'): ('index.html', 'docs/build/html'),
    ('python-compatibility.yml', 'compatibility'): ('python_lorem-1.4.0-py3-none-any.whl', '$RUNNER_TEMP/wheel'),
}
#: Unit Tests' reader, not run here.
COVERAGE = ('unit-tests.yml', 'coverage')
#: The readers taking the attempt their producing job names, not run here:
#: :mod:`tests.project.test_report_attempt` runs them.
NAMED = {('cron-python-versions.yml', 'discussion'), ('lint.yml', 'discussion')}
#: The reader of another run's artifact, Coverage Comment's of the Unit Tests run it
#: reports, not run here.
OTHER_RUN = {('coverage-comment.yml', 'comment')}
#: The uploads not named by attempt, by their name up to its first expression: no job
#: or run reads them, and a person downloads the coverage report.
UNREAD = ('coverage-html',)
#: How a job-level ``uses:`` names a workflow of this repository.
LOCAL = './.github/workflows/'
#: A ``gh`` answering ``run download --pattern P --dir D`` with an artifact per attempt.
FAKE_GH = '''\
import os, pathlib, sys
args = sys.argv[1:]
assert args[:2] == ['run', 'download'], args
given = dict(zip(args[3::2], args[4::2]))
pattern, target = given['--pattern'], pathlib.Path(given['--dir'])
for attempt in [*os.environ['FAKE_ATTEMPTS'].split(), 'latest']:
    part = target / (pattern[:-1] + attempt)
    part.mkdir(parents=True)
    (part / os.environ['FAKE_FILE']).write_text(attempt + '\\n', encoding='utf-8')
'''


def documents() -> dict[str, Any]:
    """Every workflow, parsed, or the caller skipped where :file:`.github/` is not shipped."""
    if not _workflows.WORKFLOWS.is_dir():
        raise unittest.SkipTest('.github/ is not shipped in the source distribution')
    return {path.name: _workflows.load(path.name) for path in sorted(_workflows.WORKFLOWS.glob('*.y*ml'))}


def gh_reads(script: str) -> list[tuple[str, str, str]]:
    """Each ``gh run download`` in ``script``: the run it reads, ``own`` for its own, what it reads by, and the
    value."""
    found = []
    for match in GH.finditer(script):
        run_id, kind, value = None, 'every artifact', ''
        args = iter(shlex.split(match['args'].replace('\\\n', ' '), comments=True))
        for arg in args:
            option, equals, given = arg.partition('=')
            if option in GH_OPTIONS:
                given = given if equals else next(args, '')
                kind, value = (GH_OPTIONS[option], given) if GH_OPTIONS[option] else (kind, value)
            elif not arg.startswith('-') and run_id is None:
                run_id = arg
        found.append(('own' if run_id in OWN_RUN else str(run_id), kind, value))
    return found


def reads(document: dict[str, Any]) -> list[tuple[str, int, str, str, str]]:
    """Each artifact read in ``document``: its job, step index, the run it reads, what it reads by, and the value."""
    found = []
    for job_id, job in (document.get('jobs') or {}).items():
        for index, step in enumerate(job.get('steps') or []):
            if str(step.get('uses', '')).startswith('actions/download-artifact@'):
                given = step.get('with') or {}
                kind = next((key for key in ('name', 'pattern', 'artifact-ids') if key in given), 'every artifact')
                found.append((job_id, index, str(given.get('run-id', 'own')), kind, str(given.get(kind, ''))))
            found.extend((job_id, index, *read) for read in gh_reads(str(step.get('run', ''))))
    return found


def uploads(document: dict[str, Any]) -> list[str]:
    """The name of each artifact ``document`` uploads, as written."""
    return [str((step.get('with') or {}).get('name', 'artifact')) for job in (document.get('jobs') or {}).values()
            for step in job.get('steps') or [] if str(step.get('uses', '')).startswith('actions/upload-artifact@')]


def called(document: dict[str, Any]) -> list[str]:
    """Each workflow of this repository a job of ``document`` calls, by file name."""
    return [str(job['uses']).removeprefix(LOCAL) for job in (document.get('jobs') or {}).values()
            if str(job.get('uses', '')).startswith(LOCAL)]


def runs(found: dict[str, Any]) -> dict[str, list[str]]:
    """The workflows of each run the workflows ``found`` start, by the one starting it: it, then each it calls,
    transitively, whose jobs upload into its run. A workflow taking ``workflow_call`` alone starts none."""
    started = {}
    for name, document in found.items():
        on = document.get('on') or {}
        if set(on if isinstance(on, (dict, list)) else [on]) - {'workflow_call'}:
            members, todo = [], [name]
            while todo:
                member = todo.pop(0)
                if member in found and member not in members:
                    members.append(member)
                    todo.extend(called(found[member]))
            started[name] = members
    return started


def problems(found: dict[str, Any]) -> list[str]:
    """Every upload in the workflows ``found`` not named by attempt, every read by a name attempts share, and every
    name two workflows of one run upload under."""
    wrong = []
    every = [upload for document in found.values() for upload in uploads(document)]
    started = runs(found)
    for root, members in sorted(started.items()):
        owners: dict[str, list[str]] = {}
        for member in members:
            for upload in dict.fromkeys(uploads(found[member])):
                owners.setdefault(upload, []).append(member)
        wrong += [f"{root}'s run holds {upload} from {' and '.join(sorted(names))}"
                  for upload, names in owners.items() if len(names) > 1]
    for name, document in sorted(found.items()):
        jobs = document.get('jobs') or {}
        mine = uploads(document)
        wrong += [f'{name} uploads {upload}, not named by attempt' for upload in mine
                  if not upload.endswith(ATTEMPT) and not upload.startswith(UNREAD)]
        # Its run's uploads are those of every workflow of each run it runs in, a caller's included.
        ours = [upload for members in started.values() if name in members for member in members
                for upload in uploads(found[member])] or mine
        for job_id, index, run, kind, value in reads(document):
            step = jobs[job_id]['steps'][index]
            where = f"{name} {job_id}: {step.get('name') or step.get('uses')}"
            # Another run's upload may be any workflow's.
            readable = ours if run == 'own' else every
            matched = [upload for upload in readable if fnmatch.fnmatchcase(upload, value)]
            if kind in ('name', 'every artifact'):
                wrong.append(f'{where} reads {value or "every artifact"} by name')
            elif kind != 'pattern' or not matched or not all(upload.endswith(ATTEMPT) for upload in matched):
                wrong.append(f"{where} reads {value}, matching {', '.join(matched) or 'no upload'}, not an upload "
                             'named by attempt')
            elif len(set(matched)) > 1 or value not in {upload.removesuffix(ATTEMPT) + '-*' for upload in matched}:
                wrong.append(f'{where} reads {value}, which takes more than one upload')
    return wrong


class TestNoBareName(unittest.TestCase):
    """Every upload a job reads is named by attempt, and every download reads by attempt."""

    def setUp(self) -> None:
        self.documents = documents()

    def test_no_upload_or_download_shares_a_name_across_attempts(self) -> None:
        self.assertEqual(problems(self.documents), [])

    def test_the_scan_finds_each_reader(self) -> None:
        found = {(name, job_id, run == 'own', kind) for name, document in self.documents.items()
                 for job_id, _, run, kind, _ in reads(document)}
        self.assertEqual(found, {(name, job_id, (name, job_id) not in OTHER_RUN, 'pattern')
                                 for name, job_id in [*READERS, *NAMED, COVERAGE, *OTHER_RUN]})

    def test_each_upload_by_attempt_is_read(self) -> None:
        """An upload by attempt that nothing reads is a stale rename; ``job-summary-*`` is CI Reports'."""
        patterns = [value for document in self.documents.values() for *_, value in reads(document)]
        patterns.append(check_suite_report.ARTIFACT)
        for name, document in sorted(self.documents.items()):
            for upload in uploads(document):
                with self.subTest(workflow=name, upload=upload):
                    read = any(fnmatch.fnmatchcase(upload, pattern) for pattern in patterns)
                    self.assertEqual(read, upload.endswith(ATTEMPT))

    def test_each_unread_name_is_uploaded(self) -> None:
        every = [upload for document in self.documents.values() for upload in uploads(document)]
        for prefix in UNREAD:
            with self.subTest(prefix=prefix):
                self.assertTrue(any(upload.startswith(prefix) for upload in every), prefix)

    def test_a_read_by_name_is_caught(self) -> None:
        for name, job_id in sorted([*READERS, *NAMED, *OTHER_RUN]):
            with self.subTest(workflow=name, job=job_id):
                found = _workflows.load(name)
                [(_, index, _, _, value)] = [read for read in reads(found) if read[0] == job_id]
                step = found['jobs'][job_id]['steps'][index]
                bare = value[:-len('-*')]
                if 'run' in step:
                    step['run'] = step['run'].replace(f"--pattern '{value}'", f'--name {bare}')
                else:
                    step['with'] = {'name': bare, 'path': step['with']['path']}
                self.assertEqual(problems({name: found}), [f"{name} {job_id}: {step['name']} reads {bare} by name"])
        found = _workflows.load('lint.yml')
        # [2]: the step after the checkout and its second attempt.
        del found['jobs']['discussion']['steps'][2]['with']['pattern']
        self.assertEqual(problems({'lint.yml': found}),
                         ['lint.yml discussion: Download the report reads every artifact by name'])

    def test_an_upload_or_pattern_an_earlier_attempt_shares_is_caught(self) -> None:
        found = _workflows.load('create-release.yml')
        [upload] = [step for step in found['jobs']['conda-build']['steps']
                    if step.get('name') == 'Upload the conda package']
        upload['with']['name'] = 'conda-package'
        self.assertEqual(problems({'create-release.yml': found}), [
            'create-release.yml uploads conda-package, not named by attempt',
            *(f'create-release.yml {job_id}: Download the conda package reads conda-package-*, matching no upload, '
              'not an upload named by attempt' for job_id in ('conda-test', 'conda'))])
        found = _workflows.load('lint.yml')
        found['jobs']['discussion']['steps'][2]['with']['pattern'] = 'lint-*'
        self.assertEqual(problems({'lint.yml': found}), [
            'lint.yml discussion: Download the report reads lint-*, which takes more than one upload'])
        found = _workflows.load('unit-tests.yml')
        found['jobs']['coverage']['steps'][-1]['with']['name'] = 'coverage-data-stray'
        self.assertEqual(problems({'unit-tests.yml': found}), [
            'unit-tests.yml uploads coverage-data-stray, not named by attempt',
            'unit-tests.yml coverage: Download coverage data reads coverage-data-*, matching '
            'coverage-data-${{ github.run_attempt }}, coverage-data-stray, not an upload named by attempt'])

    def test_a_run_holds_each_workflow_it_calls(self) -> None:
        """Not vacuous: Create Release's run holds Unit Tests' and Conda Dry Run's uploads, and GitHub Pages' Unit
        Tests'; Conda Dry Run's own run holds its own alone."""
        started = runs(self.documents)
        self.assertEqual(started['create-release.yml'], ['create-release.yml', 'unit-tests.yml', 'conda-dry-run.yml'])
        self.assertEqual(started['deploy-pages.yml'], ['deploy-pages.yml', 'unit-tests.yml'])
        self.assertEqual(started['conda-dry-run.yml'], ['conda-dry-run.yml'])
        self.assertEqual([name for name, members in started.items() if len(members) > 1],
                         ['create-release.yml', 'deploy-pages.yml'])

    def dry_run_named(self, prefix: str) -> dict[str, Any]:
        """Every workflow, Conda Dry Run's package uploaded as ``prefix`` by attempt and read as ``prefix-*``."""
        found = _workflows.load('conda-dry-run.yml')
        [upload] = [step for step in found['jobs']['conda-build']['steps']
                    if step.get('name') == 'Upload the conda package']
        upload['with']['name'] = prefix + ATTEMPT
        [download] = [step for step in found['jobs']['conda-test']['steps']
                      if step.get('name') == 'Download the conda package']
        download['with']['pattern'] = prefix + '-*'
        return {**self.documents, 'conda-dry-run.yml': found}

    def test_a_name_a_called_workflow_shares_with_its_caller_is_caught(self) -> None:
        """#203: called, Conda Dry Run uploads into Create Release's run, so its package named as Create Release's
        collides there, and one named under Create Release's pattern is one more upload that pattern takes."""
        self.assertEqual(problems(self.dry_run_named('conda-package')), [
            "create-release.yml's run holds conda-package-${{ github.run_attempt }} from conda-dry-run.yml and "
            'create-release.yml'])
        self.assertEqual(problems(self.dry_run_named('conda-package-dry')), [
            f'create-release.yml {job_id}: Download the conda package reads conda-package-*, which takes more than '
            'one upload' for job_id in ('conda-test', 'conda')])

    def test_another_runs_read_is_judged_too(self) -> None:
        self.assertEqual(gh_reads('gh run download "$RUN_ID" --name coverage-summary --dir "$dir"'),
                         [('$RUN_ID', 'name', 'coverage-summary')])
        self.assertEqual(gh_reads('gh run download "$GITHUB_RUN_ID" -n x \\\n  -D y\ngh run download 1 -p z-*'),
                         [('own', 'name', 'x'), ('1', 'pattern', 'z-*')])
        self.assertEqual(gh_reads('gh run download "$GITHUB_RUN_ID" --pattern=x-* --dir=y'),
                         [('own', 'pattern', 'x-*')])
        found = _workflows.load('coverage-comment.yml')
        step = found['jobs']['comment']['steps'][0]
        step['run'] = step['run'].replace("--pattern 'coverage-summary-*'", '--name coverage-summary')
        self.assertEqual(problems({**self.documents, 'coverage-comment.yml': found}), [
            'coverage-comment.yml comment: Post or update the coverage comment reads coverage-summary by name'])


@unittest.skipIf(shutil.which('bash') is None or os.name == 'nt', 'needs bash and a POSIX shell')
class TestTheLatestAttempt(unittest.TestCase):
    """Each reader of its run's artifact takes the highest attempt up to the run's own.

    download-artifact writes a lone match into ``path`` itself and each of several
    into ``path/<name>``; ``gh run download --pattern`` always the latter.

    """

    def setUp(self) -> None:
        self.documents = documents()
        self.tmp = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(prefix='lorem-137-')))
        self.bin = self.tmp / 'bin'
        self.bin.mkdir()
        gh = self.bin / 'gh'
        gh.write_text(f'#!{sys.executable}\n{FAKE_GH}', encoding='utf-8')
        gh.chmod(0o755)

    def reader(self, name: str, job_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
        """Job ``job_id``'s read of its run's artifact, and the step taking the attempt."""
        steps = self.documents[name]['jobs'][job_id]['steps']
        [(_, index, _, _, _)] = [read for read in reads(self.documents[name]) if read[0] == job_id]
        if 'run' in steps[index]:
            return steps[index], steps[index]
        self.assertTrue(steps[index + 1]['name'].startswith(PICK), steps[index + 1]['name'])
        return steps[index], steps[index + 1]

    def run_reader(self, name: str, job_id: str, file: str, attempts: tuple[int, ...], run_attempt: int,
                   work: pathlib.Path) -> subprocess.CompletedProcess[str]:
        """The reader's script, run in ``work`` over ``attempts``' artifacts holding ``file``, with the run at
        ``run_attempt``."""
        read, pick = self.reader(name, job_id)
        workspace, temp = work / 'workspace', work / 'temp'
        workspace.mkdir(parents=True)
        temp.mkdir()
        if 'with' in read:
            path = read['with']['path'].replace('${{ runner.temp }}', str(temp))
            root, prefix = workspace / path, read['with']['pattern'][:-1]
            for attempt in [*map(str, attempts), *(['latest'] if len(attempts) > 1 else [])]:
                part = root / f'{prefix}{attempt}' if len(attempts) > 1 else root
                part.mkdir(parents=True, exist_ok=True)
                (part / file).write_text(f'{attempt}\n', encoding='utf-8')
        script = work / 'step.sh'
        script.write_text(pick['run'], encoding='utf-8')
        env = {'PATH': f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}", 'LC_ALL': 'C', 'RUNNER_TEMP': str(temp),
               'GITHUB_RUN_ID': '1', 'GITHUB_RUN_ATTEMPT': str(run_attempt), 'GITHUB_REPOSITORY': 'owner/repository',
               'GITHUB_OUTPUT': str(work / 'output'), 'FAKE_ATTEMPTS': ' '.join(map(str, attempts)), 'FAKE_FILE': file}
        return subprocess.run(bash_argv('-eo', 'pipefail', str(script)),  # nosec: B603 B607
                              cwd=workspace, env=env, capture_output=True, text=True, check=False, timeout=30)

    def check_latest(self, readers: dict[tuple[str, str], tuple[str, str | None]]) -> None:
        """Each of ``readers``, as :data:`READERS` holds them, takes the highest attempt up to its run's."""
        for (name, job_id), (file, landing) in sorted(readers.items()):
            for attempts, run_attempt, latest in (((1,), 1, 1), ((1, 2), 2, 2), ((2,), 2, 2), ((1,), 2, 1),
                                                  ((1, 2, 3), 2, 2), ((9, 10), 10, 10)):
                with self.subTest(workflow=name, job=job_id, attempts=attempts, run_attempt=run_attempt):
                    work = self.tmp / f"{name}-{job_id}-{'-'.join(map(str, attempts))}-{run_attempt}"
                    result = self.run_reader(name, job_id, file, attempts, run_attempt, work)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    if landing is None:
                        (line,) = (work / 'output').read_text(encoding='utf-8').splitlines()
                        self.assertTrue(line.startswith('dir='), line)
                        landed = pathlib.Path(line.removeprefix('dir='))
                    else:
                        landed = pathlib.Path(landing.replace('$RUNNER_TEMP', str(work / 'temp')))
                        landed = work / 'workspace' / landed
                    self.assertEqual((landed / file).read_text(encoding='utf-8'), f'{latest}\n')

    def test_each_reader_is_tested(self) -> None:
        found = {(name, job_id) for name, document in self.documents.items() for job_id, *_ in reads(document)}
        self.assertEqual(found - {COVERAGE} - NAMED - OTHER_RUN, set(READERS))

    def test_each_reader_takes_the_latest_attempt_up_to_its_runs(self) -> None:
        self.check_latest(READERS)

    def test_a_gh_reader_with_no_attempt_up_to_its_runs_fails(self) -> None:
        for name, job_id in sorted(key for key in READERS if 'run' in self.reader(*key)[0]):
            with self.subTest(workflow=name, job=job_id):
                result = self.run_reader(name, job_id, READERS[name, job_id][0], (3,), 2,
                                         self.tmp / f'{name}-{job_id}-none')
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn('artifact from attempt 2 or earlier.', result.stdout)


if __name__ == '__main__':
    unittest.main()
