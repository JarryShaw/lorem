# -*- coding: utf-8 -*-
"""#137: CodeQL scans the merge commit, everything but :file:`tests`, and skips a light pull request.

* :class:`TestTheTriggers`: a push to ``main`` or ``develop``, a pull request into
  either, and the weekly schedule. Only the pull request has a path filter: it
  skips every diff :file:`util/classify_changes.py` calls docs or tests, and
  Markdown anywhere, and nothing that is code. No ruleset requires a check of
  this workflow, so a run the filter never starts holds nothing pending.
* :class:`TestTheJob`: ``analyze`` scans the commit it checked out, with no
  ``git checkout HEAD^2`` step, which CodeQL warns is no longer necessary, in
  every language CodeQL detects; only a pull request's runs supersede each other;
  and the ``github/codeql-action`` steps share one release, since a later step
  refuses a configuration a different version wrote.
* :class:`TestTheConfig`: ``Initialize CodeQL`` reads
  :file:`.github/codeql/codeql-config.yml`, which ignores :file:`tests` and sets
  nothing else, so every query runs over every other path.

The source distribution ships no :file:`.github/`, so every test skips there, as
it does without PyYAML.

"""

from __future__ import annotations

#: Test tier (#172): reads the CodeQL workflow and its config, a question about the tree.
__tier__ = 'LATEST'

import importlib.util
import re
import unittest
from typing import TYPE_CHECKING

from tests import _workflows

if TYPE_CHECKING:
    from types import ModuleType
    from typing import Any

ROOT = _workflows.ROOT
NAME = 'codeql-analysis.yml'
CONFIG = '.github/codeql/codeql-config.yml'
#: The pull request's ``paths-ignore``.
FILTER = ['docs/**', 'tests/**', '**.md']
ANALYZE = {'actions': 'read', 'contents': 'read', 'security-events': 'write'}
#: The codeql-action steps, in the order ``analyze`` runs them.
CODEQL_STEPS = {'Initialize CodeQL': 'init', 'Autobuild': 'autobuild', 'Perform CodeQL Analysis': 'analyze'}
#: Paths a pull request may change alone without a scan.
LIGHT = ('docs/source/index.rst', 'docs/source/conf.py', 'README.md', 'CONTRIBUTING.md',
         '.github/PULL_REQUEST_TEMPLATE.md', 'tests/test_lorem_unit.py', 'tests/project/test_codeql_analysis.py',
         'tests/project/issue_pr_roles_fixtures/kinds.json')
#: Paths whose change is scanned.
SCANNED = ('lorem/__init__.py', 'lorem/py.typed', 'util/codeql_report.py',
           '.github/workflows/codeql-analysis.yml', '.github/codeql/codeql-config.yml', 'pyproject.toml',
           'Makefile', 'conda/lorem/meta.yaml', 'documentation.py', 'testsuite/x.py')


def load_classifier() -> ModuleType:
    """:file:`util/classify_changes.py`, which is a script and not a package."""
    spec = importlib.util.spec_from_file_location('classify_changes', ROOT / 'util' / 'classify_changes.py')
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def workflow() -> dict[str, Any]:
    if not _workflows.WORKFLOWS.is_dir():
        raise unittest.SkipTest('.github/ is not shipped in the source distribution')
    return _workflows.load(NAME)


def config() -> dict[str, Any]:
    workflow()
    return _workflows.loads((ROOT / CONFIG).read_text(encoding='utf-8'))


def pattern(glob: str) -> re.Pattern[str]:
    """A ``paths-ignore`` entry as GitHub matches it: ``**`` crosses ``/``, ``*`` does not."""
    if re.search(r'[?+\[\]!]', glob):
        raise ValueError(f'{glob!r} uses a filter character this test does not model')
    parts = (re.escape(part).replace(r'\*', '[^/]*') for part in glob.split('**'))
    return re.compile('.*'.join(parts))


def ignored(path: str, globs: list[str]) -> bool:
    """Whether a pull request changing ``path`` alone skips the scan."""
    return any(pattern(glob).fullmatch(path) for glob in globs)


class TestTheTriggers(unittest.TestCase):
    """When the scan runs."""

    def test_push_pull_request_and_schedule(self) -> None:
        on = workflow()['on']
        self.assertEqual(sorted(on), ['pull_request', 'push', 'schedule'])
        self.assertEqual(on['push'], {'branches': ['main', 'develop']})
        self.assertEqual(on['pull_request'], {'branches': ['main', 'develop'], 'paths-ignore': FILTER})
        self.assertEqual(on['schedule'], [{'cron': '0 2 * * 6'}])

    def test_the_filter_skips_docs_tests_and_markdown_alone(self) -> None:
        globs = workflow()['on']['pull_request']['paths-ignore']
        for path in LIGHT:
            with self.subTest(path=path):
                self.assertTrue(ignored(path, globs))
        for path in SCANNED:
            with self.subTest(path=path):
                self.assertFalse(ignored(path, globs))

    def test_every_path_the_classifier_calls_light_is_skipped(self) -> None:
        """So the filter follows :data:`DOCS_DIR` and :data:`TEST_DIR` wherever they move."""
        classifier = load_classifier()
        globs = workflow()['on']['pull_request']['paths-ignore']
        self.assertIn(classifier.DOCS_DIR + '**', globs)
        self.assertIn(classifier.TEST_DIR + '**', globs)
        for path in (*LIGHT, *SCANNED, classifier.DOCS_DIR + 'source/conf.py'):
            if classifier.kind(path) != 'code':
                with self.subTest(path=path):
                    self.assertTrue(ignored(path, globs))

    def test_the_pattern_model(self) -> None:
        self.assertTrue(ignored('a/b/c.md', ['**.md']))
        self.assertTrue(ignored('docs/a/b.rst', ['docs/**']))
        self.assertFalse(ignored('docs/a/b.rst', ['docs/*']))
        self.assertFalse(ignored('src/docs/a.rst', ['docs/**']))
        self.assertFalse(ignored('a.mdx', ['**.md']))
        with self.assertRaises(ValueError):
            pattern('docs/[ab]/**')


class TestTheJob(unittest.TestCase):
    """``analyze`` itself."""

    def test_it_scans_the_commit_it_checked_out(self) -> None:
        steps = workflow()['jobs']['analyze']['steps']
        self.assertEqual([step.get('name') for step in steps], ['Checkout repository', *CODEQL_STEPS])
        checkout = steps[0]
        self.assertTrue(_workflows.pinned(checkout['uses'], 'actions/checkout'))
        # No `fetch-depth` or `ref`: the merge commit, which CodeQL analyses as it stands.
        self.assertEqual(checkout['with'], {'persist-credentials': False})
        for step in steps:
            with self.subTest(step=step.get('name')):
                self.assertNotIn('run', step)

    def test_it_scans_every_language_detected(self) -> None:
        """No ``languages:`` input, so ``Initialize CodeQL`` scans what it detects: ``python, actions`` here.

        A ``languages:`` list narrows that; ``python`` alone leaves the workflows unscanned.

        """
        steps = workflow()['jobs']['analyze']['steps']
        [init] = [step for step in steps if step.get('name') == 'Initialize CodeQL']
        self.assertIn('config-file', init['with'])
        for step in steps:
            with self.subTest(step=step.get('name')):
                self.assertNotIn('languages', step.get('with') or {})

    def test_its_permissions(self) -> None:
        spec = workflow()
        self.assertEqual(spec['permissions'], {})
        self.assertEqual(spec['jobs']['analyze']['permissions'], ANALYZE)
        for job_id, job in spec['jobs'].items():
            with self.subTest(job=job_id):
                self.assertIn('permissions', job)
        self.assertNotIn('needs', spec['jobs']['analyze'])

    def test_only_a_pull_requests_runs_are_superseded(self) -> None:
        """GitHub cancels a *pending* run whenever a newer one joins its group, so a push keys on its run."""
        self.assertEqual(workflow()['concurrency'], {
            'group': "codeql-${{ github.event_name == 'pull_request' && github.ref || github.run_id }}",
            'cancel-in-progress': "${{ github.event_name == 'pull_request' }}",
        })

    def test_the_codeql_steps_share_one_release(self) -> None:
        steps = {step.get('name'): step for step in workflow()['jobs']['analyze']['steps']}
        for name, part in CODEQL_STEPS.items():
            with self.subTest(step=name):
                self.assertTrue(_workflows.pinned(steps[name]['uses'], f'github/codeql-action/{part}'))
        text = (_workflows.WORKFLOWS / NAME).read_text(encoding='utf-8')
        pins = {(match['sha'], match['version']) for match in _workflows.PINNED.finditer(text)
                if match['action'].startswith('github/codeql-action/')}
        self.assertEqual(len(pins), 1, pins)


class TestTheConfig(unittest.TestCase):
    """:file:`tests` left out, and no other filter on the scan."""

    def test_the_init_step_reads_it(self) -> None:
        [step] = [entry for entry in workflow()['jobs']['analyze']['steps']
                  if entry.get('name') == 'Initialize CodeQL']
        self.assertEqual(step.get('with'), {'config-file': f'./{CONFIG}'})
        self.assertTrue((ROOT / CONFIG).is_file())

    def test_no_other_step_passes_a_config(self) -> None:
        """An inline ``config`` would take precedence over the file."""
        for entry in workflow()['jobs']['analyze']['steps']:
            with self.subTest(step=entry.get('name')):
                self.assertNotIn('config', entry.get('with') or {})
                if entry.get('name') != 'Initialize CodeQL':
                    self.assertNotIn('config-file', entry.get('with') or {})

    def test_only_the_tests_are_ignored(self) -> None:
        self.assertEqual(config()['paths-ignore'], ['tests'])

    def test_every_query_still_runs(self) -> None:
        self.assertEqual(sorted(config()), ['name', 'paths-ignore'])


if __name__ == '__main__':
    unittest.main()
