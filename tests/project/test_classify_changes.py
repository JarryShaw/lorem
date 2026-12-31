# -*- coding: utf-8 -*-
"""#137: :file:`util/classify_changes.py` tells docs-only and test-only diffs from code.

Its outputs decide which legs run, so every doubt is code. Pinned here: what each
kind of path is, beyond the paths
:class:`~tests.project.test_ci_scripts.ClassifyChangesTest` pins on every leg, and
the script run as the ``changes`` jobs run it, in a throwaway repository whose
``HEAD`` is a commit on top of its parent.

The directories it names are checked only in a tree that ships :file:`.github/`,
which the source distribution does not; the rest needs ``git`` alone.

"""

from __future__ import annotations

#: Test tier (#172): drives util/classify_changes.py, which runs on the runner image's python3 alone.
__tier__ = 'LATEST'

import os
import pathlib
import subprocess  # nosec: B404
import sys
import tempfile
import unittest

from tests import _workflows
from tests.project.test_codeql_analysis import load_classifier
from tests.project.test_sync_develop_script import MAINTENANCE

ROOT = _workflows.ROOT
SCRIPT = ROOT / 'util' / 'classify_changes.py'

classify_changes = load_classifier()


class TestKinds(unittest.TestCase):
    """Each path's kind."""

    def test_each_path_is_docs_a_test_or_code(self) -> None:
        """A Markdown file is docs only outside the code directories, and every file under :file:`tests/` a test."""
        cases = {
            'CONTRIBUTING.md': 'docs',
            'docs/source/conf.py': 'docs',
            'docs/Makefile': 'docs',
            'tests/test_lorem_unit.py': 'test',
            'tests/project/python_versions_fixtures/release-cycle.json': 'test',
            'tests/project/test_classify_changes.py': 'test',
            'tests/notes.md': 'test',
            '.github/PULL_REQUEST_TEMPLATE.md': 'code',
            '.github/workflows/unit-tests.yml': 'code',
            'lorem/README.md': 'code',
            'util/classify_changes.py': 'code',
            'Makefile': 'code',
            'conda/lorem/meta.yaml': 'code',
            'doc/index.rst': 'code',
        }
        for path, expected in cases.items():
            with self.subTest(path=path):
                self.assertEqual(classify_changes.kind(path), expected)

    def test_the_directories_it_names_exist(self) -> None:
        """A move of one of them has to move it here too, or its files turn into code."""
        if not _workflows.WORKFLOWS.is_dir():
            self.skipTest('.github/ is not shipped in the source distribution')
        for directory in (classify_changes.DOCS_DIR, classify_changes.TEST_DIR, *classify_changes.CODE_DIRS):
            with self.subTest(directory=directory):
                self.assertTrue((ROOT / directory).is_dir())


class TestTheScript(unittest.TestCase):
    """The script, run by path in a throwaway repository, as the step runs it."""

    def setUp(self) -> None:
        self.root = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(prefix='lorem-137-classify-')))
        self.repo = self.root / 'repo'
        home = self.root / 'home'
        home.mkdir()
        self.env = {'PATH': os.environ.get('PATH', ''), 'HOME': str(home), 'GIT_CONFIG_NOSYSTEM': '1',
                    'GIT_AUTHOR_NAME': 'lorem', 'GIT_AUTHOR_EMAIL': 'jarryshaw@icloud.com',
                    'GIT_COMMITTER_NAME': 'lorem', 'GIT_COMMITTER_EMAIL': 'jarryshaw@icloud.com', 'LC_ALL': 'C'}
        self.git('init', '-q', str(self.repo), cwd=self.root)
        # No automatic maintenance, whose detached repack can outlive the test and race its cleanup.
        for key, value in MAINTENANCE.items():
            self.git('config', key, value)
        for path in ('README.md', 'docs/index.rst', 'lorem/__init__.py', 'tests/test_lorem_unit.py'):
            self.write(path, 'x\n')
        self.commit('base')

    def git(self, *args: str, cwd: pathlib.Path | None = None) -> str:
        result = subprocess.run(['git', '-c', 'commit.gpgsign=false', *args],  # nosec: B603 B607
                                cwd=cwd or self.repo, env=self.env, capture_output=True, text=True, check=False,
                                timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def write(self, path: str, text: str) -> None:
        file = self.repo / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding='utf-8')

    def commit(self, message: str) -> None:
        self.git('add', '-A')
        self.git('commit', '-qm', message)

    def classify(self, own_pr: str | None = 'true') -> tuple[dict[str, str], str]:
        """The step's outputs, and what it printed."""
        output = self.root / 'github-output'
        output.write_text('', encoding='utf-8')
        env = dict(self.env, GITHUB_OUTPUT=str(output))
        if own_pr is not None:
            env['OWN_PR'] = own_pr
        result = subprocess.run([sys.executable, '-B', str(SCRIPT)], cwd=self.repo, env=env,  # nosec: B603
                                capture_output=True, text=True, check=False, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return dict(line.split('=', 1) for line in output.read_text(encoding='utf-8').splitlines()), result.stdout

    def test_a_docs_only_diff(self) -> None:
        self.write('README.md', 'y\n')
        self.write('docs/index.rst', 'y\n')
        self.commit('docs')
        self.assertEqual(self.classify()[0], {'code': 'false', 'test-only': 'false'})

    def test_a_test_only_diff(self) -> None:
        self.write('tests/test_lorem_unit.py', 'y\n')
        self.write('README.md', 'y\n')
        self.commit('tests')
        self.assertEqual(self.classify()[0], {'code': 'true', 'test-only': 'true'})

    def test_a_code_diff(self) -> None:
        self.write('tests/test_lorem_unit.py', 'y\n')
        self.write('lorem/__init__.py', 'y\n')
        self.commit('code')
        self.assertEqual(self.classify()[0], {'code': 'true', 'test-only': 'false'})

    def test_moving_code_under_docs_is_code(self) -> None:
        self.git('mv', 'lorem/__init__.py', 'docs/__init__.py')
        self.commit('move')
        self.assertEqual(self.classify()[0], {'code': 'true', 'test-only': 'false'})

    def test_a_name_with_whitespace_is_one_path(self) -> None:
        # NOTE: Windows refuses a newline in a file name, so there the name has spaces alone.
        self.write('docs/a b c.rst' if os.name == 'nt' else 'docs/a b\nc.rst', 'y\n')
        self.commit('odd name')
        outputs, printed = self.classify()
        self.assertEqual(outputs, {'code': 'false', 'test-only': 'false'})
        self.assertIn('1 changed files', printed)

    def test_any_other_run_is_code_without_reading_the_diff(self) -> None:
        self.write('README.md', 'y\n')
        self.commit('docs')
        for own_pr in ('false', '', None):
            with self.subTest(own_pr=own_pr):
                outputs, printed = self.classify(own_pr)
                self.assertEqual(outputs, {'code': 'true', 'test-only': 'false'})
                self.assertIn("Not this workflow's own pull_request run", printed)

    def test_a_diff_it_cannot_list_is_code(self) -> None:
        """The first commit has no parent, so ``HEAD^1`` does not resolve."""
        outputs, printed = self.classify()
        self.assertEqual(outputs, {'code': 'true', 'test-only': 'false'})
        self.assertIn('::warning title=Could not list the changed files::git diff exited 128', printed)
        # Escaped, so the one command carries git's whole stderr and the closing sentence.
        warning = next(line for line in printed.splitlines() if line.startswith('::warning'))
        self.assertIn('%0A', warning)
        self.assertTrue(warning.endswith('. Treating the diff as code.'))

    def test_an_empty_diff_is_code(self) -> None:
        """A ``HEAD`` that adds nothing to its parent lists no file, which is code too."""
        self.git('commit', '-q', '--allow-empty', '-m', 'nothing')
        outputs, printed = self.classify()
        self.assertEqual(outputs, {'code': 'true', 'test-only': 'false'})
        self.assertIn('::warning title=Could not list the changed files::git diff exited 0 with 0 files', printed)


if __name__ == '__main__':
    unittest.main()
