# -*- coding: utf-8 -*-
"""Conda Dry Run (#138) runs Create Release's conda build and install test before the release, and publishes nothing.

Create Release builds and install-tests the conda package only once its release is approved, so
:file:`.github/workflows/conda-dry-run.yml` runs those jobs before: called by Create Release, whose approval waits
for it (#203), on a dispatch, and on a pull request changing what they read.

* :class:`TestTheJobsAreCreateReleases`: each job is Create Release's job of the same id, compared whole, less each
  step checking the release tags, which name no commit before the release, and the outputs those steps write, less
  its needs on the jobs no dry run has: the release test gate, the approval and ``tag``, less the ``if:`` of
  Create Release's ``python-versions``, which filters a ``workflow_run`` alone, holds on each event the dry run
  runs on of its own, and precedes Create Release's call, and with its artifact renamed, as a called workflow
  uploads into its caller's run. A change to any key of any step of either copy fails here until the other
  follows. Neither copy of a job or of any of its steps has another ``if:``, which the comparison passes when both
  carry it, but a checkout's second attempt, which runs only where the first failed.
* :class:`TestItPublishesNothing`: nothing tags, pushes, uploads to an index or a release, posts, or refers to a
  secret or the job's token (by name, by index or whole) in a step, a job's other keys or the workflow's own, as its
  ``env:``; no job names an environment or passes on secrets, and each holds ``contents: read`` alone; its one upload
  is the artifact ``conda-test`` installs. The same scan finds each of Create Release's publishers, so it reads what
  it passes.
* :class:`TestWhenItRuns`: Create Release's call, a dispatch, and a pull request into any branch that changes a file
  the jobs read: the recipe and the license file it names, :file:`pyproject.toml`, which the recipe's
  ``pip install .`` builds, the package's modules, which it builds and the test imports, the one it takes
  ``__version__`` from among them (#220), both workflows, and each file a checkout or a
  script of the jobs reads. The filter passes over :file:`lorem/py.typed`, :file:`README.md` and
  :file:`MANIFEST.in`, which the build reads but builds without, the docs and tests, and
  :file:`util/release_tags.py`, which only the tag checks run. A pull request's runs supersede each other, and a
  dispatch's never; a call keys on Create Release's run, outside Create Release's own group.

The source distribution ships neither :file:`.github/` nor :file:`conda/`, so each skips there.

"""

import ast
import copy
import glob
import os
import posixpath
import re
import unittest

from tests.project import test_ci_release as workflows

ROOT = workflows.ROOT
NAME = 'conda-dry-run.yml'
RELEASE = workflows.NAME
#: Its jobs, in order, each Create Release's job of the same id.
SHARED = ('python-versions', 'version_check', 'conda-build', 'conda-test')
#: The jobs of Create Release those need that no dry run has: the release test gate, the approval and the tag.
RELEASE_ONLY = frozenset({'unit-tests', 'github', 'tag'})
#: The step left out of a shared job: the tags it checks name no commit before the release.
TAG_CHECK = 'python3 util/release_tags.py check'
CHECK_STEP = workflows.CHECK_STEP
#: The one step with an ``if:``, by its name and its ``if:``: a checkout's second attempt, which skips only where
#: the first attempt succeeded and fails its job where it fails too.
RETRY = ('Retry the checkout', "${{ steps.checkout.outcome == 'failure' }}")
#: The steps ``conda-test`` skips on a leg below the tree's floor, which its floor check names in a notice (#225).
FLOOR_GATED = {'Install the conda package': "${{ steps.floor.outputs.below != 'true' }}",
               'Test the conda package': "${{ steps.floor.outputs.below != 'true' }}"}
#: The one job with an ``if:``, Create Release's ``python-versions``: it filters a ``workflow_run`` of Unit Tests,
#: which never starts the dry run, holds on each of :data:`DRY_EVENTS`, and precedes :data:`CALLER`.
FILTERED = 'python-versions'
#: The events the dry run runs on of its own.
DRY_EVENTS = ('workflow_dispatch', 'pull_request')
#: Create Release's job calling the dry run (#203), and the dry run's trigger for that call.
CALLER, CALLED = 'conda-dry-run', 'workflow_call'
#: Create Release's artifact prefix and the dry run's: called, the dry run uploads into Create Release's run, so its
#: package is named apart; :mod:`tests.project.test_artifact_attempts` holds a run's names apart.
ARTIFACT = ('conda-package-', 'conda-dry-run-package-')
#: What a step that tags, pushes, uploads to an index or a release, posts, or refers to a secret or the job's token
#: (by name, by index or whole) runs or uses, a reference as :data:`workflows.READ` finds it.
#: ``actions/upload-artifact`` is not one: its artifact stays in the run.
PUBLISHING = re.compile(r'softprops/action-gh-release@|pypa/gh-action-pypi-publish@|anaconda/actions/upload-package@|'
                        r'webfactory/ssh-agent@|actions/create-github-app-token@|util/release_upload\.py|'
                        r'util/release_tags\.py conda|util/discussion_report\.py|\bgit\s+(?:push|tag)\b|\bgh\s|'
                        + workflows.READ.pattern, re.IGNORECASE)
#: Create Release's jobs and steps the scan must find, as ``job`` or ``job: step``.
PUBLISHERS = ('github', 'tag', 'pypi', 'conda', "github: Mint the release App's token", 'github: Create Release',
              'tag: Load maintenance deploy key', 'tag: Create Tag', 'pypi: Publish to PyPI',
              'pypi: Publish package to TestPyPI', 'pypi: Upload package to GitHub Release',
              'conda: Upload conda packages to Anaconda', 'conda: Upload package to GitHub Release')
#: A script under :file:`util/`, as a ``run:`` names it.
SCRIPT = re.compile(r'\butil/(\w+)\.py\b')
RECIPE = 'conda/lorem/meta.yaml'
#: The recipe's ``license_file`` list.
LICENSE_FILES = re.compile(r'(?m)^  license_file:\n((?:    - .+\n)+)')
#: What the recipe's ``pip install .`` builds from: its dependencies, its Python floor and its build backend.
BUILT_FROM = ('pyproject.toml',)
#: The module :file:`pyproject.toml`'s dynamic version reads ``__version__`` from.
VERSIONED = re.compile(r'(?m)^version = \{ ?attr ?= ?"(?P<attr>[\w.]+)" ?\}$')
#: Files the filter passes over, one of each kind: the package's file other than its modules, which Unit
#: Tests builds and installs on every pull request into ``main`` or ``develop``; :file:`README.md` and
#: :file:`MANIFEST.in`, which the build reads but builds without, and which those installs read too; the docs; the
#: tests; and the script only the tag checks run.
PASSED_OVER = ('MANIFEST.in', 'README.md', 'lorem/py.typed', 'docs/source/index.rst', 'tests/__init__.py',
               'util/release_tags.py')
#: A filter entry :func:`matched` reads: a path, a directory with ``/**``, or one with ``/*`` and a suffix.
ENTRY = re.compile(r'[\w.-]+(?:/[\w.-]+)*(?:/\*\*|/\*\.\w+)?')


def workflow(name):
    """The workflow ``name``, or the caller skipped where :file:`.github/` is not shipped."""
    return workflows.load(name)


def strip_prefix(text, prefix):
    return text[len(prefix):] if text.startswith(prefix) else text


def renamed(value):
    """``value``, a part of a parsed workflow, with :data:`ARTIFACT`'s first prefix replaced by its second."""
    if isinstance(value, str):
        return value.replace(*ARTIFACT)
    if isinstance(value, dict):
        return {renamed(key): renamed(item) for key, item in value.items()}
    if isinstance(value, list):
        return [renamed(item) for item in value]
    return value


def shared(job, job_id=''):
    """Create Release's ``job`` as the dry run runs it: less its tag checks and the outputs they write, its needs on
    :data:`RELEASE_ONLY`, and for :data:`FILTERED` its ``if:``, its artifact :func:`renamed`."""
    job = copy.deepcopy(job)
    dropped = [step.get('id') for step in job['steps'] if step.get('run') == TAG_CHECK]
    job['steps'] = [step for step in job['steps'] if step.get('run') != TAG_CHECK]
    if 'outputs' in job:
        job['outputs'] = {name: value for name, value in job['outputs'].items()
                          if not any(step and 'steps.{}.outputs.'.format(step) in str(value) for step in dropped)}
    if 'needs' in job:
        job['needs'] = [name for name in workflows.needs(job) if name not in RELEASE_ONLY]
    if job_id == FILTERED:
        job.pop('if', None)
    return renamed(job)


def publishes(value):
    """Whether a string of ``value``, a part of a parsed workflow, holds a :data:`PUBLISHING` match.

    Each string is searched as :func:`workflows.strings` yields it, not through ``repr()``, which writes a line break
    as ``\\n`` and so leaves no word boundary before a command or a read opening the next line.

    """
    return any(PUBLISHING.search(text) for text in workflows.strings(value))


def exposed(spec):
    """Each job of ``spec`` naming an environment, passing on secrets or holding more than ``contents: read``, and
    each publishing step.

    What publishes outside the steps counts too: ``workflow`` for the workflow's own keys, as an ``env:`` reading a
    secret, and the job for its other keys.

    """
    found = ['workflow'] if publishes({k: v for k, v in spec.items() if k != 'jobs'}) else []
    for job_id, job in spec['jobs'].items():
        if ('environment' in job or 'secrets' in job or job.get('permissions') != {'contents': 'read'}
                or publishes({k: v for k, v in job.items() if k != 'steps'})):
            found.append(job_id)
        found += ['{}: {}'.format(job_id, step.get('name') or step.get('uses')) for step in job.get('steps') or []
                  if publishes(step)]
    return found


def source(path):
    with open(os.path.join(ROOT, path), encoding='utf-8') as file:
        return file.read()


def imported(path):
    """``path``, a script under :file:`util/`, and each module of :file:`util/` it imports, transitively."""
    found, todo = set(), [path]
    while todo:
        path = todo.pop()
        if path in found:
            continue
        found.add(path)
        tree = ast.parse(source(path))
        names = [alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names]
        names += [alias.name if node.module == 'util' else str(node.module) for node in ast.walk(tree)
                  if isinstance(node, ast.ImportFrom) and not node.level for alias in node.names]
        todo += ['util/{}.py'.format(name) for name in names
                 if os.path.isfile(os.path.join(ROOT, 'util', name + '.py'))]
    return found


def versioned():
    """The module :file:`pyproject.toml`'s dynamic version reads ``__version__`` from, as ``--print-version`` does."""
    match = VERSIONED.search(source('pyproject.toml'))
    module = match.group('attr').rpartition('.')[0].replace('.', '/')
    return module + '/__init__.py' if os.path.isdir(os.path.join(ROOT, module)) else module + '.py'


def read(spec):
    """Each file of the repository a job of ``spec``, the dry run, reads.

    Of the package's files, its modules: those beside :func:`versioned`'s, which the build packages and the
    recipe's test imports (#220).

    """
    found = {'.github/workflows/' + NAME, '.github/workflows/' + RELEASE, versioned()}
    package = os.path.dirname(versioned())
    found.update(f'{package}/{name}' for name in os.listdir(os.path.join(ROOT, package)) if name.endswith('.py'))
    found.update(BUILT_FROM)
    for job in spec['jobs'].values():
        for step in job.get('steps') or []:
            found.update(str((step.get('with') or {}).get('sparse-checkout', '')).split())
            for name in SCRIPT.findall(str(step.get('run', ''))):
                found |= imported('util/{}.py'.format(name))
    for base, _, files in os.walk(os.path.join(ROOT, 'conda')):
        found.update(os.path.relpath(os.path.join(base, name), ROOT).replace(os.sep, '/') for name in files)
    for block in LICENSE_FILES.findall(source(RECIPE)):
        found.update(strip_prefix(line.strip(), '- ').strip() for line in block.splitlines())
    return found


def matched(path, entries):
    """Whether ``path`` is one of ``entries``, under one ending in ``/**``, or directly in the directory of one ending
    in ``/*<suffix>`` with that suffix, as GitHub's ``*`` matches no ``/``."""
    return any(path == entry or (entry.endswith('/**') and path.startswith(entry[:-2]))
               or ('/*.' in entry and '/**' not in entry and posixpath.dirname(path) == posixpath.dirname(entry)
                   and path.endswith(entry.rpartition('*')[2]))
               for entry in entries)


def unfiltered(spec, entries):
    """Each file :func:`read` finds that no entry of ``entries`` matches, sorted."""
    return [path for path in sorted(read(spec)) if not matched(path, entries)]


def step(job, name):
    return next(found for found in job['steps'] if found.get('name') == name)


def group(spec, context):
    """The concurrency group of ``spec``, a parsed workflow, in ``context``: a literal prefix and one expression."""
    prefix, _, body = spec['concurrency']['group'].partition('${{')
    return prefix + workflows.as_string(workflows.value(workflows.parse('${{' + body), context))


class TestTheJobsAreCreateReleases(unittest.TestCase):

    def test_it_runs_the_shared_jobs_alone(self):
        self.assertEqual(list(workflow(NAME)['jobs']), list(SHARED))

    def test_each_job_is_create_releases(self):
        dry, release = workflow(NAME)['jobs'], workflow(RELEASE)['jobs']
        for job_id in SHARED:
            with self.subTest(job=job_id):
                self.assertEqual(dry[job_id], shared(release[job_id], job_id))

    def test_an_edit_to_one_copy_alone_is_caught(self):
        release = workflow(RELEASE)['jobs']
        for job_id, change in (('conda-build', lambda job: step(job, 'Build the conda package')['env'].update(
                                    LOREM_BUILD='1')),
                               ('conda-test', lambda job: job['strategy']['matrix']['os'].pop()),
                               ('version_check', lambda job: job.update(permissions={'contents': 'write'}))):
            with self.subTest(job=job_id):
                dry = workflow(NAME)['jobs'][job_id]
                change(dry)
                self.assertNotEqual(dry, shared(release[job_id], job_id))

    def test_only_the_tag_checks_and_the_release_jobs_are_left_out(self):
        """What :func:`shared` takes away is every tag check and every need of a job no dry run has, and no more."""
        release = workflow(RELEASE)['jobs']
        self.assertEqual({name for job_id in SHARED for name in workflows.needs(release[job_id])} - set(SHARED),
                         RELEASE_ONLY)
        checks = {job_id: [found.get('name') for found in release[job_id]['steps'] if found.get('run') == TAG_CHECK]
                  for job_id in SHARED}
        self.assertEqual(checks, {'python-versions': [], 'version_check': [CHECK_STEP], 'conda-build': [CHECK_STEP],
                                  'conda-test': []})

    def test_the_rename_reaches_the_artifact_alone(self):
        """:func:`renamed` changes the upload's name, the download's pattern and the step picking the attempt, and
        nothing else of a shared job."""
        release = workflow(RELEASE)['jobs']
        changed = ['{}: {}'.format(job_id, each.get('name')) for job_id in SHARED for each in release[job_id]['steps']
                   if renamed(each) != each]
        self.assertEqual(changed, ['conda-build: Upload the conda package', 'conda-test: Download the conda package',
                                   "conda-test: Pick the latest attempt's package"])
        for job_id in SHARED:
            with self.subTest(job=job_id):
                rest = {key: value for key, value in release[job_id].items() if key != 'steps'}
                self.assertEqual(renamed(rest), rest)
        upload = step(workflow(NAME)['jobs']['conda-build'], 'Upload the conda package')
        self.assertEqual(upload['with']['name'], ARTIFACT[1] + '${{ github.run_attempt }}')

    def test_no_job_or_step_has_an_if(self):
        """:func:`shared` copies an ``if:`` whole, so the same one in both passes the comparison.

        In the dry run, on every dispatch and pull request, one on a job could skip it and each job needing it, and
        one on a step could skip a step the release runs, while the run shows green. :data:`RETRY` skips nothing a
        green run needs, and :data:`FLOOR_GATED` only a leg below the tree's floor, by name.

        """
        for name in (RELEASE, NAME):
            jobs = workflow(name)['jobs']
            with self.subTest(workflow=name):
                found = [job_id for job_id in SHARED if 'if' in jobs[job_id] and (name, job_id) != (RELEASE, FILTERED)]
                found += ['{}: {}'.format(job_id, each.get('name') or each.get('uses')) for job_id in SHARED
                          for each in jobs[job_id].get('steps') or []
                          if 'if' in each and (each.get('name'), each['if']) != RETRY
                          and (job_id, each['if']) != ('conda-test', FLOOR_GATED.get(each.get('name')))]
                self.assertEqual(found, [])
                gated = {each.get('name'): each.get('if') for each in jobs['conda-test']['steps']
                         if each.get('name') in FLOOR_GATED}
                self.assertEqual(gated, FLOOR_GATED)

    def test_the_one_job_if_left_out_holds_on_the_dry_runs_events(self):
        """Create Release's ``python-versions`` skips a ``workflow_run`` that releases nothing, holds on each event
        the dry run runs on of its own, and precedes Create Release's call, through jobs calling no status-check
        function, so leaving it out drops nothing the dry run would skip."""
        release = workflow(RELEASE)['jobs']
        condition = release[FILTERED]['if']
        self.assertIn('workflow_run', condition)
        self.assertEqual(set(workflow(NAME)['on']), set(DRY_EVENTS) | {CALLED})
        for event in DRY_EVENTS:
            with self.subTest(event=event):
                self.assertTrue(workflows.holds(condition, {'github': {'event_name': event, 'sha': 'f' * 40,
                                                                       'event': {}}}))
        path = workflows.closure(release, CALLER)
        self.assertIn(FILTERED, path)
        for job_id in sorted((path | {CALLER}) - {FILTERED}):
            with self.subTest(job=job_id):
                self.assertIsNone(workflows.STATUS_CHECK.search(str(release[job_id].get('if', ''))))

    def test_only_the_tag_checks_outputs_are_left_out(self):
        """``version_check``'s ``LOREM_TAG_EXISTS`` comes from its tag check, which the dry run drops."""
        release = workflow(RELEASE)['jobs']['version_check']
        self.assertEqual(set(release['outputs']) - set(shared(release, 'version_check')['outputs']),
                         {'LOREM_TAG_EXISTS'})


class TestItPublishesNothing(unittest.TestCase):

    def setUp(self):
        workflow(NAME)  # skips the test, not each subtest, without .github/

    def test_no_job_or_step_publishes(self):
        spec = workflow(NAME)
        self.assertEqual(spec['permissions'], {})
        self.assertEqual(exposed(spec), [])

    def test_the_scan_finds_each_of_create_releases_publishers(self):
        found = exposed(workflow(RELEASE))
        for publisher in PUBLISHERS:
            with self.subTest(publisher=publisher):
                self.assertIn(publisher, found)

    def test_a_command_opening_a_later_line_of_a_run_is_caught(self):
        name = 'Build the conda package'
        for command in ('gh release upload v1 lorem.tar.bz2', 'git push origin v1', 'git tag v1'):
            with self.subTest(command=command):
                spec = workflow(NAME)
                step(spec['jobs']['conda-build'], name)['run'] += '\n' + command
                self.assertEqual(exposed(spec), ['conda-build: ' + name])

    def test_each_read_opening_a_later_line_is_caught(self):
        """Each form of :data:`workflows.READ`, on the line after its expression's ``${{``."""
        name = 'Build the conda package'
        flagged = {'workflow': 'workflow', 'job': 'conda-build', 'step': 'conda-build: ' + name}
        for where, value, _ in workflows.FORMS:
            with self.subTest(where=where, value=value):
                self.assertTrue(value.startswith('${{ '), value)
                spec = workflow(NAME)
                job = spec['jobs']['conda-build']
                target = {'workflow': spec, 'job': job, 'step': step(job, name)}[where]
                target.setdefault('env', {})['LEAKED'] = '${{\n' + strip_prefix(value, '${{ ')
                self.assertEqual(exposed(spec), [flagged[where]])

    def test_a_read_outside_a_step_or_not_by_name_is_caught(self):
        """Create Release reads each secret by name in a step, so these have no publisher there to find."""
        name = 'Build the conda package'
        for where, env, flagged in (
                ('workflow', {'TOKEN': '${{ secrets.ANACONDA_TOKEN }}'}, 'workflow'),
                ('job', {'TOKEN': '${{ secrets.ANACONDA_TOKEN }}'}, 'conda-build'),
                ('job', {'CONTEXT': '${{ github }}'}, 'conda-build'),
                ('step', {'TOKEN': "${{ secrets['ANACONDA_TOKEN'] }}"}, 'conda-build: ' + name),
                ('step', {'TOKEN': "${{ github['token'] }}"}, 'conda-build: ' + name),
                ('step', {'CONTEXT': '${{ toJSON(github) }}'}, 'conda-build: ' + name),
                ('step', {'CONTEXT': '${{ toJSON(secrets) }}'}, 'conda-build: ' + name)):
            with self.subTest(where=where, env=env):
                spec = workflow(NAME)
                job = spec['jobs']['conda-build']
                target = {'workflow': spec, 'job': job, 'step': step(job, name)}[where]
                target.setdefault('env', {}).update(env)
                self.assertEqual(exposed(spec), [flagged])
        spec = workflow(NAME)
        spec['jobs']['conda-build']['secrets'] = 'inherit'
        self.assertEqual(exposed(spec), ['conda-build'])

    def test_a_scope_or_an_environment_is_caught(self):
        for change in ({'permissions': {'contents': 'write'}},
                       {'permissions': {'contents': 'read', 'id-token': 'write'}},
                       {'environment': 'anaconda'}):
            with self.subTest(change=change):
                spec = workflow(NAME)
                spec['jobs']['conda-test'].update(change)
                self.assertEqual(exposed(spec), ['conda-test'])

    def test_a_read_in_a_bare_if_is_caught(self):
        """An ``if:`` without ``${{ }}`` is an expression too, so a bare ``github`` there reads the context whole."""
        name = 'Build the conda package'
        for where, key, value, flagged in (
                ('job', 'if', 'github || false', ['conda-build']),
                ('step', 'if', "github && github.event_name == 'workflow_dispatch'", ['conda-build: ' + name]),
                ('step', 'if', "github.event_name == 'workflow_dispatch'", []),
                ('step', 'name', 'github || false', [])):
            with self.subTest(where=where, key=key, value=value):
                spec = workflow(NAME)
                job = spec['jobs']['conda-build']
                target = {'job': job, 'step': step(job, name)}[where]
                target[key] = value
                self.assertEqual(exposed(spec), flagged)
                self.assertEqual(workflows.job_reads(spec, 'conda-build'), {'github'} if flagged else set())

    def test_github_in_a_string_or_in_another_name_is_no_read(self):
        """Negative controls for :data:`workflows.READ`: ``github`` in a string, as another context's key, or within
        a longer name refers to no context; ``github`` after ``}}`` is past the expression, and ``github .sha`` and
        ``github ['sha']`` read one key across spaces."""
        name = 'Build the conda package'
        for value in ("${{ github.event_name == 'github' }}", '${{ steps.github.outputs.x }}', '${{ inputs.github }}',
                      '${{ inputs.my-github }}', '${{ inputs.my_github }}', '${{ github-x }}', '${{ githubx }}',
                      '${{ github_x }}', '${{ inputs.x }} github', '${{ github .sha }}', "${{ github ['sha'] }}"):
            with self.subTest(value=value):
                spec = workflow(NAME)
                step(spec['jobs']['conda-build'], name).setdefault('env', {})['NOT_A_READ'] = value
                self.assertEqual(exposed(spec), [])
                self.assertEqual(workflows.job_reads(spec, 'conda-build'), set())

    def test_its_one_upload_is_the_artifact_conda_test_installs(self):
        spec = workflow(NAME)
        uploads = [(job_id, each) for job_id, job in spec['jobs'].items() for each in job['steps']
                   if re.search('upload', repr(each), re.IGNORECASE)]
        self.assertEqual([(job_id, each['name']) for job_id, each in uploads],
                         [('conda-build', 'Upload the conda package')])
        self.assertTrue(workflows.pinned(uploads[0][1]['uses'], 'actions/upload-artifact'))


class TestWhenItRuns(unittest.TestCase):

    def test_a_call_a_dispatch_or_a_pull_request_into_any_branch(self):
        """No input, as a dispatch only builds and Create Release's call passes nothing, and no branch filter, so a
        stacked pull request runs it too."""
        on = workflow(NAME)['on']
        self.assertEqual(set(on), {'pull_request', 'workflow_dispatch', CALLED})
        self.assertIsNone(on['workflow_dispatch'])
        self.assertIsNone(on[CALLED])
        self.assertEqual(list(on['pull_request']), ['paths'])
        caller = workflow(RELEASE)['jobs'][CALLER]
        self.assertEqual(caller['uses'], './.github/workflows/' + NAME)
        self.assertFalse({'with', 'secrets'} & set(caller))

    def test_the_filter_names_every_file_the_jobs_read(self):
        spec = workflow(NAME)
        self.assertEqual(unfiltered(spec, spec['on']['pull_request']['paths']), [])

    def test_the_scan_finds_the_files_the_jobs_read(self):
        self.assertLessEqual({'.github/python-versions.toml', 'LICENSE', RECIPE, 'lorem/__init__.py',
                              'util/_actions.py', 'util/bump_version.py', 'util/python_versions.py',
                              'util/release_conda.py'},
                             read(workflow(NAME)))

    def test_a_file_left_out_of_the_filter_is_caught(self):
        spec = workflow(NAME)
        entries = spec['on']['pull_request']['paths']
        for entry, missing in (('util/_actions.py', ['util/_actions.py']), ('conda/**', [RECIPE]),
                               ('LICENSE', ['LICENSE']), ('pyproject.toml', ['pyproject.toml']),
                               ('lorem/*.py', sorted(path for path in read(spec) if path.startswith('lorem/')))):
            with self.subTest(dropped=entry):
                self.assertEqual(unfiltered(spec, [kept for kept in entries if kept != entry]), missing)

    def test_each_entry_names_what_exists_and_passes_over_the_rest(self):
        entries = workflow(NAME)['on']['pull_request']['paths']
        self.assertEqual(entries, sorted(entries))
        for entry in entries:
            with self.subTest(entry=entry):
                self.assertRegex(entry, '^{}$'.format(ENTRY.pattern))
                if '*' in entry and not entry.endswith('/**'):
                    self.assertTrue(glob.glob(os.path.join(ROOT, entry)), entry)
                    continue
                target = os.path.join(ROOT, entry[:-3] if entry.endswith('/**') else entry)
                self.assertTrue(os.path.isdir(target) if entry.endswith('/**') else os.path.isfile(target), entry)
        for path in PASSED_OVER:
            with self.subTest(path=path):
                self.assertTrue(os.path.isfile(os.path.join(ROOT, path)), path)
                self.assertFalse(matched(path, entries))

    def test_a_pull_requests_runs_supersede_each_other_and_a_dispatchs_never(self):
        """GitHub drops a pending run when a newer one joins its group, so a dispatch keys on its run."""
        self.assertEqual(workflow(NAME)['concurrency'], {
            'group': "conda-dry-run-${{ github.event_name == 'pull_request' && github.ref || github.run_id }}",
            'cancel-in-progress': "${{ github.event_name == 'pull_request' }}",
        })

    def test_a_call_keys_on_create_releases_run_outside_its_group(self):
        """Called, the group reads Create Release's context, which holds no ``pull_request``: it keys on that run's
        id and never cancels, and it is never Create Release's own group, where it would wait behind its caller."""
        dry, release = workflow(NAME), workflow(RELEASE)
        self.assertNotIn('pull_request', release['on'])
        for contexts in ({}, {'event_name': 'workflow_dispatch', 'ref': 'refs/heads/main'},
                         {'event_name': 'workflow_dispatch', 'ref': 'refs/heads/develop'},
                         {'event_name': 'workflow_run', 'ref': 'refs/heads/main'}):
            with self.subTest(**contexts):
                context = workflows.context(run_id='104', **contexts)
                self.assertEqual(group(dry, context), 'conda-dry-run-104')
                self.assertNotEqual(group(dry, context), group(release, context))
                self.assertFalse(workflows.holds(dry['concurrency']['cancel-in-progress'], context))


if __name__ == '__main__':
    unittest.main()
