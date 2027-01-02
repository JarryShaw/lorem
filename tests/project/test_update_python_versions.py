# -*- coding: utf-8 -*-
"""#137: :file:`util/update_python_versions.py`'s rules, and what it reads the runners from.

* :class:`TestTheRules` recomputes the tiers from the sources saved under
  :file:`tests/project/python_versions_fixtures/`, DictDumper's trimmed copy of the
  live sources with releases of the end-of-life versions lorem keeps as KTLO
  added, in a scratch tree. Nothing is fetched.
* :class:`TestTheImageTableAndTheLabels` reads the runner-images table, the
  labels the workflows install the tiers on, and the contexts the rulesets
  require.

:mod:`tests.project.test_cron_python_versions` pins the workflow that runs the script,
and :mod:`tests.project.test_ci_python_versions` its tier file and prose. The scratch
tree copies :file:`.github/`, which the source distribution does not ship, so each
test reading it skips there, as each reading the workflows does without PyYAML.
Ported from DictDumper's.

"""

from __future__ import annotations

#: Test tier (#172): drives the tier updater on a scratch copy of the tree, a question about the tree.
__tier__ = 'LATEST'

import copy
import pathlib
import re
import shutil
import tempfile
import textwrap
import tomllib
import unittest
from typing import TYPE_CHECKING
from unittest import mock

from tests import _workflows
from tests.project.test_ci_python_versions import writable_copy
from tests.project.test_cron_python_versions import ROOT, checkout, upv

if TYPE_CHECKING:
    from typing import Any

FIXTURES = pathlib.Path(__file__).with_name('python_versions_fixtures')

#: The tier file the scratch tree starts from, which the fixtures leave as it is: KTLO
#: CPythons on ``ubuntu-latest`` and on older images, with a comment and an inline one
#: the rewrite keeps.
TIER_TEXT = textwrap.dedent('''\
    # A comment the rewrite keeps.

    latest = "3.15"

    [versions.cpython]
    "3.7" = { tier = "ktlo", runner = "ubuntu-22.04" }
    "3.8" = { tier = "ktlo", runner = "ubuntu-24.04" }
    "3.9" = { tier = "ktlo", runner = "ubuntu-24.04" }
    "3.10" = { tier = "ktlo" }
    "3.11" = { tier = "supported" }
    "3.12" = { tier = "supported" } # kept
    "3.13" = { tier = "supported" }
    "3.14" = { tier = "supported" }
    "3.15" = { tier = "supported" }

    [versions.pypy]
    "pypy3.8" = { tier = "ktlo" }
    "pypy3.9" = { tier = "ktlo" }
    "pypy3.10" = { tier = "ktlo" }
    "pypy3.11" = { tier = "ktlo" }
    "pypy3.12" = { tier = "supported" }
''')
#: Every build target the scratch tree's labels mean: the live workflows'
#: ``ubuntu-latest``, and :meth:`_Tree.on_macos`'s ``macos-latest``.
TARGETS = (('linux', '26.04', 'x64'), ('darwin', None, 'arm64'))
#: The error :func:`required_contexts` refuses a compatibility job by.
NO_MATRIX = '{} {} names its legs from no matrix the tier file writes'.format(*upv.REQUIRED_JOB)


class _Tree(unittest.TestCase):
    """A scratch tree: the live workflows and prose, restating :data:`TIER_TEXT`, and the fixtures' sources."""

    def setUp(self) -> None:
        checkout()
        self.tmp = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(prefix='lorem-137-')))
        self.root = self.tmp / 'tree'
        writable_copy(_workflows.WORKFLOWS, self.root / upv.WORKFLOW_DIR)
        (self.root / upv.TIER_FILE).write_text(TIER_TEXT, encoding='utf-8', newline='')
        shutil.copyfile(ROOT / upv.TEMPLATE, self.root / upv.TEMPLATE)
        # The live prose, regenerated to restate TIER_TEXT, so the tree agrees with itself.
        facts = upv.make_facts(upv.pv.load(self.root / upv.TIER_FILE))
        for path in upv.TARGETS:
            if path != upv.TIER_FILE:
                (self.root / path).parent.mkdir(parents=True, exist_ok=True)
                text, problems = upv.regenerate(path, (ROOT / path).read_text(encoding='utf-8'), facts)
                self.assertEqual(problems, [])
                (self.root / path).write_text(text, encoding='utf-8', newline='')
        self.sources = upv.parse_sources(upv.read_sources(FIXTURES))

    def status(self, version: str, status: str) -> None:
        self.sources['release-cycle'][version]['status'] = status

    def on_macos(self) -> None:
        """A job installing a matrix leg on ``macos-latest``, which no live workflow has."""
        (self.root / upv.WORKFLOW_DIR / 'macos.yml').write_text(textwrap.dedent('''\
            on: push
            jobs:
              test:
                runs-on: macos-latest
                strategy:
                  matrix:
                    python-version: ['3.15']
                steps:
                  - uses: actions/setup-python@v6
                    with:
                      python-version: ${{ matrix.python-version }}
            '''), encoding='utf-8', newline='')

    def build(self, version: str, stable: bool = True, targets: tuple[Any, ...] = TARGETS) -> None:
        """A setup-python release of ``version`` for each of ``targets``, newest first."""
        files = [{'platform': platform, 'platform_version': image, 'arch': arch} if image else
                 {'platform': platform, 'arch': arch} for platform, image, arch in targets]
        self.sources['manifest'].insert(0, {'version': version, 'stable': stable, 'files': files})

    def drop_builds(self, minor: str, platform: str, image: str | None = None) -> None:
        """Drop ``minor``'s builds for ``platform``, or for its ``image`` alone."""
        for release in self.sources['manifest']:
            if release['version'].startswith(minor + '.'):
                release['files'] = [file for file in release['files'] if file['platform'] != platform or
                                    image not in (None, file.get('platform_version'))]

    def pypy(self, pypy_version: str, python: str, stable: bool = True) -> None:
        self.sources['pypy'].insert(0, {'pypy_version': pypy_version, 'python_version': python, 'stable': stable,
                                        'files': [{'platform': 'linux', 'arch': 'x64'}]})

    def plan(self) -> tuple[dict[str, Any], dict[str, str]]:
        return upv.compute_plan(self.root, copy.deepcopy(self.sources))

    def notes(self, plan: dict[str, Any], kind: str) -> list[str]:
        return [note['text'] for note in plan['notes'] if note['kind'] == kind]


@unittest.skipUnless(_workflows.HAS_YAML, _workflows.NO_YAML)
class TestTheRules(_Tree):
    """Each source change moves the tiers, the prose and the required contexts as the script's docstring says."""

    def test_the_fixtures_change_nothing(self) -> None:
        plan, texts = self.plan()
        self.assertEqual((plan['changes'], plan['changed_files'], texts), ([], [], {}))
        self.assertEqual(plan['latest'], ['3.15', '3.15'])
        self.assertEqual(plan['required'], {'remove': [], 'add': []})
        self.assertEqual((plan['renamed'], plan['added'], plan['removed'], plan['retire']), ([], [], [], []))
        self.assertEqual(plan['title'],
                         'ci(python): regenerate the prose that restates the Python version tiers (#137)')
        # 3.16 is still a feature branch, with an alpha build.
        self.assertEqual(self.notes(plan, 'held'), ['3.16 (python.org status `feature`, and setup-python has a '
                                                    'build) is a pre-release, which no workflow runs, so it is not '
                                                    'written'])
        self.assertEqual([note['kind'] for note in plan['notes']], ['held'])

    def test_a_tier_file_without_a_final_newline_is_not_changed(self) -> None:
        """Its last line, unchanged, is kept as it stands, in LF and in CRLF."""
        for ending in ('\n', '\r\n'):
            with self.subTest(ending=ending):
                text = TIER_TEXT.replace('\n', ending).removesuffix(ending)
                (self.root / upv.TIER_FILE).write_bytes(text.encode('utf-8'))
                plan, texts = self.plan()
                self.assertEqual((plan['changes'], plan['changed_files'], texts), ([], [], {}))

    def test_a_new_bugfix_branch_with_its_builds_joins_and_becomes_latest(self) -> None:
        self.status('3.16', 'bugfix')
        self.build('3.16.0')
        plan, texts = self.plan()
        self.assertEqual([(c['version'], c['before'], c['after']) for c in plan['changes']],
                         [('3.16', None, {'tier': 'supported'})])
        self.assertEqual(plan['latest'], ['3.15', '3.16'])
        self.assertEqual(plan['title'], 'ci(python): 3.16 joins the supported tier, latest moves to 3.16 (#137)')
        self.assertEqual(plan['required'], {'remove': [], 'add': ['Compat Python 3.16']})
        self.assertEqual(plan['changed_files'], sorted(upv.TARGETS))
        self.assertEqual(plan['notes'], [])
        old = TIER_TEXT.splitlines(keepends=True)
        new = texts[upv.TIER_FILE].splitlines(keepends=True)
        end = old.index('"3.15" = { tier = "supported" }\n') + 1
        self.assertEqual(new, [line.replace('"3.15"', '"3.16"') if line.startswith('latest') else line
                               for line in old[:end]] + ['"3.16" = { tier = "supported" }\n'] + old[end:])
        self.assertIn('CI blocks on CPython 3.11 through 3.16 and PyPy 3.12, and\ntests CPython 3.7 through 3.10 '
                      'and PyPy 3.8 through 3.11 without blocking.', texts['SECURITY.md'])
        # The KTLO sentence breaks across a line; the break and the indent stay.
        process = texts['docs/source/contributing/conventions/process.rst']
        self.assertIn('holds the Pythons that are not end-of-life, CPython 3.11 to 3.16 and PyPy 3.12.', process)
        self.assertIn('runs the end-of-life Pythons,\n   CPython 3.7 to 3.10 and PyPy 3.8 to 3.11.', process)
        self.assertIn('"Programming Language :: Python :: 3.15",\n    "Programming Language :: Python :: 3.16",\n',
                      texts['pyproject.toml'])
        self.assertIn('[e.g. 3.16, 3.14, 3.11]', texts['.github/ISSUE_TEMPLATE/bug_report.md'])
        self.assertTrue(upv.commit_message(plan).endswith(f'\n\n{upv.TRAILER}: {plan["fingerprint"]}\n'))

    def test_a_new_branch_waits_for_a_stable_build_on_every_label(self) -> None:
        self.on_macos()
        self.status('3.16', 'bugfix')
        self.build('3.16.0', targets=TARGETS[:1])
        plan, _ = self.plan()
        self.assertEqual((plan['changes'], plan['changed_files']), ([], []))
        [held] = self.notes(plan, 'held')
        self.assertIn('3.16 (python.org status `bugfix`) is not added until setup-python has a stable build of it '
                      'for darwin arm64', held)

    def test_a_listed_version_without_a_build_stays_and_warns(self) -> None:
        self.on_macos()
        self.drop_builds('3.12', 'darwin')
        plan, _ = self.plan()
        self.assertEqual(plan['changes'], [])
        self.assertEqual(self.notes(plan, 'warning'),
                         ['setup-python has no stable build of supported 3.12 for darwin arm64'])

    def test_an_end_of_life_branch_moves_to_ktlo(self) -> None:
        """An end-of-life version stays KTLO (#185): on ``ubuntu-latest`` while setup-python builds it there, else
        on the newest hosted Ubuntu image that has a build; with none, it leaves CI."""
        self.status('3.11', 'end-of-life')
        plan, texts = self.plan()
        [change] = plan['changes']
        self.assertEqual((change['version'], change['before'], change['after']),
                         ('3.11', {'tier': 'supported'}, {'tier': 'ktlo'}))
        self.assertEqual(change['reason'], 'end-of-life; setup-python builds it for `ubuntu-latest`')
        self.assertEqual(plan['title'], 'ci(python): 3.11 moves to KTLO (#137)')
        self.assertEqual(plan['required'], {'remove': ['Compat Python 3.11'], 'add': []})
        self.assertIn(['Compat Python 3.11', 'Compat Python 3.11 (KTLO)'], plan['renamed'])
        self.assertIn('"3.11" = { tier = "ktlo" }\n', texts[upv.TIER_FILE])
        self.assertIn('CI blocks on CPython 3.12 through 3.15 and PyPy 3.12, and\ntests CPython 3.7 through 3.11 '
                      'and PyPy 3.8 through 3.11 without blocking.', texts['SECURITY.md'])
        process = texts['docs/source/contributing/conventions/process.rst']
        self.assertIn('runs the end-of-life Pythons,\n   CPython 3.7 to 3.11 and PyPy 3.8 to 3.11.', process)
        self.assertIn('[e.g. 3.15, 3.14, 3.12]', texts['.github/ISSUE_TEMPLATE/bug_report.md'])
        # A KTLO version keeps no classifier (#226).
        self.assertNotIn('"Programming Language :: Python :: 3.11",', texts['pyproject.toml'])
        self.assertIn('    "Programming Language :: Python :: 3.12",\n', texts['pyproject.toml'])
        self.assertIn('- 3.11 moves to KTLO (end-of-life; setup-python builds it for `ubuntu-latest`)\n',
                      upv.commit_message(plan))
        self.drop_builds('3.11', 'linux', '26.04')
        [change] = self.plan()[0]['changes']
        self.assertEqual((change['after'], change['reason']),
                         ({'tier': 'ktlo', 'runner': 'ubuntu-24.04'},
                          'end-of-life; setup-python builds it for ubuntu-24.04 but not for every image '
                          '`ubuntu-latest` may mean'))
        self.drop_builds('3.11', 'linux')
        plan, texts = self.plan()
        [change] = plan['changes']
        self.assertEqual((change['version'], change['after'], change['reason']), ('3.11', None,
                         'end-of-life, and setup-python builds it for no hosted Ubuntu image, so it leaves'))
        self.assertNotIn('"3.11"', texts[upv.TIER_FILE])
        self.assertIn('- 3.11 leaves CI (', upv.commit_message(plan))

    def test_a_gap_is_left_for_a_hand_edit(self) -> None:
        """A span cannot say a version in its middle is gone, so the sentence is not rewritten."""
        self.status('3.13', 'end-of-life')
        plan, texts = self.plan()
        self.assertEqual(sorted(note.split(':')[0] for note in self.notes(plan, 'manual')),
                         ['SECURITY.md', 'docs/source/contributing/conventions/process.rst',
                          'docs/source/contributing/conventions/process.rst'])
        self.assertNotIn('SECURITY.md', texts)
        self.assertNotIn('docs/source/contributing/conventions/process.rst', texts)
        self.assertIn(upv.TIER_FILE, texts)

    def test_a_pre_release_without_a_build_is_not_reported(self) -> None:
        """A ``feature`` branch is reported once setup-python has a build of it for every target, and not before."""
        self.sources['manifest'] = [release for release in self.sources['manifest']
                                    if not release['version'].startswith('3.16.')]
        plan, _ = self.plan()
        self.assertEqual(plan['notes'], [])
        self.on_macos()
        self.build('3.16.0a1', stable=False, targets=TARGETS[:1])
        plan, _ = self.plan()
        self.assertEqual(plan['notes'], [])

    def test_a_prerelease_branch_is_held_as_a_feature_one_is(self) -> None:
        # python.org moves a branch from ``feature`` to ``prerelease`` at its first beta.
        self.status('3.16', 'prerelease')
        plan, _ = self.plan()
        self.assertEqual([note['kind'] for note in plan['notes']], ['held'])
        self.assertIn('3.16 (python.org status `prerelease`, and setup-python has a build) is a pre-release',
                      plan['notes'][0]['text'])
        # The file keeps no pre-release tier, so 3.16 is not written.
        self.assertNotIn('3.16', [change['version'] for change in plan['changes']])

    def test_a_listed_pypy_without_a_stable_build_leaves(self) -> None:
        (self.root / upv.TIER_FILE).write_text(
            TIER_TEXT.replace('"pypy3.8"', '"pypy3.7" = { tier = "ktlo" }\n"pypy3.8"'), encoding='utf-8', newline='')
        plan, _ = self.plan()
        self.assertEqual([(c['version'], c['after'], c['reason']) for c in plan['changes']],
                         [('pypy3.7', None, 'PyPy has no stable Linux x64 build of it')])
        self.assertEqual(plan['title'], 'ci(python): pypy3.7 leaves CI (#137)')

    def test_pypy_follows_its_newest_stable_release(self) -> None:
        """The version a newer release leaves moves to KTLO, as its newest stable build remains."""
        self.pypy('8.2.0', '3.13.1')
        plan, texts = self.plan()
        self.assertEqual([(c['version'], c['after'], c['reason']) for c in plan['changes']], [
            ('pypy3.12', {'tier': 'ktlo'}, 'not in PyPy 8.2.0; its newest stable build is PyPy 8.1.1'),
            ('pypy3.13', {'tier': 'supported'}, 'in PyPy 8.2.0, the newest stable release'),
        ])
        self.assertEqual(plan['required'], {'remove': [], 'add': []})
        self.assertIn('CI blocks on CPython 3.11 through 3.15 and PyPy 3.13, and\ntests CPython 3.7 through 3.10 '
                      'and PyPy 3.8 through 3.12 without blocking.', texts['SECURITY.md'])
        process = texts['docs/source/contributing/conventions/process.rst']
        self.assertIn('holds the Pythons that are not end-of-life, CPython 3.11 to 3.15 and PyPy 3.13.', process)
        self.assertIn('runs the end-of-life Pythons,\n   CPython 3.7 to 3.10 and PyPy 3.8 to 3.12.', process)

    def test_pypy_releases_are_ordered_as_numbers(self) -> None:
        """PyPy 8.10.0 follows 8.9.0, as the newest stable release and as the newest build of its line."""
        # Listed oldest first, so neither is newest by its place.
        self.pypy('8.10.0', '3.13.2')
        self.pypy('8.9.0', '3.13.1')
        plan, _ = self.plan()
        self.assertEqual([(c['version'], c['after'], c['reason']) for c in plan['changes']], [
            ('pypy3.12', {'tier': 'ktlo'}, 'not in PyPy 8.10.0; its newest stable build is PyPy 8.1.1'),
            ('pypy3.13', {'tier': 'supported'}, 'in PyPy 8.10.0, the newest stable release'),
        ])

    def test_a_pypy_pre_release_is_held(self) -> None:
        self.pypy('8.2.0rc1', '3.13.0', stable=False)
        plan, _ = self.plan()
        self.assertEqual(plan['changes'], [])
        self.assertIn('pypy3.13 (only in PyPy 8.2.0rc1, a pre-release) is a pre-release, which no workflow runs, so '
                      'it is not written', self.notes(plan, 'held'))

    def test_a_pypy_pre_release_is_held_once_where_numbered_and_alone(self) -> None:
        """Held once per Python version; not for one a stable release has, nor for a build that is not numbered."""
        self.pypy('8.2.0rc1', '3.13.0', stable=False)
        self.pypy('8.2.0rc2', '3.13.0', stable=False)
        self.pypy('8.2.0rc2', '3.12.16', stable=False)
        self.pypy('nightly', '3.14.0', stable=False)
        plan, _ = self.plan()
        self.assertEqual(plan['changes'], [])
        self.assertEqual([note for note in self.notes(plan, 'held') if note.startswith('pypy')],
                         ['pypy3.13 (only in PyPy 8.2.0rc2, a pre-release) is a pre-release, which no workflow runs, '
                          'so it is not written'])

    def test_what_the_rules_cannot_read_raises(self) -> None:
        """A KTLO version is a listed one too, which python.org must still know."""
        cases = {
            'an unknown status': (lambda: self.status('3.16', 'retired'), "CPython 3.16: unknown status 'retired'"),
            'a listed version python.org does not know': (lambda: self.sources['release-cycle'].pop('3.7'),
                                                          "CPython 3.7 is not in python.org's release cycle"),
            'no stable PyPy': (lambda: self.sources.update(pypy=[]), 'PyPy lists no stable Linux x64 release'),
            'no supported CPython': (lambda: [self.status(f'3.{minor}', 'end-of-life') for minor in range(11, 16)],
                                     'no CPython version would be supported'),
        }
        for label, (change, reason) in cases.items():
            with self.subTest(case=label):
                self.setUp()
                change()
                with self.assertRaisesRegex(ValueError, f'^{re.escape(reason)}$'):
                    self.plan()

    def test_the_fingerprint_is_the_versions_alone(self) -> None:
        versions = {'cpython': {'3.15': {'tier': 'supported'}}, 'pypy': {'pypy3.12': {'tier': 'supported'}}}
        self.assertEqual(upv.fingerprint('3.15', versions), upv.fingerprint('3.15', copy.deepcopy(versions)))
        self.assertNotEqual(upv.fingerprint('3.15', versions), upv.fingerprint('3.15', dict(versions, pypy={})))
        moved = dict(versions, cpython={'3.15': {'tier': 'ktlo', 'runner': 'ubuntu-24.04'}})
        self.assertNotEqual(upv.fingerprint('3.15', versions), upv.fingerprint('3.15', moved))

    def test_no_stable_linux_pypy_release_is_refused_by_name(self) -> None:
        """A stable PyPy with no Linux x64 build, beside a Linux pre-release, leaves none to follow."""
        for platform, arch in (('darwin', 'arm64'), ('linux', 'aarch64'), ('win64', 'x64')):
            with self.subTest(platform=platform, arch=arch):
                self.sources['pypy'] = [{'pypy_version': '8.1.1', 'python_version': '3.12.12', 'stable': True,
                                         'files': [{'platform': platform, 'arch': arch}]},
                                        {'pypy_version': '8.2.0rc1', 'python_version': '3.13.0', 'stable': False,
                                         'files': [{'platform': 'linux', 'arch': 'x64'}]}]
                with self.assertRaisesRegex(ValueError, '^PyPy lists no stable Linux x64 release$'):
                    self.plan()

    def legs_case(self, old: str, new: str) -> None:
        """The compatibility job with ``old`` replaced by ``new``, refused by name."""
        path = self.root / upv.WORKFLOW_DIR / upv.REQUIRED_JOB[0]
        text = path.read_text(encoding='utf-8')
        self.assertEqual(text.count(old), 1)
        path.write_text(text.replace(old, new), encoding='utf-8', newline='')
        with self.assertRaisesRegex(ValueError, f'^{re.escape(NO_MATRIX)}$'):
            self.plan()

    def test_legs_from_a_matrix_the_file_does_not_write_are_refused_by_name(self) -> None:
        """The required contexts are the compatibility legs' names, so a matrix the file does not write is refused
        rather than read as some other list of contexts."""
        self.legs_case("matrix: ${{ fromJSON(needs.changes.outputs.light == 'true' && "
                       'needs.python-versions.outputs.compatibility-supported || '
                       'needs.python-versions.outputs.compatibility) }}', "matrix: {python-version: ['3.15']}")

    def test_legs_named_with_no_leg_are_refused_by_name(self) -> None:
        """A job name with no leg in it would name every leg alike, so it is refused too."""
        self.legs_case('name: Compat Python ${{ matrix.python-version }}', 'name: Compat Python')


class TestTheImageTableAndTheLabels(unittest.TestCase):
    """The runner-images table, and the labels and the required contexts read from the workflows."""

    TABLE = textwrap.dedent('''\
        | Image | Architecture | YAML Label | Included Software |
        | --- | :---: | --- | --- |
        | Ubuntu 26.04<br>badge | x64 | `ubuntu-latest` or `ubuntu-26.04` | [a] |
        | Ubuntu 24.04 | x64 | `ubuntu-24.04` or `odd\\|label` | [b] |
        | Ubuntu Slim | x64 | `ubuntu-slim` | [c] |
        | Ubuntu 28.04 | x64 | `ubuntu-28.04` | [d] |
        | Ubuntu 28.04 Arm64 | arm64 | `ubuntu-28.04-arm` | [g] |
        | macOS 26 Arm64 | arm64 | `macos-latest` | [e] |
        | Windows Server 2025 | x64 | `windows-latest` | [f] |
    ''')

    def test_the_table_reads_as_github_renders_it(self) -> None:
        images = upv.parse_images('# Title\n\nSome prose | with a pipe.\n\n' + self.TABLE)
        self.assertEqual(images[:2], [upv.Image('ubuntu', '26.04', 'x64', ('ubuntu-latest', 'ubuntu-26.04')),
                                      upv.Image('ubuntu', '24.04', 'x64', ('ubuntu-24.04', 'odd|label'))])
        self.assertEqual([image.family for image in images],
                         ['ubuntu', 'ubuntu', 'ubuntu', 'ubuntu', 'macos', 'windows'])
        # A -latest label counts every newer image of its family and architecture.
        self.assertEqual(upv.label_targets('ubuntu-latest', images),
                         [upv.Target('linux', '26.04', 'x64'), upv.Target('linux', '28.04', 'x64')])
        self.assertEqual(upv.label_targets('macos-latest', images), [upv.Target('darwin', None, 'arm64')])
        self.assertEqual(upv.label_targets('odd|label', images), [upv.Target('linux', '24.04', 'x64')])
        # A KTLO version's runner is one of these, newest first: an x64 Ubuntu image's ubuntu-YY.04 label.
        self.assertEqual([label for _, label in upv.runner_images(images, 'x64')],
                         ['ubuntu-28.04', 'ubuntu-26.04', 'ubuntu-24.04'])
        self.assertEqual(upv.cells('| a | b\\|'), ['a', 'b|'])
        self.assertEqual((upv.cells('|a|b|'), upv.cells('| a | b')), (['a', 'b'], ['a', 'b']))
        self.assertEqual(upv.markdown_tables('| a line, not a table\n'), [])
        # Two lines are a table only when the second is its delimiter row, which may end it.
        self.assertEqual(upv.markdown_tables('| a | b |\n| c | d |\n'), [])
        self.assertEqual(upv.markdown_tables('| a | b |\n| --- | --- |\n'), [[['a', 'b']]])
        # Every cell of it a delimiter, and each table its own.
        self.assertEqual(upv.markdown_tables('| a | b |\n| --- | d |\n'), [])
        self.assertEqual(upv.markdown_tables('| a |\n| - |\n| 1 |\n\n| b |\n| - |\n| 2 |\n'),
                         [[['a'], ['1']], [['b'], ['2']]])
        with self.assertRaises(ValueError):
            upv.label_targets('ubuntu-20.04', images)

    def test_a_table_it_cannot_read_raises(self) -> None:
        for text, reason in (('no table here\n', 'has no table with a "YAML Label" column'),
                             ('| Image | YAML Label |\n| --- | --- |\n| Ubuntu 26.04 | `x` |\n',
                              "has columns ['Image', 'YAML Label']"),
                             ('| Image | Architecture | YAML Label |\n| --- | --- | --- |\n'
                              '| macOS 26 | arm64 | `m` |\n', 'lists no Ubuntu image')):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, re.escape(reason)):
                upv.parse_images(text)

    def test_a_version_with_no_number_is_refused_by_name(self) -> None:
        self.assertEqual((upv.numeric('24.04'), upv.numeric('7.3.12rc1')), ((24, 4), (7, 3, 12)))
        with self.assertRaisesRegex(ValueError, '^' + re.escape("not a version: 'abc'") + '$'):
            upv.numeric('abc')

    @unittest.skipUnless(_workflows.HAS_YAML, _workflows.NO_YAML)
    def test_the_live_workflows_install_on_ubuntu(self) -> None:
        """Create Release's and Conda Dry Run's conda legs install no setup-python, and Unit Tests' ``platforms``
        fails no run, so neither's runners count."""
        checkout()
        self.assertEqual(upv.workflow_labels(upv.load_workflows(ROOT)),
                         {'default': ['ubuntu-latest'], 'supported': ['ubuntu-latest'], 'latest': ['ubuntu-latest']})

    def test_a_runner_it_cannot_read_raises(self) -> None:
        setup = [{'uses': 'actions/setup-python@x', 'with': {'python-version': '${{ matrix.python-version }}'}}]
        latest = [{'id': 'v', 'run': upv.SCRIPT_STEP},
                  {'uses': 'actions/setup-python@x', 'with': {'python-version': '${{ steps.v.outputs.latest }}'}}]
        axis = 'w.yml j runs on matrix.os, which is not a literal list'
        nothing = 'found no job installing the tiers, or none installing latest'
        cases = {
            'an expression': ({'runs-on': '${{ inputs.runner }}', 'steps': setup},
                              "w.yml j runs on '${{ inputs.runner }}', which this cannot read"),
            'latest on an expression': ({'runs-on': '${{ inputs.runner }}', 'steps': latest},
                                        "w.yml j installs latest on '${{ inputs.runner }}', which this cannot read"),
            'an os axis from an input': ({'runs-on': '${{ matrix.os }}', 'steps': setup,
                                          'strategy': {'matrix': {'os': '${{ fromJSON(inputs.os) }}'}}}, axis),
            'an os axis holding an expression': ({'runs-on': '${{ matrix.os }}', 'steps': setup, 'strategy': {
                'matrix': {'os': ['ubuntu-latest', '${{ inputs.os }}']}}}, axis),
            'no job installs from the file': ({'runs-on': 'ubuntu-latest', 'steps': [
                {'uses': 'actions/setup-python@x', 'with': {'python-version': '3.13'}}]}, nothing),
            'no job installs latest': ({'runs-on': 'ubuntu-latest', 'steps': setup}, nothing),
            'no job installs the tiers': ({'runs-on': 'ubuntu-latest', 'steps': latest}, nothing),
        }
        for label, (job, reason) in cases.items():
            with self.subTest(case=label), self.assertRaisesRegex(ValueError, f'^{re.escape(reason)}$'):
                upv.workflow_labels({'w.yml': {'jobs': {'j': job}}})

    @staticmethod
    def job(runs_on: str, *versions: str, **spec: Any) -> dict[str, Any]:
        """A job on ``runs_on`` running the script as step ``v``, then a setup-python of each of ``versions``."""
        return {'runs-on': runs_on, **spec, 'steps': [{'id': 'v', 'run': upv.SCRIPT_STEP}, *(
            {'uses': 'actions/setup-python@x', 'with': {'python-version': version}} for version in versions)]}

    def test_latest_counts_where_it_is_installed_but_not_on_a_job_failing_no_run(self) -> None:
        """A matrix leg's job counts failing a run or not, unlike DictDumper's: the KTLO legs run in such a job,
        and a version without ``runner`` needs a build wherever they run."""
        leg, latest = '${{ matrix.python-version }}', '${{ steps.v.outputs.latest }}'
        jobs = {'tests': self.job('ubuntu-latest', leg),
                'latest': self.job('windows-latest', latest),
                'advisory': self.job('macos-latest', latest, **{'continue-on-error': True}),
                'ktlo': self.job('ubuntu-24.04', leg, **{'continue-on-error': True})}
        self.assertEqual(upv.workflow_labels({'w.yml': {'jobs': jobs}}),
                         {'default': ['ubuntu-24.04', 'ubuntu-latest'], 'supported': ['ubuntu-24.04', 'ubuntu-latest'],
                          'latest': ['windows-latest']})

    def test_latest_beside_a_matrix_leg_counts_as_supported_and_latest(self) -> None:
        """A job installing ``latest`` and a matrix leg holds the leg's versions too. Its label counts in both, and
        holds ``latest`` back on nothing more, as the rule for ``latest`` reads the labels outside ``supported``."""
        jobs = {'both': self.job('ubuntu-latest', '${{ steps.v.outputs.latest }}', '${{ matrix.python-version }}')}
        self.assertEqual(upv.workflow_labels({'w.yml': {'jobs': jobs}}),
                         {'default': ['ubuntu-latest'], 'supported': ['ubuntu-latest'], 'latest': ['ubuntu-latest']})

    def test_a_runs_on_expression_is_refused_by_name(self) -> None:
        """Beside a job it can read, too: left out, its runner's builds would go unchecked."""
        setup = [{'uses': 'actions/setup-python@x', 'with': {'python-version': '${{ matrix.python-version }}'}}]
        jobs = {'tests': {'runs-on': 'ubuntu-latest', 'steps': setup},
                'other': {'runs-on': '${{ inputs.runner }}', 'steps': setup}}
        with self.assertRaisesRegex(ValueError, '^' + re.escape("w.yml other runs on '${{ inputs.runner }}', "
                                                                'which this cannot read') + '$'):
            upv.workflow_labels({'w.yml': {'jobs': jobs}})

    def test_a_reference_ending_at_no_output_of_the_script_reads_nothing(self) -> None:
        """A job output read through ``fromJSON`` or written as no expression, or a step running another
        command, holds no output of the script: a job installing it installs nothing from the file, and legs
        named from it are refused."""
        name, job_id = upv.REQUIRED_JOB
        read = '${{ steps.read.outputs.compatibility }}'
        # A workflow of its own installs latest, which workflow_labels() needs, whatever the cases change.
        latest = {'l.yml': {'jobs': {'latest': self.job('ubuntu-latest', '${{ steps.v.outputs.latest }}')}}}

        def workflows(output: str, run: str, reader: dict[str, Any]) -> dict[str, Any]:
            # ``python-versions`` runs ``run`` as step ``read`` and hands on ``output``, which ``reader`` reads.
            hands_on = {'runs-on': 'ubuntu-latest', 'outputs': {'compatibility': output},
                        'steps': [{'id': 'read', 'run': run}]}
            return {name: {'jobs': {'python-versions': hands_on, job_id: reader}}, **latest}

        installs = {'runs-on': 'ubuntu-latest', 'steps': [{'uses': 'actions/setup-python@x', 'with': {
            'python-version': '${{ needs.python-versions.outputs.compatibility }}'}}]}
        legs = {'name': 'Compat Python ${{ matrix.python-version }}${{ matrix.ktlo && \' (KTLO)\' || \'\' }}',
                'strategy': {'matrix': '${{ fromJSON(needs.python-versions.outputs.compatibility) }}'}}
        values = upv.pv.outputs(tomllib.loads(TIER_TEXT))
        self.assertEqual(upv.workflow_labels(workflows(read, upv.SCRIPT_STEP, installs)),
                         {'default': ['ubuntu-latest'], 'supported': ['ubuntu-latest'], 'latest': ['ubuntu-latest']})
        # The KTLO legs never block, so none is a required context (#132).
        self.assertEqual(upv.required_contexts(workflows(read, upv.SCRIPT_STEP, legs), values),
                         ['Required checks passed', *(f'Compat Python 3.{minor}' for minor in range(11, 16))])
        cases = {
            'a job output read through fromJSON': ('${{ fromJSON(steps.read.outputs.compatibility) }}',
                                                   upv.SCRIPT_STEP),
            'a job output that is no expression': ('steps.read.outputs.compatibility', upv.SCRIPT_STEP),
            'a step running another command': (read, 'python3 util/python_versions.py'),
        }
        for label, (output, run) in cases.items():
            with self.subTest(case=label):
                with self.assertRaisesRegex(ValueError, '^found no job installing the tiers, or none installing '
                                                        'latest$'):
                    upv.workflow_labels(workflows(output, run, installs))
                with self.assertRaisesRegex(ValueError, f'^{re.escape(NO_MATRIX)}$'):
                    upv.required_contexts(workflows(output, run, legs), values)
        # Nor are legs named from a matrix read without fromJSON.
        bare = dict(legs, strategy={'matrix': '${{ needs.python-versions.outputs.compatibility }}'})
        with self.assertRaisesRegex(ValueError, f'^{re.escape(NO_MATRIX)}$'):
            upv.required_contexts(workflows(read, upv.SCRIPT_STEP, bare), values)

    def context(self, manifest: list[dict[str, Any]], cycle: dict[str, Any], **sources: Any) -> Any:
        """A context of ``ubuntu-latest`` and ``windows-latest``, the latter installing ``latest`` alone."""
        images = [upv.Image('ubuntu', '26.04', 'x64', ('ubuntu-latest',)),
                  upv.Image('windows', '2025', 'x64', ('windows-latest',))]
        labels = {'default': ['ubuntu-latest'], 'supported': ['ubuntu-latest'], 'latest': ['windows-latest']}
        return upv.Context(dict(sources, **{'release-cycle': cycle, 'manifest': manifest}), images, labels)

    def test_only_the_version_becoming_latest_waits_for_a_latest_labels_build(self) -> None:
        """3.16 waits for its Windows build, as ``latest`` would be it, and so does each version below it that
        ``latest`` would then be; one already listed stays, warned, and 3.14 lacks one and stays, unwarned."""
        linux, windows = {'platform': 'linux', 'platform_version': '26.04', 'arch': 'x64'}, {
            'platform': 'win32', 'arch': 'x64'}
        manifest = [{'version': '3.16.0', 'stable': True, 'files': [linux]},
                    {'version': '3.15.0', 'stable': True, 'files': [linux, windows]},
                    {'version': '3.14.0', 'stable': True, 'files': [linux]}]
        context = self.context(manifest, dict.fromkeys(('3.16', '3.15', '3.14'), {'status': 'bugfix'}))
        current = dict.fromkeys(('3.14', '3.15'), {'tier': 'supported'})
        result = upv.compute_cpython(current, context)
        self.assertEqual((sorted(result.entries), result.notes, result.latest), (['3.14', '3.15'], [upv.Note(
            'held', '3.16 (python.org status `bugfix`) is not added until setup-python has a stable build of it '
                    'for win32 x64')], '3.15'))
        result = upv.compute_cpython(dict(current, **{'3.16': {'tier': 'supported'}}), context)
        self.assertEqual((sorted(result.entries), result.notes, result.latest), (['3.14', '3.15', '3.16'], [upv.Note(
            'warning', 'setup-python has no stable build of `latest` 3.16 for win32 x64')], '3.16'))
        manifest[1]['files'].remove(windows)
        result = upv.compute_cpython({'3.14': {'tier': 'supported'}}, context)
        self.assertEqual((sorted(result.entries), [note.text.split(' (')[0] for note in result.notes]), (['3.14'], [
            '3.16', '3.15', 'setup-python has no stable build of `latest` 3.14 for win32 x64']))
        manifest[1]['files'].append(windows)
        manifest[0]['files'].append(windows)
        self.assertEqual(sorted(upv.compute_cpython(current, context).entries), ['3.14', '3.15', '3.16'])

    def test_no_version_left_supported_is_refused(self) -> None:
        """3.16 and 3.15 each wait for their Windows build, as ``latest`` would be each, and 3.14 moves to KTLO at
        its end of life: with no CPython version left supported, the plan is refused by name."""
        linux = {'platform': 'linux', 'platform_version': '26.04', 'arch': 'x64'}
        manifest = [{'version': '3.16.0', 'stable': True, 'files': [linux]},
                    {'version': '3.15.0', 'stable': True, 'files': [linux]},
                    {'version': '3.14.0', 'stable': True, 'files': [linux]}]
        cycle = dict(dict.fromkeys(('3.16', '3.15'), {'status': 'bugfix'}), **{'3.14': {'status': 'end-of-life'}})
        context = self.context(manifest, cycle, **{'runner-images': '', 'pypy': [{
            'pypy_version': '8.1.1', 'python_version': '3.12.12', 'stable': True,
            'files': [{'platform': 'linux', 'arch': 'x64'}]}]})
        reason = '^no CPython version would be supported$'
        with self.assertRaisesRegex(ValueError, reason):
            upv.compute_cpython({'3.14': {'tier': 'supported'}}, context)
        # 3.14 alone would be KTLO, and latest is none.
        cycle.pop('3.16')
        cycle.pop('3.15')
        with self.assertRaisesRegex(ValueError, reason):
            upv.compute_cpython({'3.14': {'tier': 'supported'}}, context)
        cycle.update(dict.fromkeys(('3.16', '3.15'), {'status': 'bugfix'}))
        root = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(prefix='lorem-137-')))
        (root / upv.TIER_FILE).parent.mkdir(parents=True)
        (root / upv.TIER_FILE).write_text('latest = "3.14"\n\n[versions.cpython]\n"3.14" = { tier = "supported" }\n\n'
                                          '[versions.pypy]\n"pypy3.12" = { tier = "supported" }\n', encoding='utf-8',
                                          newline='')
        # The images and the labels compute_plan reads from the tree, as the context above holds them.
        with (mock.patch.object(upv, 'parse_images', return_value=context.images),
              mock.patch.object(upv, 'load_workflows', return_value={}),
              mock.patch.object(upv, 'workflow_labels', return_value=context.labels),
              self.assertRaisesRegex(ValueError, reason)):
            upv.compute_plan(root, context.sources)
