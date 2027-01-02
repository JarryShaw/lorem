# -*- coding: utf-8 -*-
"""The :file:`util/release_*.py` scripts (#138), run as Create Release's steps run them.

* :class:`TestReleaseTags` runs each command of ``release_tags.py`` in a clone of a scratch bare repository,
  standing in for ``origin``, ``check`` on a dispatch and a ``workflow_run`` too, and ``previous`` over the real
  repository's tags.
* :class:`TestTheVersionOrder` holds ``release_tags.py``'s :pep:`440` order to :mod:`packaging`'s.
* :class:`TestReleaseUpload` runs ``release_upload.py`` against a stand-in ``gh``, and its ``--jq`` filter with
  ``jq`` over a release's assets.
* :class:`TestReleaseConda` reads stand-in Anaconda replies, retried through a stand-in opener as
  ``curl --retry 3`` retries, within the ``conda`` job's cap, runs ``build`` against a stand-in ``conda``, and
  ``downloaded`` over a scratch download.
* :class:`TestReleaseStatus` runs ``release_status.py`` over the shapes a run can end in, a refused dispatch, the
  release App's tag push, a ``workflow_run`` whose version is tagged already and a conda dry run that did not
  complete included.
* :class:`TestTheStandIns` checks what :meth:`Scratch.stub` writes on Windows, simulated (#171).

Each repository sets git's automatic maintenance off in its own config. The workflow's side of each step is
:mod:`tests.project.test_ci_release`'s.

"""

#: Test tier (#172): drives the util/release_*.py scripts, which run on one interpreter.
__tier__ = 'LATEST'

import contextlib
import glob
import http.client
import importlib.util
import io
import json
import os
import runpy
import shutil
import struct
import subprocess
import sys
import sysconfig
import tempfile
import threading
import time
import unittest
import zipfile
from unittest import mock

from tests.project import test_ci_release as workflows

try:
    from packaging.version import Version
except ImportError:  # the test legs install nothing
    Version = None

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UTIL = os.path.join(ROOT, 'util')
#: git's automatic maintenance off, in every repository, and receive-pack's in the bare one.
MAINTENANCE = {'maintenance.auto': 'false', 'maintenance.autoDetach': 'false', 'gc.auto': '0',
               'gc.autoDetach': 'false'}
BARE = dict(MAINTENANCE, **{'receive.autogc': 'false'})
LOADED = {}


def script(name):
    """:file:`util/<name>.py`, which is a script and not a package, with :file:`util/` on :data:`sys.path`."""
    if name not in LOADED:
        spec = importlib.util.spec_from_file_location(name, os.path.join(UTIL, name + '.py'))
        module = importlib.util.module_from_spec(spec)
        sys.path.insert(0, UTIL)
        try:
            spec.loader.exec_module(module)
        finally:
            sys.path.remove(UTIL)
        LOADED[name] = module
    return LOADED[name]


def outputs(path):
    """The ``name=value`` and ``name<<EOF`` outputs in the ``$GITHUB_OUTPUT`` file at ``path``."""
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as file:
        lines = iter(file.read().splitlines())
    found = {}
    for line in lines:
        name, sep, value = line.partition('=')
        if not sep:
            name, _, delimiter = line.partition('<<')
            value = '\n'.join(iter(lambda: next(lines), delimiter))
        found[name] = value
    return found


def remove(path):
    if os.path.exists(path):
        os.remove(path)


#: Where pip's wheel holds distlib's launchers.
DISTLIB = 'pip/_vendor/distlib/'
LAUNCHERS = {}


def launcher_name(pointer, platform):
    """The console launcher distlib's ``ScriptMaker`` puts before a script on Windows, for ``pointer``-byte pointers
    on the :func:`sysconfig.get_platform` platform ``platform``."""
    return 't{}{}.exe'.format(64 if pointer == 8 else 32, '-arm' if platform == 'win-arm64' else '')


#: This interpreter's launcher, named before a test simulates Windows, which :func:`sysconfig.get_platform` reads.
LAUNCHER = launcher_name(struct.calcsize('P'), sysconfig.get_platform())


def launcher(name=LAUNCHER):
    """The launcher ``name``, this interpreter's by default, from the pip wheel :mod:`ensurepip` bundles.

    Without it the stand-ins cannot run on Windows, so there it fails the test; elsewhere it skips it.

    """
    if name not in LAUNCHERS:
        spec = importlib.util.find_spec('ensurepip')
        wheels = glob.glob(os.path.join(spec.submodule_search_locations[0], '_bundled', 'pip-*.whl')) if spec else []
        for wheel in sorted(wheels):
            with zipfile.ZipFile(wheel) as archive:
                if DISTLIB + name in archive.namelist():
                    LAUNCHERS[name] = archive.read(DISTLIB + name)
        if name not in LAUNCHERS:
            message = 'no pip wheel bundled with ensurepip holds distlib/' + name
            raise (AssertionError if sys.platform == 'win32' else unittest.SkipTest)(message)
    return LAUNCHERS[name]


def shebang(executable):
    """The shebang line naming ``executable``, quoted where it holds a space, as distlib writes it on Windows."""
    return '#!{}\n'.format('"{}"'.format(executable) if ' ' in executable else executable).encode('utf-8')


class Scratch(unittest.TestCase):
    """A scratch directory, and an environment isolated from the caller's git and ``PATH`` extras."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='lorem-138-')
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.bin = os.path.join(self.root, 'bin')
        os.mkdir(self.bin)
        home = os.path.join(self.root, 'home')
        os.mkdir(home)
        self.output = os.path.join(self.root, 'output')
        # Coverage's own variables pass through, so a coverage run follows the scripts.
        self.env = {key: value for key, value in os.environ.items() if key.startswith('COVERAGE_')}
        self.env.update({'PATH': os.pathsep.join((self.bin, os.environ.get('PATH', ''))), 'HOME': home,
                         'XDG_CONFIG_HOME': os.path.join(home, '.config'), 'GIT_CONFIG_NOSYSTEM': '1', 'LC_ALL': 'C',
                         'GITHUB_OUTPUT': self.output, 'GITHUB_REPOSITORY': 'JarryShaw/lorem'})

    def command(self, name):
        """Where :meth:`stub` puts the command ``name``: ``name.exe`` on Windows, as ``CreateProcess`` runs a bare
        ``name`` as that alone (#171)."""
        return os.path.join(self.bin, name + '.exe' if os.name == 'nt' else name)

    def stub(self, name, source):
        """Put ``source``, a Python program this interpreter runs, first on ``PATH`` as the command ``name``.

        Off Windows it is a script with a shebang. On Windows it is a ``.exe`` as pip writes a console script there:
        :func:`launcher`, the shebang, then a zip archive holding ``source`` as ``__main__.py``, which the launcher
        runs as ``python name.exe args``.

        """
        path = self.command(name)
        if os.name != 'nt':
            with open(path, 'w', encoding='utf-8') as file:
                file.write('#!{}\n{}'.format(sys.executable, source))
            os.chmod(path, 0o755)
            return
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, 'w') as zipped:
            zipped.writestr('__main__.py', source)
        with open(path, 'wb') as file:
            file.write(launcher() + shebang(sys.executable) + archive.getvalue())

    def script(self, name, *args, cwd=None, **env):
        """Run ``python util/<name>.py args`` as a step runs it, ``env`` on top of :attr:`env`."""
        environ = dict(self.env)
        environ.update(env)
        return subprocess.run([sys.executable, '-B', os.path.join(UTIL, name + '.py')] + list(args),
                              cwd=cwd or self.root, env=environ, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, timeout=120)


#: The variables ``version_check``'s and ``github``'s checks pass on a dispatch on ``main``.
DISPATCH = {'LOREM_EVENT_NAME': 'workflow_dispatch', 'LOREM_REF': 'refs/heads/main'}
#: The variables ``github``'s check passes on a ``workflow_run``, and ``version_check``'s, which outputs whether the
#: version is tagged.
RUN = {'LOREM_EVENT_NAME': 'workflow_run', 'LOREM_REF': 'refs/heads/main'}
FIRST = dict(RUN, LOREM_SKIP_TAGGED='true')
#: release_tags.py's ``::error`` for a ``{tag}`` that names ``{tagged}``, not the run's commit ``{run}``.
ELSEWHERE = ("::error title={tag} is not this run's commit::{tag} resolves to '{tagged}', not {run}, the commit this "
             "run was created for. Every file of a release comes from its tag's commit, so this run publishes nothing "
             'under it; release from the run that tag started.')


#: ``origin``'s ``v*`` tags when v2.0.0rc1 was released, which the base of its notes is chosen from (#241).
RELEASED = ('v0.1.0', 'v0.1.2', 'v1.0.0', 'v1.0.3.post1', 'v1.1.0', 'v1.1.1', 'v1.1.2', 'v1.2.0', 'v1.3.0',
            'v1.3.0.post1', 'v1.3.0.post2', 'v1.3.0.post3', 'v1.3.0rc1', 'v1.4.0', 'v1.4.0a1', 'v2.0.0rc1')
#: The base of each version's notes over :data:`RELEASED`: the newest final release below it, or none.
BASES = {'2.0.0rc1': 'v1.4.0', '2.0.0rc2': 'v1.4.0', '2.0.0': 'v1.4.0', '2.0.0.post1': 'v1.4.0', '1.4.1': 'v1.4.0',
         '1.4.0a1': 'v1.3.0', '1.4.0': 'v1.3.0', '1.3.0.post4': 'v1.3.0', '0.1.0': '', '0.0.1': ''}
#: release_tags.py's ``::notice`` where no final release is below ``{version}``.
UNBASED = ('::notice title=No previous final release::No v* tag on origin is a final release below {version}, so '
           'GitHub picks the base of the release notes.')


@unittest.skipIf(shutil.which('git') is None, 'git not found on PATH')
class TestReleaseTags(Scratch):
    """``check`` and ``conda`` in a clone, against a bare ``origin``."""

    def setUp(self):
        super().setUp()
        for name, value in [('user.name', 'lorem'), ('user.email', 'jarryshaw@icloud.com')] + list(MAINTENANCE.items()):
            self.git('config', '--global', name, value, cwd=self.root)
        self.origin, self.clone = os.path.join(self.root, 'origin.git'), os.path.join(self.root, 'clone')
        self.git('init', '-q', '--bare', self.origin, cwd=self.root)
        for name, value in BARE.items():
            self.git('config', name, value, cwd=self.origin)
        self.git('clone', '-q', self.origin, self.clone, cwd=self.root)
        for name, value in MAINTENANCE.items():
            self.git('config', name, value)
        self.git('commit', '-q', '--allow-empty', '-m', 'one')
        self.first = self.git('rev-parse', 'HEAD')
        self.git('commit', '-q', '--allow-empty', '-m', 'two')
        self.run_sha = self.git('rev-parse', 'HEAD')
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/main')

    def git(self, *args, cwd=None):
        result = subprocess.run(['git'] + list(args), cwd=cwd or self.clone, env=self.env, check=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=60)
        return result.stdout.strip()

    def tag_origin(self, tag, commit):
        """Tag ``commit`` on ``origin`` alone, as a tag pushed from elsewhere."""
        self.git('tag', '-m', tag, tag, commit, cwd=self.origin)

    def remote_refs(self):
        lines = self.git('for-each-ref', '--format=%(refname) %(objecttype) %(*objectname)%(objectname)',
                         cwd=self.origin).splitlines()
        return {ref: rest for ref, _, rest in (line.partition(' ') for line in lines)}

    def tags(self, command, **env):
        return self.script('release_tags', command, cwd=self.clone, LOREM_RUN_SHA=self.run_sha, **env)

    def test_the_maintenance_is_off_in_each_repository(self):
        for path in (self.origin, self.clone):
            for name, value in (BARE if path == self.origin else MAINTENANCE).items():
                with self.subTest(repository=os.path.basename(path), key=name):
                    self.assertEqual(self.git('config', '--local', name, cwd=path), value)

    def test_check_passes_where_every_tag_names_the_run_commit(self):
        self.tag_origin('v1.0.0', self.run_sha)
        self.tag_origin('conda-1.0.0+0', self.run_sha)
        result = self.tags('check', LOREM_TAGS='v1.0.0 conda-1.0.0+0')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.splitlines(),
                         ['v1.0.0 -> ' + self.run_sha, 'conda-1.0.0+0 -> ' + self.run_sha])

    def test_check_refuses_a_tag_elsewhere_or_missing(self):
        self.tag_origin('v1.0.0', self.run_sha)
        self.tag_origin('v1.0.1', self.first)
        for tags, refused, resolved in (('v1.0.1', 'v1.0.1', self.first), ('v1.0.0 v1.0.2', 'v1.0.2', 'no commit')):
            with self.subTest(tags=tags):
                result = self.tags('check', LOREM_TAGS=tags)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout.splitlines()[-1],
                                 ELSEWHERE.format(tag=refused, tagged=resolved, run=self.run_sha))

    def test_check_follows_a_tag_moved_on_origin(self):
        """A local tag that ``origin`` has since moved is fetched over, as a moved release tag is."""
        self.git('tag', 'v1.0.0', self.run_sha)
        self.tag_origin('v1.0.0', self.first)
        result = self.tags('check', LOREM_TAGS='v1.0.0')
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("resolves to '{}'".format(self.first), result.stdout)

    def test_a_dispatch_on_main_passes_a_tag_not_created_yet(self):
        """``github`` creates it at the run's commit; one there already passes as on a tag push."""
        self.tag_origin('v1.0.0', self.run_sha)
        result = self.tags('check', LOREM_TAGS='v1.0.0 v1.0.1', **DISPATCH)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.splitlines(), [
            'v1.0.0 -> ' + self.run_sha,
            '::notice title=v1.0.1 is not tagged yet::v1.0.1 does not exist yet, so github creates it at '
            '{} once the release is approved.'.format(self.run_sha)])
        self.assertNotIn('refs/tags/v1.0.1', self.remote_refs())

    def test_a_dispatch_still_refuses_a_tag_elsewhere(self):
        self.tag_origin('v1.0.1', self.first)
        result = self.tags('check', LOREM_TAGS='v1.0.1', **DISPATCH)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("::error title=v1.0.1 is not this run's commit::v1.0.1 resolves to '{}'".format(self.first),
                      result.stdout)

    def test_a_tag_push_and_a_check_with_no_event_need_the_tag(self):
        """A tag push, and the checks after ``github``, which pass no event, need the tag."""
        for env in ({}, {'LOREM_EVENT_NAME': 'push', 'LOREM_REF': 'refs/tags/v1.0.0'}):
            with self.subTest(env=env):
                result = self.tags('check', LOREM_TAGS='v1.0.1', **env)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("resolves to 'no commit'", result.stdout)

    def test_a_dispatch_off_main_is_refused_before_any_tag_is_read(self):
        self.tag_origin('v1.0.0', self.run_sha)
        for ref in ('refs/heads/develop', 'refs/tags/v1.0.0', 'refs/heads/main2'):
            with self.subTest(ref=ref):
                result = self.tags('check', LOREM_TAGS='v1.0.0', LOREM_EVENT_NAME='workflow_dispatch', LOREM_REF=ref)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertEqual(result.stdout.splitlines(), [
                    '::error title=Create Release dispatched off main::This run was dispatched on {}, and a '
                    'dispatch creates its release tag, which Create Release does on refs/heads/main alone, so this '
                    'run releases nothing. Dispatch it on main, or push the v<version> tag.'.format(ref)])

    def test_a_workflow_run_tagged_at_any_commit_releases_nothing(self):
        """``version_check``'s check outputs ``LOREM_TAG_EXISTS=true`` and passes, for a tag here or at another
        commit, annotated or not, as a push after a release that leaves ``__version__`` alone reads the released
        version. On a dispatch or a tag push the flag changes nothing: a tag elsewhere is refused, and no output is
        written."""
        for commit, message in ((self.run_sha, ('-m', 'v1.0.0')), (self.first, ('-m', 'v1.0.0')), (self.first, ())):
            with self.subTest(commit=commit, annotated=bool(message)):
                self.git(*(('tag', '-f') + message + ('v1.0.0', commit)), cwd=self.origin)
                remove(self.output)
                result = self.tags('check', LOREM_TAGS='v1.0.0', **FIRST)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(outputs(self.output), {'LOREM_TAG_EXISTS': 'true'})
                self.assertEqual(result.stdout.splitlines(), [
                    '::notice title=v1.0.0 is released already::v1.0.0 already names {}, so that release is '
                    'done and this run releases nothing: the gate, the conda dry run and every publisher '
                    'skip.'.format(commit)])
        os.remove(self.output)
        for env in (DISPATCH, {'LOREM_EVENT_NAME': 'push', 'LOREM_REF': 'refs/tags/v1.0.0'}):
            with self.subTest(env=env):
                result = self.tags('check', LOREM_TAGS='v1.0.0', LOREM_SKIP_TAGGED='true', **env)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("v1.0.0 resolves to '{}'".format(self.first), result.stdout)
                self.assertFalse(os.path.exists(self.output))

    def test_a_workflow_run_untagged_outputs_false_and_passes(self):
        """``github`` creates the tag, as on a dispatch. A tag whose name merely ends in it is another tag."""
        self.tag_origin('x/refs/tags/v1.0.1', self.first)
        result = self.tags('check', LOREM_TAGS='v1.0.1', **FIRST)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(outputs(self.output), {'LOREM_TAG_EXISTS': 'false'})
        self.assertEqual(result.stdout.splitlines(), [
            '::notice title=v1.0.1 is not tagged yet::v1.0.1 does not exist yet, so github creates it at '
            '{} once the release is approved.'.format(self.run_sha)])
        self.assertNotIn('refs/tags/v1.0.1', self.remote_refs())

    def test_a_workflow_run_reads_each_tag_it_is_given(self):
        """A tag that exists, at any commit, outputs ``LOREM_TAG_EXISTS=true`` before or after one that does not."""
        self.tag_origin('v1.0.0', self.first)
        for tags in ('v1.0.1 v1.0.0', 'v1.0.0 v1.0.1'):
            with self.subTest(tags=tags):
                remove(self.output)
                result = self.tags('check', LOREM_TAGS=tags, **FIRST)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(outputs(self.output), {'LOREM_TAG_EXISTS': 'true'})

    def test_a_workflow_run_names_the_first_released_tag(self):
        """With both tags it is given released, each at its own commit, the notice names the first and its commit."""
        self.tag_origin('v1.0.0', self.first)
        self.tag_origin('v1.0.1', self.run_sha)
        result = self.tags('check', LOREM_TAGS='v1.0.0 v1.0.1', **FIRST)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(outputs(self.output), {'LOREM_TAG_EXISTS': 'true'})
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), 1, result.stdout)
        self.assertTrue(lines[0].startswith('::notice title=v1.0.0 is released already::v1.0.0 already names '
                                            '{}, '.format(self.first)), result.stdout)

    def test_a_workflow_run_that_cannot_read_origin_fails_and_outputs_nothing(self):
        """A tag it cannot see may exist, so a failed read is never taken for an untagged version, which would ask
        for the approval of a release that is done."""
        self.tag_origin('v1.0.0', self.run_sha)
        self.git('remote', 'set-url', 'origin', os.path.join(self.root, 'gone.git'))
        result = self.tags('check', LOREM_TAGS='v1.0.0', **FIRST)
        self.assertEqual(result.returncode, 128, result.stdout + result.stderr)
        self.assertFalse(os.path.exists(self.output))
        self.assertEqual(result.stdout.splitlines(), [
            '::error title=v1.0.0 could not be read::git ls-remote could not read v1.0.0 on origin, status 128, so '
            'whether that version is released already is unknown and this run releases nothing. Re-run it once '
            'origin answers.'])

    def test_githubs_check_on_a_workflow_run_keeps_a_dispatchs_rules(self):
        """Without ``LOREM_SKIP_TAGGED``, a tag missing passes, one here passes and one elsewhere is refused, and no
        output is written."""
        self.tag_origin('v1.0.0', self.run_sha)
        self.tag_origin('v1.0.2', self.first)
        for tags, status in (('v1.0.0', 0), ('v1.0.1', 0), ('v1.0.2', 1)):
            with self.subTest(tags=tags):
                result = self.tags('check', LOREM_TAGS=tags, **RUN)
                self.assertEqual(result.returncode, status, result.stdout + result.stderr)
                self.assertFalse(os.path.exists(self.output))
        self.assertIn("::error title=v1.0.2 is not this run's commit::v1.0.2 resolves to '{}'".format(self.first),
                      result.stdout)

    def test_an_unresolvable_run_sha_ends_with_gits_status(self):
        for command in ('check', 'conda'):
            with self.subTest(command=command):
                result = self.script('release_tags', command, cwd=self.clone, LOREM_RUN_SHA='f' * 40,
                                     LOREM_TAGS='v1.0.0', LOREM_VERSION='1.0.0')
                self.assertEqual(result.returncode, 128, result.stderr)

    def test_a_missing_git_is_status_127(self):
        result = self.tags('check', LOREM_TAGS='v1.0.0', PATH=self.bin)
        self.assertEqual((result.returncode, result.stderr), (127, 'git: command not found\n'))

    def test_conda_ends_with_a_refused_pushs_status(self):
        self.tag_origin('v1.0.0', self.run_sha)
        hook = os.path.join(self.origin, 'hooks', 'pre-receive')
        with open(hook, 'w', encoding='utf-8') as file:
            file.write('#!/bin/sh\nexit 1\n')
        os.chmod(hook, 0o755)
        before = self.remote_refs()
        result = self.tags('conda', LOREM_VERSION='1.0.0')
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertNotIn('conda-1.0.0+0 ->', result.stdout)
        self.assertEqual(self.remote_refs(), before)

    def test_conda_tags_the_run_commit_and_pushes_no_branch(self):
        self.tag_origin('v1.0.0', self.run_sha)
        before = self.remote_refs()
        result = self.tags('conda', LOREM_VERSION='1.0.0')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.splitlines()[-1], 'conda-1.0.0+0 -> ' + self.run_sha)
        after = self.remote_refs()
        self.assertEqual(set(after) - set(before), {'refs/tags/conda-1.0.0+0'})
        self.assertEqual({ref: after[ref] for ref in before}, before)
        self.assertEqual(after['refs/tags/conda-1.0.0+0'].split(' ')[0], 'tag')
        self.assertEqual(self.git('rev-parse', 'conda-1.0.0+0^{commit}', cwd=self.origin), self.run_sha)

    def test_conda_leaves_a_re_runs_tag_alone(self):
        self.tag_origin('v1.0.0', self.run_sha)
        self.tag_origin('conda-1.0.0+0', self.run_sha)
        before = self.remote_refs()
        result = self.tags('conda', LOREM_VERSION='1.0.0')
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(result.stdout.splitlines()[-1], '::notice title=conda-1.0.0+0 already tagged::conda-1.0.0+0 '
                                                         'already names {}; nothing to tag.'.format(self.run_sha))
        self.assertEqual(self.remote_refs(), before)

    def test_conda_never_moves_a_tag_or_tags_another_release(self):
        moved = ("::error title=conda-1.0.0+0 is not this run's commit::conda-1.0.0+0 already names {tagged}, not "
                 '{run}. A pushed tag is never moved.')
        for tagged, error in (({'v1.0.0': 'first'}, ELSEWHERE), ({'v1.0.0': 'run', 'conda-1.0.0+0': 'first'}, moved)):
            with self.subTest(tagged=tagged):
                self.setUp()
                for tag, which in tagged.items():
                    self.tag_origin(tag, self.first if which == 'first' else self.run_sha)
                before = self.remote_refs()
                result = self.tags('conda', LOREM_VERSION='1.0.0')
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertEqual(result.stdout.splitlines()[-1],
                                 error.format(tag='v1.0.0', tagged=self.first, run=self.run_sha))
                self.assertEqual(self.remote_refs(), before)

    def test_conda_pushes_its_tag_alone_and_unforced(self):
        """The push adds the tag alone and moves no ref, even a tag the checks before it missed.

        The run commit is ahead of ``origin``'s ``main`` and reaches ``origin`` under its ``v*`` tag alone, so any
        branch refspec moves ``main`` or adds a branch. With ``origin`` hiding its ``conda-*`` tag from fetches, as
        a failed fetch leaves it unseen, the script pushes over it, and only ``--force`` moves it.

        """
        for hidden, status in ((False, 0), (True, 1)):
            with self.subTest(hidden=hidden):
                self.setUp()
                self.git('commit', '-q', '--allow-empty', '-m', 'three')
                self.run_sha = self.git('rev-parse', 'HEAD')
                self.git('tag', '-m', 'v1.0.0', 'v1.0.0', self.run_sha)
                self.git('push', '-q', 'origin', 'refs/tags/v1.0.0')
                if hidden:
                    self.tag_origin('conda-1.0.0+0', self.first)
                    self.git('config', 'uploadpack.hideRefs', 'refs/tags/conda-1.0.0+0', cwd=self.origin)
                before = self.remote_refs()
                result = self.tags('conda', LOREM_VERSION='1.0.0')
                self.assertEqual(result.returncode, status, result.stdout + result.stderr)
                after = self.remote_refs()
                self.assertEqual({ref: after[ref] for ref in before}, before)
                self.assertEqual(set(after) - set(before), set() if hidden else {'refs/tags/conda-1.0.0+0'})

    def test_previous_is_the_newest_final_release_below_the_version(self):
        """Over ``origin``'s real tags, a pre-, post- or final release's notes start from the newest final release
        below it, and the oldest version's from none, which leaves the base to GitHub (#241)."""
        for tag in RELEASED:
            self.tag_origin(tag, self.first)
        for version, base in BASES.items():
            with self.subTest(version=version):
                remove(self.output)
                result = self.tags('previous', LOREM_VERSION=version)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(outputs(self.output), {'LOREM_PREVIOUS_TAG': base})
                self.assertEqual(result.stdout.splitlines(), ['v{} -> notes since {}'.format(version, base) if base
                                                              else UNBASED.format(version=version)])

    def test_previous_reads_only_a_v_tag_naming_a_version(self):
        """A tag whose name merely ends in one, or holds none, is another tag, and a dev release is no final one. A
        post-release's notes start from its own final release, tagged annotated or not (#241)."""
        self.tag_origin('v1.0.0', self.first)
        self.git('tag', 'v1.1.0', self.first, cwd=self.origin)
        for tag in ('x/v1.11.0', 'v1.11/1.0', 'vnext', 'v1.11.0.dev1', 'v1.9.0', 'v1.10.0'):
            self.tag_origin(tag, self.first)
        for version, base in (('2.0.0', 'v1.10.0'), ('1.1.0.post1', 'v1.1.0'), ('1.1.0', 'v1.0.0')):
            with self.subTest(version=version):
                remove(self.output)
                result = self.tags('previous', LOREM_VERSION=version)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(outputs(self.output), {'LOREM_PREVIOUS_TAG': base})

    def test_previous_fails_where_origin_or_the_version_cannot_be_read(self):
        """A base it cannot read is never taken for none, which would leave GitHub's wrong one (#241)."""
        self.tag_origin('v1.0.0', self.first)
        result = self.tags('previous', LOREM_VERSION='next')
        self.assertEqual((result.returncode, result.stdout.splitlines()), (1, [
            '::error title=next is no release version::next is no public version as PEP 440 spells one, so the '
            'release notes have no base and this run releases nothing.']))
        self.assertFalse(os.path.exists(self.output))
        self.git('remote', 'set-url', 'origin', os.path.join(self.root, 'gone.git'))
        result = self.tags('previous', LOREM_VERSION='1.0.1')
        self.assertEqual((result.returncode, result.stdout.splitlines()), (128, [
            '::error title=The release tags could not be read::git ls-remote could not read the v* tags on origin, '
            'status 128, so the base of the release notes is unknown and this run releases nothing. Re-run this '
            'job once origin answers.']), result.stderr)
        self.assertFalse(os.path.exists(self.output))


@unittest.skipIf(Version is None, 'comparing with packaging needs packaging')
class TestTheVersionOrder(unittest.TestCase):
    """``release_tags.order`` sorts versions and finds the final releases as :mod:`packaging` does, which
    ``github``'s ``python3`` lacks (#241)."""

    #: Release segments, normalised or not, and with an epoch.
    RELEASES = ('0', '0.1', '1', '1.0', '1.0.0', '1.0.1', '1.4.0', '2.0.0', '2.0.0.0', '10.0', '1!0.1', '1!1.0')
    #: What may follow one, in each spelling :pep:`440` reads.
    SUFFIXES = ('', 'a1', 'a', 'a0', 'alpha2', 'b1', 'beta1', 'c1', 'rc1', 'RC2', 'pre1', 'preview1', '-rc.3', '_b_2',
                '.post1', '.post', '.post0', 'post2', '-1', '_post_3', '.rev1', 'r1', '.dev1', '.dev', 'dev2',
                '-dev_3', 'rc1.post1', 'rc1.dev1', 'a1.post1.dev2', '.post1.dev1')

    def test_the_order_and_the_final_releases_are_packagings(self):
        order = script('release_tags').order
        versions = [release + suffix for release in self.RELEASES for suffix in self.SUFFIXES]
        versions += [tag[1:] for tag in RELEASED]
        parsed, keys = {}, {}
        for version in versions:
            with self.subTest(version=version):
                parsed[version] = Version(version)
                found = order(version)
                self.assertIsNotNone(found)
                keys[version] = found[0]
                self.assertEqual(found[1], not (parsed[version].is_prerelease or parsed[version].is_postrelease))
        self.assertEqual([(one, other) for one in versions for other in versions
                          if (keys[one] < keys[other]) != (parsed[one] < parsed[other])], [])

    def test_a_local_or_malformed_version_is_none(self):
        """A local version packaging reads, which no upload may carry, and strings no version spells."""
        order = script('release_tags').order
        for version in ('1.0+local', 'next', '', '1.0-', '1..0', '1.0a1a2', '1.0.dev1.post1'):
            with self.subTest(version=version):
                self.assertIsNone(order(version))


#: What ``release view`` writes for a release holding the source distribution and a partial upload, as
#: :data:`ASSETS` gives them.
VIEW = 'python_lorem-1.4.0.tar.gz\tuploaded\npartial.whl\tstarter\n'
#: The assets ``gh release view --json assets`` writes for that release, some fields left out.
ASSETS = {'assets': [
    {'apiUrl': 'https://api.github.com/repos/JarryShaw/lorem/releases/assets/1', 'contentType': 'application/gzip',
     'downloadCount': 3, 'label': 'Source distribution', 'name': 'python_lorem-1.4.0.tar.gz', 'size': 52034,
     'state': 'uploaded'},
    {'apiUrl': 'https://api.github.com/repos/JarryShaw/lorem/releases/assets/2', 'contentType': 'application/zip',
     'downloadCount': 0, 'label': '', 'name': 'partial.whl', 'size': 0, 'state': 'starter'},
]}
WHEEL = 'python_lorem-1.4.0-py3-none-any.whl'
#: A ``gh`` that logs its arguments, prints ``$GH_VIEW`` for ``release view``, and exits ``$GH_VIEW_STATUS`` or
#: ``$GH_UPLOAD_STATUS``. It prints bytes, keeping gh's LF line ends, which Windows' text ``sys.stdout`` writes as
#: CRLF (#171).
FAKE_GH = '''\
import os, sys
with open(os.environ['GH_LOG'], 'a') as log:
    log.write(' '.join(sys.argv[1:]) + '\\n')
if sys.argv[1:3] == ['release', 'view']:
    sys.stdout.buffer.write(os.environ.get('GH_VIEW', '').encode('utf-8'))
    sys.exit(int(os.environ.get('GH_VIEW_STATUS', '0')))
sys.exit(int(os.environ.get('GH_UPLOAD_STATUS', '0')))
'''


class TestReleaseUpload(Scratch):
    """``release_upload.py`` against a stand-in ``gh``."""

    def setUp(self):
        super().setUp()
        self.release_upload = script('release_upload')
        self.stub('gh', FAKE_GH)
        self.log = os.path.join(self.root, 'gh.log')
        os.mkdir(os.path.join(self.root, 'dist'))
        for name in (WHEEL, 'python_lorem-1.4.0.tar.gz', 'partial.whl'):
            with open(os.path.join(self.root, 'dist', name), 'w', encoding='utf-8') as file:
                file.write(name)

    def upload(self, assets, view='', **env):
        return self.script('release_upload', LOREM_RELEASE_TAG='v1.4.0', LOREM_ASSETS=assets, GH_LOG=self.log,
                           GH_VIEW=view, **env)

    def calls(self):
        with open(self.log, encoding='utf-8') as file:
            return file.read().splitlines()

    @unittest.skipIf(shutil.which('jq') is None, 'needs jq')
    def test_the_filter_reads_each_assets_name_and_state(self):
        """``ASSETS_JQ``, run with ``jq -r`` as gh runs a ``--jq``, over :data:`ASSETS`."""
        jq = [shutil.which('jq'), '-r', self.release_upload.ASSETS_JQ]
        done = subprocess.run(jq, input=json.dumps(ASSETS), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, check=True, timeout=30)
        self.assertEqual(done.stdout, VIEW)
        self.assertEqual(self.release_upload.states(done.stdout),
                         {'python_lorem-1.4.0.tar.gz': 'uploaded', 'partial.whl': 'starter'})

    def test_a_name_listed_twice_keeps_its_last_state(self):
        self.assertEqual(self.release_upload.states('a.whl\tstarter\na.whl\tuploaded\n'), {'a.whl': 'uploaded'})

    def test_the_view_keeps_gh_line_ends_under_a_crlf_stdout(self):
        """Windows' text ``sys.stdout``, simulated: a CR left on a state reads ``uploaded`` as another state, and the
        script replaces a published file with its rebuild."""
        program = os.path.join(self.root, 'gh.py')
        with open(program, 'w', encoding='utf-8') as file:
            file.write(FAKE_GH)
        for newline in ('\n', '\r\n'):
            with self.subTest(newline=newline), contextlib.ExitStack() as stack:
                written = io.BytesIO()
                stdout = io.TextIOWrapper(written, encoding='utf-8', newline=newline)
                stack.enter_context(mock.patch.object(sys, 'stdout', stdout))
                stack.enter_context(mock.patch.object(sys, 'argv', [program, 'release', 'view', 'v1.4.0']))
                stack.enter_context(mock.patch.dict(os.environ, {'GH_LOG': self.log, 'GH_VIEW': VIEW}))
                with self.assertRaises(SystemExit) as caught:
                    runpy.run_path(program, run_name='__main__')
                stdout.flush()
                self.assertEqual((caught.exception.code, written.getvalue()), (0, VIEW.encode('utf-8')))
                self.assertEqual(self.release_upload.states(written.getvalue().decode('utf-8').rstrip('\n')),
                                 {'python_lorem-1.4.0.tar.gz': 'uploaded', 'partial.whl': 'starter'})

    def test_each_state_is_handled(self):
        """``gh`` is given each file as :func:`glob.glob` names it, with the system's separator."""
        result = self.upload('dist/*', VIEW)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        repo = '--repo JarryShaw/lorem'
        self.assertEqual(self.calls(), [
            'release view v1.4.0 {} --json assets --jq {}'.format(repo, self.release_upload.ASSETS_JQ),
            'release upload v1.4.0 {} {} --clobber'.format(os.path.join('dist', 'partial.whl'), repo),
            'release upload v1.4.0 {} {}'.format(os.path.join('dist', WHEEL), repo),
        ])
        self.assertEqual([line for line in result.stdout.splitlines() if line.startswith('::')], [
            "::warning title=partial.whl uploaded again::v1.4.0 holds it in state 'starter', not 'uploaded', so this "
            'file replaces it.',
            "::notice title=python_lorem-1.4.0.tar.gz already on v1.4.0::Left as published: this run's rebuild is "
            'not byte-identical to it.'])
        self.assertIn(WHEEL + ' -> v1.4.0', result.stdout)

    def test_a_pattern_matching_nothing_is_an_error(self):
        result = self.upload('dist/*.whl\nnowhere/*.tar.bz2')
        self.assertEqual(result.returncode, 1)
        self.assertIn("::error title=Nothing to upload::'nowhere/*.tar.bz2' matches no file", result.stdout)

    def test_a_failing_gh_ends_with_its_status(self):
        for env, calls in (({'GH_VIEW_STATUS': '1'}, 1), ({'GH_UPLOAD_STATUS': '4'}, 2)):
            with self.subTest(env=env):
                remove(self.log)
                result = self.upload('dist/*.whl', **env)
                self.assertEqual(result.returncode, int(next(iter(env.values()))))
                self.assertEqual(len(self.calls()), calls)

    def test_no_gh_is_the_shells_127(self):
        os.remove(self.command('gh'))
        result = self.upload('dist/*', PATH=self.bin)
        self.assertEqual(result.returncode, 127)
        self.assertIn('gh: command not found', result.stderr)


class TestTheStandIns(Scratch):
    """What :meth:`Scratch.stub` writes on Windows, simulated: the ``gh.exe`` a script's ``subprocess.run(['gh', ...])``
    runs there.

    Only the Windows leg runs one end to end: ``CreateProcess`` finding ``gh.exe`` first on ``PATH``, and the launcher
    starting the shebang's interpreter with the arguments, passing its output and status through.

    """

    def windows(self):
        """``gh``'s stand-in as :meth:`Scratch.stub` writes it on Windows."""
        with mock.patch.object(os, 'name', 'nt'):
            self.stub('gh', FAKE_GH)
        self.assertEqual(os.listdir(self.bin), ['gh.exe'])
        with open(os.path.join(self.bin, 'gh.exe'), 'rb') as file:
            return file.read()

    def test_it_is_the_launcher_its_shebang_and_the_program_zipped(self):
        """The launcher reads the shebang ending where the appended archive starts, by its end-of-central-directory
        record, as Python does."""
        data = self.windows()
        head = launcher() + shebang(sys.executable)
        self.assertEqual(data[:2], b'MZ')
        self.assertEqual(data[:len(head)], head)
        end = data.rfind(b'PK\x05\x06')
        size, offset = struct.unpack('<II', data[end + 12:end + 20])
        self.assertEqual(end - size - offset, len(head))
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            self.assertEqual(archive.namelist(), ['__main__.py'])
            self.assertEqual(archive.read('__main__.py').decode('utf-8'), FAKE_GH)

    def test_the_interpreter_runs_it_as_the_launcher_starts_it(self):
        """``"<python>" "<gh.exe>" <args>``, which runs anywhere."""
        self.windows()
        log = os.path.join(self.root, 'gh.log')
        result = subprocess.run([sys.executable, os.path.join(self.bin, 'gh.exe'), 'release', 'view', 'v1.4.0'],
                                env=dict(self.env, GH_LOG=log, GH_VIEW=VIEW, GH_VIEW_STATUS='3'),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
        self.assertEqual((result.returncode, result.stdout), (3, VIEW.encode('utf-8')), result.stderr)
        with open(log, encoding='utf-8') as file:
            self.assertEqual(file.read(), 'release view v1.4.0\n')

    def test_the_shebang_quotes_a_path_with_a_space(self):
        self.assertEqual(shebang('C:\\Python\\python.exe'), b'#!C:\\Python\\python.exe\n')
        self.assertEqual(shebang('C:\\Program Files\\Python\\python.exe'),
                         b'#!"C:\\Program Files\\Python\\python.exe"\n')

    def test_a_missing_launcher_fails_on_windows_and_skips_elsewhere(self):
        """Windows, simulated, where a skip would leave the stand-ins' tests unrun."""
        for platform, raised in (('win32', AssertionError), ('linux', unittest.SkipTest)):
            for bundled in (True, False):
                with self.subTest(platform=platform, ensurepip=bundled), contextlib.ExitStack() as stack:
                    stack.enter_context(mock.patch.object(sys, 'platform', platform))
                    stack.enter_context(mock.patch.dict(LAUNCHERS, clear=True))
                    if not bundled:
                        stack.enter_context(mock.patch.object(importlib.util, 'find_spec', return_value=None))
                    with self.assertRaises((AssertionError, unittest.SkipTest)) as caught:
                        launcher('no-such-launcher.exe' if bundled else LAUNCHER)
                    self.assertIs(type(caught.exception), raised)
                    self.assertIn('no pip wheel bundled with ensurepip holds distlib/', str(caught.exception))

    def test_each_windows_platform_has_its_console_launcher(self):
        """As distlib's ``ScriptMaker`` picks one."""
        for pointer, platform, name in ((8, 'win-amd64', 't64.exe'), (4, 'win32', 't32.exe'),
                                        (8, 'win-arm64', 't64-arm.exe')):
            with self.subTest(platform=platform):
                self.assertEqual(launcher_name(pointer, platform), name)
                self.assertEqual(launcher(name)[:2], b'MZ')


#: Anaconda's release record, cut to what the check reads: a per-platform build, as lorem's releases up to 1.3 are,
#: and the noarch one.
REPLY = {'distributions': [{'attrs': {'subdir': 'linux-64', 'build': 'py313_0'}},
                           {'attrs': {'subdir': 'noarch', 'build': 'py_0'}}]}
#: A release record holding the per-platform builds alone.
PER_PLATFORM = {'distributions': REPLY['distributions'][:1]}
#: Seconds ``release_conda.fetch`` gives a read, on each address in turn.
TIMEOUT = 60
#: ``curl --retry 3``'s waits before its retries.
CURL_WAITS = (1, 2, 4)
#: The fewest minutes the ``conda`` job keeps beside the leg check's deadline, for its other steps, which take
#: under one.
CONDA_REST = 5
ANACONDA = 'https://api.anaconda.org/release/jarryshaw/lorem/'


def opener(module, *answers, closing):
    """A stand-in ``urlopen`` that raises each exception of ``answers`` in turn and replies each status with a body.

    A status is ``(status, body)``: a ``200`` opens a reply whose body is ``body`` as JSON, and any other raises
    :exc:`urllib.error.HTTPError` with it, as ``urlopen`` does. ``closing``, a test's ``addCleanup``, closes each
    of those once the test ends, since an unclosed one warns when it is collected, into whatever stderr is then.

    """
    queue = iter(answers)

    def answer(url, timeout):  # pylint: disable=unused-argument
        given = next(queue)
        if isinstance(given, BaseException):
            raise given
        status, body = given
        if status != 200:
            refused = module.urllib.error.HTTPError(url, status, 'Refused', {}, io.BytesIO())
            closing(refused.close)
            raise refused
        reply = mock.MagicMock(status=status)
        reply.__enter__.return_value = reply
        reply.read.return_value = json.dumps(body).encode()
        return reply

    return mock.MagicMock(side_effect=answer)


#: A ``conda`` that writes ``$CONDA_BUILT``, a path under ``--output-folder``, unless it fails with ``$CONDA_STATUS``.
FAKE_CONDA = '''\
import os, sys
with open(os.environ['CONDA_LOG'], 'a') as log:
    log.write(' '.join(sys.argv[1:]) + '\\n')
status = int(os.environ.get('CONDA_STATUS', '0'))
if not status and os.environ.get('CONDA_BUILT'):
    out = sys.argv[sys.argv.index('--output-folder') + 1]
    path = os.path.join(out, os.environ['CONDA_BUILT'])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, 'w').close()
sys.exit(status)
'''


class TestReleaseConda(Scratch):
    """``leg`` over stand-in replies, ``build`` against a stand-in ``conda``, and ``downloaded``."""

    def setUp(self):
        super().setUp()
        self.conda = script('release_conda')

    def patched(self, *patches):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        return [stack.enter_context(patch) for patch in patches]

    def test_a_package_is_published_only_for_its_platform_and_build(self):
        """A noarch build string is ``py_<number>``, so no per-platform build is the noarch package."""
        self.assertEqual((self.conda.PLATFORMS, self.conda.BUILD), ({'ubuntu-latest': 'noarch'}, 'py'))
        self.assertEqual(self.conda.ANACONDA_URL, ANACONDA)
        for platform, tag, expected in (('noarch', 'py', True), ('linux-64', 'py313', True),
                                        ('linux-64', 'py', False), ('noarch', 'py313', False),
                                        ('osx-arm64', 'py', False)):
            with self.subTest(platform=platform, tag=tag):
                self.assertIs(self.conda.published(REPLY, platform, tag), expected)
        for reply in (None, [], {'distributions': None}, {'distributions': [None, {'attrs': None}, {'attrs': {}}]}):
            with self.subTest(reply=reply):
                self.assertFalse(self.conda.published(reply, 'noarch', 'py'))

    def leg(self, fetched, runner='ubuntu-latest'):
        # No LOREM_PYTHON_VERSION: one package serves every Python.
        env = {'LOREM_VERSION': '1.4.0', 'LOREM_CONDA_OS': runner, 'GITHUB_OUTPUT': self.output}
        printed = io.StringIO()
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.dict(os.environ, env))
            stack.enter_context(contextlib.redirect_stdout(printed))
            fetch = stack.enter_context(mock.patch.object(self.conda, 'fetch', return_value=fetched))
            status = self.conda.main(['leg'])
        fetch.assert_called_once_with(ANACONDA + '1.4.0')
        return status, printed.getvalue()

    def test_leg_outputs_whether_anaconda_has_it(self):
        for fetched, runner, exists in (((200, REPLY), 'ubuntu-latest', 'true'),
                                        ((200, PER_PLATFORM), 'ubuntu-latest', 'false'),
                                        ((200, REPLY), 'macos-latest', 'false'),
                                        ((203, REPLY), 'ubuntu-latest', 'false'),
                                        ((404, None), 'ubuntu-latest', 'false'),
                                        ((0, None), 'ubuntu-latest', 'false')):
            with self.subTest(fetched=fetched[0], runner=runner):
                remove(self.output)
                status, printed = self.leg(fetched, runner)
                self.assertEqual(status, 0)
                self.assertEqual(outputs(self.output), {'LOREM_LEG_EXISTS': exists})
                self.assertEqual('::notice title=Conda leg already published::' in printed, exists == 'true')

    def test_a_leg_anaconda_has_is_not_uploaded_again(self):
        steps = workflows.load(workflows.NAME)['jobs']['conda']['steps']
        (check,) = [step for step in steps if step.get('id') == 'check_leg']
        self.assertEqual(check['run'], 'python3 util/release_conda.py leg')
        (upload,) = [step for step in steps if step.get('name') == 'Upload conda packages to Anaconda']
        self.assertEqual(upload['if'], "${{ steps.check_leg.outputs.LOREM_LEG_EXISTS != 'true' }}")

    def test_fetch_reads_a_reply_and_survives_a_failure(self):
        path = os.path.join(self.root, 'reply.json')
        with open(path, 'w', encoding='utf-8') as file:
            json.dump(REPLY, file)
        uri = 'file://' + path
        # A file reply has no HTTP status, which fetch() retries as unread, so its waits are mocked here too.
        with mock.patch.object(self.conda.time, 'sleep'):
            self.assertEqual(self.conda.fetch(uri)[1], REPLY)
        with mock.patch.object(self.conda.time, 'sleep') as sleep:
            self.assertEqual(self.conda.fetch('file://' + os.path.join(self.root, 'missing')), (0, None))
        self.assertEqual(sleep.call_count, len(self.conda.WAITS))
        refused = self.conda.urllib.error.HTTPError(ANACONDA, 404, 'Not Found', {}, io.BytesIO())
        self.addCleanup(refused.close)  # as in opener()
        with self.subTest(error='HTTPError'), contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(self.conda.time, 'sleep'))
            stack.enter_context(mock.patch.object(self.conda.urllib.request, 'urlopen', side_effect=refused))
            self.assertEqual(self.conda.fetch(ANACONDA), (404, None))

        # read() answers (0, None) for a thread that raised too, so request() is read directly, over each failure it
        # meets: OSErrors, json.load()'s JSONDecodeError (a ValueError) and HTTPExceptions that are no OSError.
        def reply(**read):
            answer = mock.MagicMock(status=200)
            answer.__enter__.return_value = answer
            answer.read.configure_mock(**read)
            return answer
        down = self.conda.urllib.error.URLError(ConnectionRefusedError(111, 'Connection refused'))
        reset = reply(side_effect=ConnectionResetError(104, 'Connection reset by peer'))
        cut = reply(side_effect=http.client.IncompleteRead(b'{"distribut', 89))
        for error, urlopen in (('URLError', {'side_effect': down}), ('ConnectionResetError', {'return_value': reset}),
                               ('JSONDecodeError', {'return_value': reply(return_value=b'<html>')}),
                               ('BadStatusLine', {'side_effect': http.client.BadStatusLine('garbage')}),
                               ('IncompleteRead', {'return_value': cut})):
            with self.subTest(error=error), mock.patch.object(self.conda.urllib.request, 'urlopen', **urlopen):
                self.assertEqual(self.conda.request(ANACONDA), (0, None))

    def fetched(self, *answers):
        """``release_conda.fetch``'s answer, its reads and its waits, over :func:`opener`'s ``answers``."""
        urlopen = opener(self.conda, *answers, closing=self.addCleanup)
        with mock.patch.object(self.conda.urllib.request, 'urlopen', urlopen), \
                mock.patch.object(self.conda.time, 'sleep') as sleep:
            answer = self.conda.fetch(ANACONDA)
        return answer, urlopen.call_count, [call[0][0] for call in sleep.call_args_list]

    def test_fetch_retries_a_read_that_fails_as_curl_does(self):
        """A blip on a re-run would read a published package as unread, and the upload would run again."""
        self.assertEqual(self.conda.WAITS, CURL_WAITS)
        down = self.conda.urllib.error.URLError(ConnectionRefusedError(111, 'Connection refused'))
        for failure in (down, TimeoutError('timed out'), http.client.RemoteDisconnected('closed'),
                        (408, None), (429, None), (500, None), (502, None), (503, None), (504, None)):
            with self.subTest(failure=failure):
                self.assertEqual(self.fetched(failure, failure, (200, REPLY)), ((200, REPLY), 3, [1, 2]))

    def test_fetch_gives_up_after_its_last_retry(self):
        answers = [(503, None)] * (len(CURL_WAITS) + 2)
        self.assertEqual(self.fetched(*answers), ((503, None), len(CURL_WAITS) + 1, list(CURL_WAITS)))
        self.assertEqual(self.fetched(*[TimeoutError()] * 5), ((0, None), len(CURL_WAITS) + 1, list(CURL_WAITS)))

    def test_fetch_takes_any_other_status_at_once(self):
        # A 404 is the first run's answer, for a version Anaconda has never had.
        for status in (404, 403, 400, 501):
            with self.subTest(status=status):
                self.assertEqual(self.fetched((status, None), (200, REPLY)), ((status, None), 1, []))
        self.assertEqual(self.fetched((200, REPLY), (503, None)), ((200, REPLY), 1, []))

    def test_fetch_closes_each_refused_reply(self):
        """An HTTPError carries its refused reply, which request() closes once it has the status, retried or not."""
        bodies = [io.BytesIO(b'{"error": "refused"}') for _ in range(3)]
        errors = [self.conda.urllib.error.HTTPError(ANACONDA, status, 'Refused', {}, body)
                  for status, body in zip((503, 429, 404), bodies)]
        for refused in errors:
            self.addCleanup(refused.close)
        urlopen, _ = self.patched(mock.patch.object(self.conda.urllib.request, 'urlopen', side_effect=errors),
                                  mock.patch.object(self.conda.time, 'sleep'))
        self.assertEqual(self.conda.fetch(ANACONDA), (404, None))
        self.assertEqual(urlopen.call_count, 3)
        self.assertEqual([body.closed for body in bodies], [True] * 3)

    def test_fetch_stops_at_its_deadline(self):
        # Three reads and their waits leave less than the last wait, which is cut short, and no read follows.
        clock = [0.0]
        deadline, cost = self.conda.DEADLINE, 58.5

        def lagging(url, seconds):  # pylint: disable=unused-argument
            clock[0] += min(cost, seconds)
            return 503, None

        def wait(seconds):
            clock[0] += seconds

        read, sleep = self.patched(mock.patch.object(self.conda, 'read', side_effect=lagging),
                                   mock.patch.object(self.conda.time, 'sleep', side_effect=wait))
        with mock.patch.object(self.conda.time, 'monotonic', side_effect=lambda: clock[0]):
            self.assertEqual(self.conda.fetch(ANACONDA), (503, None))
        self.assertEqual([call[0][1] for call in read.call_args_list],
                         [deadline, deadline - cost - 1, deadline - 2 * cost - 3])
        self.assertEqual([call[0][0] for call in sleep.call_args_list], [1, 2, deadline - 3 * cost - 3])
        self.assertEqual(clock[0], deadline)

    def test_a_stalled_read_is_given_up_at_the_deadline(self):
        # The read would find the package, had the check waited for it.
        release = threading.Event()
        self.addCleanup(release.set)

        def stalled(url):  # pylint: disable=unused-argument
            release.wait(60)
            return 200, REPLY

        before = set(threading.enumerate())
        with mock.patch.object(self.conda, 'request', side_effect=stalled) as request, \
                mock.patch.object(self.conda, 'DEADLINE', 0.5):
            start = time.monotonic()
            self.assertEqual(self.conda.fetch(ANACONDA), (0, None))
            elapsed = time.monotonic() - start
        self.assertEqual(request.call_count, 1)
        self.assertLess(elapsed, 10)
        # The stalled read is left to a daemon thread, which ends with the script.
        left = [thread for thread in threading.enumerate() if thread not in before]
        self.assertTrue(left)
        self.assertTrue(all(thread.daemon for thread in left), left)

    def test_the_deadline_holds_the_waits_and_two_stalled_reads_inside_the_job(self):
        self.assertGreaterEqual(self.conda.DEADLINE, sum(self.conda.WAITS) + 2 * TIMEOUT)
        job = workflows.load(workflows.NAME)['jobs']['conda']
        self.assertIn('python3 util/release_conda.py leg', [step.get('run') for step in job['steps']])
        self.assertGreaterEqual(job['timeout-minutes'] * 60 - self.conda.DEADLINE, CONDA_REST * 60)

    def test_fetch_gives_a_read_its_timeout(self):
        answer = mock.MagicMock(status=200)
        answer.__enter__.return_value = answer
        answer.read.return_value = json.dumps(REPLY).encode()
        with mock.patch.object(self.conda.urllib.request, 'urlopen', return_value=answer) as urlopen:
            self.assertEqual(self.conda.fetch(ANACONDA), (200, REPLY))
        self.assertEqual(urlopen.call_args[1], {'timeout': TIMEOUT})

    def build(self, built, runner='ubuntu-latest', **env):
        self.stub('conda', FAKE_CONDA)
        return self.script('release_conda', 'build', LOREM_CONDA_OS=runner, LOREM_PYTHON_VERSION='3.15',
                           CONDA_LOG=os.path.join(self.root, 'conda.log'), CONDA_BUILT=built, TMPDIR=self.root, **env)

    def test_build_outputs_the_package_it_built(self):
        """The recipe names its host Python, so ``conda build`` is given none, and builds a ``.tar.bz2``."""
        result = self.build('noarch/lorem-1.4.0-py_0.tar.bz2')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(result.stdout.startswith('noarch package on host Python 3.15\n'), result.stdout)
        package = outputs(self.output)['packages']
        self.assertTrue(package.endswith(os.path.join('noarch', 'lorem-1.4.0-py_0.tar.bz2')), package)
        self.assertTrue(os.path.isfile(package))
        out_dir = package.split(os.sep + 'noarch' + os.sep)[0]
        with open(os.path.join(self.root, 'conda.log'), encoding='utf-8') as file:
            self.assertEqual(file.read().split(), [
                'build', os.path.join('conda', 'lorem'), '--package-format', '.tar.bz2', '--no-anaconda-upload',
                '--output-folder', out_dir])

    def test_build_reads_the_host_python_before_conda_runs(self):
        """The recipe reads ``LOREM_PYTHON_VERSION``, so an unset one fails here, not in conda."""
        self.stub('conda', FAKE_CONDA)
        result = self.script('release_conda', 'build', LOREM_CONDA_OS='ubuntu-latest',
                             CONDA_LOG=os.path.join(self.root, 'conda.log'), CONDA_BUILT='noarch/x.tar.bz2',
                             TMPDIR=self.root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("KeyError: 'LOREM_PYTHON_VERSION'", result.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.root, 'conda.log')))

    def test_build_refuses_no_package_or_another_platform(self):
        for built, runner, title in (('', 'ubuntu-latest', 'No conda package built'),
                                     ('linux-64/lorem-1.4.0-py315_0.tar.bz2', 'ubuntu-latest',
                                      'Wrong platform on ubuntu-latest'),
                                     ('noarch/lorem-1.4.0-py_0.conda', 'macos-latest',
                                      'Wrong platform on macos-latest')):
            with self.subTest(built=built, runner=runner):
                result = self.build(built, runner)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn('::error title={}::'.format(title), result.stdout)
                self.assertEqual(result.stdout.count('::error '), 1, result.stdout)
                self.assertNotIn('packages', outputs(self.output))

    def test_a_failing_or_missing_conda_ends_with_its_status(self):
        self.assertEqual(self.build('', CONDA_STATUS='3').returncode, 3)
        os.remove(self.command('conda'))
        result = self.script('release_conda', 'build', LOREM_CONDA_OS='ubuntu-latest', LOREM_PYTHON_VERSION='3.15',
                             PATH=self.bin, TMPDIR=self.root)
        self.assertEqual(result.returncode, 127)

    def downloaded(self, *names):
        directory = os.path.join(self.root, 'conda-package')
        os.mkdir(directory)
        for name in names:
            open(os.path.join(directory, name), 'w').close()
        return self.script('release_conda', 'downloaded', LOREM_PACKAGE_DIR=directory)

    def test_downloaded_outputs_the_package_conda_build_uploaded(self):
        """``conda`` publishes the file it downloaded, which ``conda-test`` installed."""
        result = self.downloaded('lorem-1.4.0-py_0.tar.bz2', 'notes.txt')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        package = os.path.join(self.root, 'conda-package', 'lorem-1.4.0-py_0.tar.bz2')
        self.assertEqual(outputs(self.output), {'packages': package})
        self.assertEqual(result.stdout, package + '\n')

    def test_downloaded_refuses_a_download_with_no_package(self):
        result = self.downloaded('notes.txt')
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('::error title=No conda package downloaded::No conda package was downloaded to ', result.stdout)
        self.assertNotIn('packages', outputs(self.output))


#: A run that released everything, which each case below changes.
COMPLETE = {'LOREM_VERSION_CHECK': 'success', 'LOREM_UNIT_TESTS': 'success', 'LOREM_CONDA_DRY_RUN': 'success',
            'LOREM_GITHUB_JOB': 'success', 'LOREM_TAG_JOB': 'success', 'LOREM_PYPI_JOB': 'success',
            'LOREM_CONDA_BUILD_JOB': 'success', 'LOREM_CONDA_TEST_JOB': 'success', 'LOREM_CONDA_JOB': 'success',
            'LOREM_VERSION': '1.4.0', 'LOREM_DEV_RELEASE': 'false', 'LOREM_EVENT_NAME': 'push',
            'LOREM_REF': 'refs/tags/v1.4.0', 'LOREM_ACTOR_ID': '1000001', 'LOREM_RELEASE_APP_BOT_ID': '2000002',
            'LOREM_TAG_EXISTS': ''}
#: A dispatch on ``main``, and one elsewhere, which ``version_check`` refuses.
ON_MAIN = {'LOREM_EVENT_NAME': 'workflow_dispatch', 'LOREM_REF': 'refs/heads/main'}
OFF_MAIN = {'LOREM_EVENT_NAME': 'workflow_dispatch', 'LOREM_REF': 'refs/heads/develop'}
#: What skips the gate skips the conda dry run too, as both share ``github``'s ``if:``.
UNGATED = {'LOREM_UNIT_TESTS': 'skipped', 'LOREM_CONDA_DRY_RUN': 'skipped'}
#: The release App's push of the tag ``github`` created, which the gate skips.
APP_PUSH = dict(UNGATED, LOREM_ACTOR_ID='2000002')
#: A ``workflow_run`` on ``main``, and one whose version is tagged already, which the gate skips.
ON_RUN = {'LOREM_EVENT_NAME': 'workflow_run', 'LOREM_REF': 'refs/heads/main', 'LOREM_TAG_EXISTS': 'false'}
TAGGED = dict(ON_RUN, LOREM_TAG_EXISTS='true', **UNGATED)
SKIPPED = {name: 'skipped' for name in ('LOREM_GITHUB_JOB', 'LOREM_TAG_JOB', 'LOREM_PYPI_JOB', 'LOREM_CONDA_BUILD_JOB',
                                        'LOREM_CONDA_TEST_JOB', 'LOREM_CONDA_JOB')}
#: What a ``tag`` that did not succeed leaves of the conda jobs after it.
CONDA_SKIPPED = {name: 'skipped' for name in ('LOREM_CONDA_BUILD_JOB', 'LOREM_CONDA_TEST_JOB', 'LOREM_CONDA_JOB')}


def merged(*changes):
    found = {}
    for change in changes:
        found.update(change)
    return found


#: ``(changes to COMPLETE, level, title, status)``, one per outcome the script reports.
STATUS_CASES = (
    ({}, 'notice', 'Release complete', 0),
    (merged({'LOREM_VERSION_CHECK': 'failure'}, UNGATED, SKIPPED), 'warning', 'Release blocked before it could start',
     0),
    (merged({'LOREM_VERSION_CHECK': 'skipped'}, UNGATED, SKIPPED), 'warning', 'Release blocked before it could start',
     0),
    (merged({'LOREM_DEV_RELEASE': 'true'}, UNGATED, SKIPPED), 'notice', 'Nothing to release', 0),
    (merged({'LOREM_UNIT_TESTS': 'failure'}, SKIPPED), 'warning', 'Release blocked by the test gate', 0),
    (merged({'LOREM_UNIT_TESTS': 'cancelled'}, SKIPPED), 'warning', 'Release blocked by the test gate', 0),
    (merged({'LOREM_UNIT_TESTS': 'abandoned'}, SKIPPED), 'warning', 'Release blocked by the test gate', 0),
    # A conda dry run that did not complete holds the approval back (#203); the gate's result is named first.
    (merged({'LOREM_CONDA_DRY_RUN': 'failure'}, SKIPPED), 'warning', 'Release blocked by the conda dry run', 0),
    (merged({'LOREM_CONDA_DRY_RUN': 'cancelled'}, SKIPPED), 'warning', 'Release blocked by the conda dry run', 0),
    (merged({'LOREM_CONDA_DRY_RUN': 'abandoned'}, SKIPPED), 'warning', 'Release blocked by the conda dry run', 0),
    (merged({'LOREM_UNIT_TESTS': 'failure', 'LOREM_CONDA_DRY_RUN': 'failure'}, SKIPPED),
     'warning', 'Release blocked by the test gate', 0),
    (merged({'LOREM_CONDA_DRY_RUN': 'skipped'}, SKIPPED), 'error', 'Release skipped without a cause', 1),
    (merged(SKIPPED, {'LOREM_GITHUB_JOB': 'failure'}), 'warning', 'Release did not complete', 0),
    ({'LOREM_PYPI_JOB': 'failure'}, 'warning', 'Release did not complete', 0),
    (merged({'LOREM_TAG_JOB': 'cancelled'}, CONDA_SKIPPED), 'warning', 'Release did not complete', 0),
    # A build or an install leg that failed holds the upload back.
    (merged(CONDA_SKIPPED, {'LOREM_CONDA_BUILD_JOB': 'failure'}), 'warning', 'Release did not complete', 0),
    ({'LOREM_CONDA_TEST_JOB': 'failure', 'LOREM_CONDA_JOB': 'skipped'}, 'warning', 'Release did not complete', 0),
    ({'LOREM_CONDA_JOB': 'skipped'}, 'error', 'Release skipped without a cause', 1),
    ({'LOREM_CONDA_TEST_JOB': 'skipped', 'LOREM_CONDA_JOB': 'skipped'}, 'error', 'Release skipped without a cause', 1),
    (merged({'LOREM_UNIT_TESTS': 'skipped'}, SKIPPED), 'error', 'Release skipped without a cause', 1),
    (merged(UNGATED, SKIPPED), 'error', 'Release skipped without a cause', 1),
    # A dispatch, refused off main; on main, as a tag push.
    (merged(OFF_MAIN, {'LOREM_VERSION_CHECK': 'failure'}, UNGATED, SKIPPED), 'warning', 'Dispatch refused', 0),
    (merged(ON_MAIN, {'LOREM_VERSION_CHECK': 'failure'}, UNGATED, SKIPPED),
     'warning', 'Release blocked before it could start', 0),
    (ON_MAIN, 'notice', 'Release complete', 0),
    (merged(ON_MAIN, {'LOREM_PYPI_JOB': 'failure'}), 'warning', 'Release did not complete', 0),
    # The release App's push of the tag it created, and no other skip.
    (merged(APP_PUSH, SKIPPED), 'notice', 'Nothing to release', 0),
    (merged(APP_PUSH, SKIPPED, {'LOREM_RELEASE_APP_BOT_ID': ''}), 'error', 'Release skipped without a cause', 1),
    (merged(APP_PUSH, SKIPPED, ON_MAIN), 'error', 'Release skipped without a cause', 1),
    # A workflow_run tagged already, and no other skip; untagged, as a dispatch.
    (merged(TAGGED, SKIPPED), 'notice', 'Nothing to release', 0),
    (merged(TAGGED, SKIPPED, {'LOREM_TAG_EXISTS': ''}), 'error', 'Release skipped without a cause', 1),
    (merged(TAGGED, SKIPPED, {'LOREM_EVENT_NAME': 'push'}), 'error', 'Release skipped without a cause', 1),
    (ON_RUN, 'notice', 'Release complete', 0),
    (merged(ON_RUN, {'LOREM_GITHUB_JOB': 'failure'}, CONDA_SKIPPED), 'warning', 'Release did not complete', 0),
)


class TestReleaseStatus(Scratch):
    """``release_status.py`` over each outcome, as the step's ``env:`` passes them."""

    def status(self, *changes):
        return self.script('release_status', **merged(COMPLETE, *changes))

    def test_each_outcome_is_one_annotation(self):
        for changes, level, title, status in STATUS_CASES:
            with self.subTest(changes=changes):
                result = self.status(changes)
                self.assertEqual(result.returncode, status, result.stdout + result.stderr)
                self.assertEqual(len(result.stdout.splitlines()), 1, result.stdout)
                self.assertTrue(result.stdout.startswith('::{} title={}::'.format(level, title)), result.stdout)

    def test_a_job_no_runner_acquired_did_not_complete(self):
        """A ``conda-test`` leg no runner acquired is left ``abandoned``, which GitHub does not document, and
        ``conda`` skips after it. Any result but ``success`` or ``skipped`` reads so, a value GitHub adds later
        included."""
        for result in ('abandoned', 'a-result-github-adds-later'):
            with self.subTest(result=result):
                proc = self.status({'LOREM_CONDA_TEST_JOB': result, 'LOREM_CONDA_JOB': 'skipped'})
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                self.assertEqual(proc.stdout.splitlines(), [
                    '::warning title=Release did not complete::github=success tag=success pypi=success '
                    'conda-build=success conda-test={} conda=skipped for 1.4.0. A release job did not '
                    'complete: it failed, was cancelled, got no runner or had its approval rejected, so the jobs '
                    "after it skipped; see its log or annotations, then re-run this run's failed jobs.".format(result)])

    def test_the_complete_notice_names_every_job(self):
        result = self.status()
        self.assertEqual(result.stdout, '::notice title=Release complete::lorem 1.4.0 is released: github=success '
                                        'tag=success pypi=success conda-build=success conda-test=success '
                                        'conda=success.\n')

    def test_the_apps_push_and_a_refused_dispatch_say_why(self):
        result = self.status(APP_PUSH, SKIPPED)
        self.assertEqual(result.stdout, '::notice title=Nothing to release::the release App pushed v1.4.0 from the '
                                        'Create Release run that released its commit, so the gate, the conda dry run '
                                        'and every publisher skipped on purpose.\n')
        result = self.status(OFF_MAIN, {'LOREM_VERSION_CHECK': 'failure'}, UNGATED, SKIPPED)
        self.assertEqual(result.stdout, '::warning title=Dispatch refused::this run was dispatched on '
                                        'refs/heads/develop, and Create Release releases a dispatch from '
                                        'refs/heads/main alone, so version_check refused it and nothing was '
                                        'released. Dispatch it on main.\n')

    def test_a_release_blocked_before_the_publishers_says_why(self):
        result = self.status({'LOREM_VERSION_CHECK': 'failure'}, UNGATED, SKIPPED)
        self.assertEqual(result.stdout, "::warning title=Release blocked before it could start::version_check "
                                        "concluded 'failure', so neither the release test gate nor any release job "
                                        'ran. Its log says why, a tag not named after __version__ included.\n')
        result = self.status({'LOREM_UNIT_TESTS': 'failure'}, SKIPPED)
        self.assertEqual(result.stdout, "::warning title=Release blocked by the test gate::the release test gate "
                                        "concluded 'failure', so no release job ran for 1.4.0.\n")

    def test_a_conda_dry_run_that_did_not_complete_says_so(self):
        result = self.status({'LOREM_CONDA_DRY_RUN': 'failure'}, SKIPPED)
        self.assertEqual(result.stdout, "::warning title=Release blocked by the conda dry run::the conda dry run "
                                        "concluded 'failure', so no release job ran for 1.4.0.\n")

    def test_a_skip_without_a_cause_names_the_gate_and_the_dry_run(self):
        result = self.status({'LOREM_CONDA_DRY_RUN': 'skipped'}, SKIPPED)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(result.stdout, '::error title=Release skipped without a cause::github=skipped tag=skipped '
                                        'pypi=skipped conda-build=skipped conda-test=skipped conda=skipped for 1.4.0, '
                                        "with the gate 'success' and the conda dry run 'skipped': a release job "
                                        "skipped though nothing before it failed. Check the jobs' needs and if: "
                                        'conditions.\n')

    def test_a_tagged_workflow_run_says_why(self):
        result = self.status(TAGGED, SKIPPED)
        self.assertEqual(result.stdout, '::notice title=Nothing to release::v1.4.0 is tagged already, so its release '
                                        'is done and the gate, the conda dry run and every publisher skipped on '
                                        'purpose. A version bump on main releases the next.\n')

    def test_a_development_release_says_why(self):
        result = self.status({'LOREM_DEV_RELEASE': 'true'}, UNGATED, SKIPPED)
        self.assertEqual(result.stdout, '::notice title=Nothing to release::1.4.0 is a development release (.devN), '
                                        'so the gate, the conda dry run and every publisher skipped on purpose.\n')

    def test_an_unset_variable_is_unbound(self):
        for name in COMPLETE:
            with self.subTest(name=name):
                result = self.script('release_status',
                                     **{key: value for key, value in COMPLETE.items() if key != name})
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stderr, '{}: unbound variable\n'.format(name))

    def test_every_release_job_of_the_workflow_is_read(self):
        """Each job, by the variable the step's ``env:`` passes its result in, the conda build and install test
        included."""
        jobs = script('release_status').JOBS
        self.assertEqual([job for job, _ in jobs], ['github', 'tag', 'pypi', 'conda-build', 'conda-test', 'conda'])
        env = workflows.load(workflows.NAME)['jobs']['release_status']['steps'][-1]['env']
        self.assertEqual({name: env.get(name) for _, name in jobs},
                         {name: '${{ needs.%s.result }}' % job for job, name in jobs})
        self.assertEqual(set(COMPLETE), {name for name in env if name.startswith('LOREM_')})


if __name__ == '__main__':
    unittest.main()
