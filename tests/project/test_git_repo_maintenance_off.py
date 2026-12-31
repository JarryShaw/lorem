# -*- coding: utf-8 -*-
"""#172: the tests that build git repositories turn off git's automatic maintenance.

A commit or fetch, and receive-pack after a push, starts ``git maintenance run
--auto``, detached by default, and a detached repack can still be writing into the
repository when the test removes its temporary directory, which fails the cleanup.
So every repository a fixture of :data:`MODULES` builds sets :data:`SETTINGS` in
its own config, and a bare one, which takes the pushes, :data:`BARE_SETTINGS` too,
as PyPCAPKit's ``test_workflow_run_verdict`` does.

Each test class there has its ``setUp`` run with every temporary directory it
makes under one of this test's and every git process it starts traced
(``GIT_TRACE2_EVENT``). Pinned here:

* every repository under that directory holds those settings;
* no git process the ``setUp`` starts runs ``maintenance`` or ``gc``;
* every test module whose git commands make a repository is one of those, so a
  new one is checked too.

The fixtures that build repositories need git, and skip without it;
:mod:`tests.project.test_update_python_versions_cli`'s also needs PyYAML and
:file:`.github/`, which the source distribution leaves out.

"""

from __future__ import annotations

#: Test tier (#172): imports LATEST modules to run their fixtures, and reads the tree's test modules.
__tier__ = 'LATEST'

import ast
import json
import os
import pathlib
import re
import shutil
import subprocess  # nosec: B404
import tempfile
import unittest
from typing import TYPE_CHECKING
from unittest import mock

from tests import _workflows
from tests.project import (test_ci_release_scripts, test_classify_changes, test_pages_versions,
                           test_sync_develop_script, test_update_python_versions_cli)

if TYPE_CHECKING:
    from types import ModuleType
    from typing import Any

#: The test modules that build git repositories.
MODULES = (test_ci_release_scripts, test_classify_changes, test_pages_versions, test_sync_develop_script,
           test_update_python_versions_cli)

#: What every repository sets. ``maintenance.auto`` is what a commit or fetch
#: consults before starting maintenance, ``gc.auto`` what its ``gc`` reads, and
#: each ``autoDetach`` keeps whatever still runs in the foreground.
SETTINGS: dict[str, bool | int] = {
    'maintenance.auto': False,
    'maintenance.autoDetach': False,
    'gc.auto': 0,
    'gc.autoDetach': False,
}
#: What a bare repository sets on top: receive-pack's own switch, for the pushes it takes.
BARE_SETTINGS: dict[str, bool | int] = {'receive.autogc': False}

ROOT = pathlib.Path(__file__).resolve().parents[2]
#: A word of a git command that makes a repository: a test module's text holds one
#: before :func:`builds_repositories` parses it.
MAKER_WORDS = re.compile(r'\b(?:init|clone|worktree)\b')
#: A function name with a ``git`` part, as ``git``, ``_git`` and ``run_git`` are.
GIT_NAME = re.compile(r'(?:^|_)git(?:_|$)', re.IGNORECASE)
#: A git command line that makes a repository, as a shell is handed one.
GIT_LINE = re.compile(r'\bgit\b[^\n;&|]*?\s(?:init|clone|worktree\s+add)\b')
#: The test modules :func:`builds_repositories` flags that make no repository, each with why.
NOT_BUILDERS = {
    'tests/project/test_coverage_gate.py': "holds the text of the coverage job's Compare with the base step, which "
                                           'adds a worktree on the runner, and runs no git',
}


def fixtures(module: ModuleType) -> list[type[unittest.TestCase]]:
    """The test classes ``module`` defines that hold tests, by name."""
    loader = unittest.TestLoader()
    return [value for _, value in sorted(vars(module).items())
            if isinstance(value, type) and issubclass(value, unittest.TestCase)
            and value.__module__ == module.__name__ and loader.getTestCaseNames(value)]


def git_dirs(root: pathlib.Path) -> list[pathlib.Path]:
    """Every git directory under ``root``: a bare repository, or a working tree's :file:`.git`."""
    found = []
    for path, dirs, files in os.walk(root):
        if 'HEAD' in files and {'objects', 'refs'} <= set(dirs):
            found.append(pathlib.Path(path))
            dirs.clear()
    return sorted(found)


def setting(git_dir: pathlib.Path, key: str, value: bool | int) -> str:
    """``key`` in ``git_dir``'s own config, read as the type of ``value``: git's error where it cannot be."""
    kind = 'bool' if isinstance(value, bool) else 'int'
    result = subprocess.run(['git', 'config', '--file', str(git_dir / 'config'), f'--type={kind}',  # nosec: B603 B607
                             '--get', key], capture_output=True, text=True, check=False, timeout=30)
    return result.stdout.strip() or result.stderr.strip()


def _spread(nodes: list[ast.expr]) -> list[ast.expr]:
    """``nodes``, each starred list or tuple literal spread in its place."""
    spread: list[ast.expr] = []
    for node in nodes:
        if isinstance(node, ast.Starred) and isinstance(node.value, (ast.List, ast.Tuple)):
            spread.extend(_spread(node.value.elts))
        else:
            spread.append(node)
    return spread


def _words(nodes: list[ast.expr]) -> list[str]:
    return [node.value for node in _spread(nodes) if isinstance(node, ast.Constant) and isinstance(node.value, str)]


def _makes_a_repository(words: list[str]) -> bool:
    return 'init' in words or 'clone' in words or ('worktree' in words and 'add' in words)


def _text(node: ast.AST) -> str:
    """The text of a string literal, an f-string's fields as ``{}``; ``''`` for any other node."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else ''
    if isinstance(node, ast.JoinedStr):
        return ''.join(_text(value) if isinstance(value, ast.Constant) else '{}' for value in node.values)
    return ''


def builds_repositories(tree: ast.Module) -> bool:
    """Whether ``tree`` runs a git command that makes a repository or a worktree.

    A call of a function with a ``git`` part to its name, or an argument list led
    by ``'git'`` or ``GIT``, whose words, starred literals spread, hold ``init``,
    ``clone``, or ``worktree`` and ``add``; or such a command line in a string
    other than a docstring. It does not see words held in a name or built at run
    time, nor a helper whose name has no ``git`` part.

    """
    docstrings = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, 'id', '')
            if GIT_NAME.search(name) and _makes_a_repository(_words(node.args)):
                return True
        elif isinstance(node, (ast.List, ast.Tuple)):
            elts = _spread(node.elts)
            if elts and ((isinstance(elts[0], ast.Constant) and elts[0].value == 'git')
                         or (isinstance(elts[0], ast.Name) and elts[0].id == 'GIT')) \
                    and _makes_a_repository(_words(elts[1:])):
                return True
        elif id(node) not in docstrings and GIT_LINE.search(_text(node)):
            return True
    return False


class TestTheFixtures(unittest.TestCase):
    """Each module's fixtures, by their ``setUp``."""

    def setUp(self) -> None:
        if shutil.which('git') is None:
            self.skipTest('git is not on PATH')

    def build(self, fixture: type[unittest.TestCase]) -> tuple[pathlib.Path, list[dict[str, Any]]]:
        """Run ``fixture``'s ``setUp``: the directory its temporary directories are under, and the trace's events.

        A class skipped by its decorator, as one needing PyYAML is without it, skips here as :mod:`unittest` skips it.

        """
        if getattr(fixture, '__unittest_skip__', False):
            raise unittest.SkipTest(getattr(fixture, '__unittest_skip_why__', ''))
        tmp = self.enterContext(tempfile.TemporaryDirectory(prefix='lorem-172-'))
        scratch, trace = pathlib.Path(tmp, 'tmp'), pathlib.Path(tmp, 'trace2.json')
        scratch.mkdir()
        case = fixture(unittest.TestLoader().getTestCaseNames(fixture)[0])
        self.addCleanup(case.doCleanups)
        run = subprocess.run

        def traced(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[Any]:
            env = kwargs.get('env')
            kwargs['env'] = dict(os.environ if env is None else env, GIT_TRACE2_EVENT=str(trace))
            return run(*args, **kwargs)

        with mock.patch.object(tempfile, 'tempdir', str(scratch)), mock.patch.object(subprocess, 'run', traced):
            case.setUp()
        lines = trace.read_text(encoding='utf-8').splitlines() if trace.exists() else []
        return scratch, [json.loads(line) for line in lines]

    def check(self, module: ModuleType) -> tuple[dict[str, bool], list[list[str]]]:
        """Check what ``module``'s fixtures build: whether each repository, by path, is bare, and each git
        process the trace saw start, by its ``argv``."""
        built: dict[str, bool] = {}
        starts: list[list[str]] = []
        skipped: list[str] = []
        for fixture in fixtures(module):
            try:
                scratch, events = self.build(fixture)
            except unittest.SkipTest as error:
                skipped.append(f'{fixture.__name__}: {error}')
                continue
            repositories = git_dirs(scratch)
            for git_dir in repositories:
                # Past the fixture's own temporary directory, whose name is random.
                name = f'{fixture.__name__}: {"/".join(git_dir.relative_to(scratch).parts[1:])}'
                built[name] = setting(git_dir, 'core.bare', True) == 'true'
                for key, value in (SETTINGS | BARE_SETTINGS if built[name] else SETTINGS).items():
                    with self.subTest(repository=name, key=key):
                        self.assertEqual(setting(git_dir, key, value), str(value).lower())
            if not repositories:
                continue
            with self.subTest(fixture=fixture.__name__):
                started = [event['argv'] for event in events if event.get('event') == 'start']
                self.assertTrue(started, 'the trace saw no git process start')
                starts.extend(started)
                maintenance = [event['argv'] for event in events if event.get('event') == 'child_start'
                               and {'maintenance', 'gc'} & set(event.get('argv', ()))]
                self.assertEqual(maintenance, [], 'git started automatic maintenance')
        if not built:
            if len(skipped) == len(fixtures(module)):
                self.skipTest('; '.join(skipped))
            self.fail(f'no fixture in {module.__name__} builds a git repository, so this pins nothing')
        return built, starts

    def test_the_ci_release_scripts_fixtures(self) -> None:
        """Only :class:`TestReleaseTags` builds any: a clone and its bare ``origin``, which takes a push."""
        built, starts = self.check(test_ci_release_scripts)
        self.assertEqual(built, {'TestReleaseTags: clone/.git': False, 'TestReleaseTags: origin.git': True})
        self.assertTrue(any('receive-pack' in ' '.join(argv) for argv in starts),
                        'the trace never reached receive-pack')

    def test_the_classify_changes_fixtures(self) -> None:
        """Only :class:`TestTheScript` builds one, and not bare: the script diffs the commits made in it."""
        built, _ = self.check(test_classify_changes)
        self.assertEqual(built, {'TestTheScript: repo/.git': False})

    def test_the_pages_versions_fixtures(self) -> None:
        """Only :class:`TestTheScript` builds one, and not bare: the script reads its tags by ``ls-remote``."""
        built, _ = self.check(test_pages_versions)
        self.assertEqual(built, {'TestTheScript: repo/.git': False})

    def test_the_sync_develop_script_fixtures(self) -> None:
        """Only :class:`TestTheMerge` builds any: a bare ``origin``, which takes the pushes, and two clones."""
        built, starts = self.check(test_sync_develop_script)
        self.assertEqual(built, {'TestTheMerge: origin.git': True, 'TestTheMerge: seed/.git': False,
                                 'TestTheMerge: develop/.git': False})
        self.assertTrue(any('receive-pack' in ' '.join(argv) for argv in starts),
                        'the trace never reached receive-pack')

    # Its one builder copies .github/ and needs PyYAML; without either the other fixtures run and build nothing,
    # which fails the check.
    @unittest.skipUnless(_workflows.WORKFLOWS.is_dir(), '.github/ is not shipped in the source distribution')
    @unittest.skipUnless(_workflows.HAS_YAML, _workflows.NO_YAML)
    def test_the_update_python_versions_cli_fixtures(self) -> None:
        """Only :class:`TestTheCommands` builds any: a working tree and the bare ``origin`` it pushes to."""
        built, starts = self.check(test_update_python_versions_cli)
        self.assertEqual(built, {'TestTheCommands: origin.git': True, 'TestTheCommands: tree/.git': False})
        self.assertTrue(any('receive-pack' in ' '.join(argv) for argv in starts),
                        'the trace never reached receive-pack')


class TestEveryBuilderIsChecked(unittest.TestCase):
    """A test module whose git commands make a repository is one of :data:`MODULES`, so its fixtures are
    checked above."""

    def test_every_module_that_builds_one_is_listed(self) -> None:
        listed = {pathlib.Path(module.__file__).resolve().relative_to(ROOT).as_posix() for module in MODULES}
        # Past this module, whose probes below hold each form as text.
        here = pathlib.Path(__file__).resolve().relative_to(ROOT).as_posix()
        found = []
        for path in sorted((ROOT / 'tests').rglob('test_*.py')):
            name, text = path.relative_to(ROOT).as_posix(), path.read_text(encoding='utf-8')
            if name != here and MAKER_WORDS.search(text) and builds_repositories(ast.parse(text, filename=name)):
                found.append(name)
        # Not vacuous: each listed module makes its repositories itself, so the scan sees it.
        self.assertLessEqual(listed, set(found))
        for name in found:
            with self.subTest(module=name):
                self.assertIn(name, listed | set(NOT_BUILDERS))
        for name in NOT_BUILDERS:
            with self.subTest(module=name):
                self.assertIn(name, found, 'no longer flagged, so it leaves NOT_BUILDERS')

    def test_the_check_sees_each_form(self) -> None:
        """Each form a git command making a repository takes, and nothing else."""
        for source, builds in (("git('init', str(path))", True),
                               ("run_git('init', '-q', str(path))", True),
                               ("self.git(self.tmp, 'init', '--quiet', '--bare', str(origin))", True),
                               ("subprocess.run(['git', *['init', '-q'], str(path)])", True),
                               ("subprocess.run([GIT, 'worktree', 'add', str(path)])", True),
                               ("subprocess.run('git init x', shell=True)", True),
                               ("subprocess.run(f'git -C {root} clone {url}', shell=True)", True),
                               ('"""Runs ``git init x``."""', False),
                               ("digit('init')", False),
                               ("subprocess.run('git log --grep=init', shell=True)", False)):
            with self.subTest(source=source):
                self.assertIs(bool(MAKER_WORDS.search(source)) and builds_repositories(ast.parse(source)), builds)


if __name__ == '__main__':
    unittest.main()
