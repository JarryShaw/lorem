# -*- coding: utf-8 -*-
"""#163, #164: the *Contributing* pages' structure, and what they share with other files.

* :class:`TestConventionPages` -- each page under
  :file:`docs/source/contributing/conventions/` defines the ``.. _label:`` of its own
  name, alone of the pages, and both the index's toctree and its list of what each
  page governs name it.
* :class:`TestRootToctree` -- the root document's *Contributing* toctree lists every
  page under :file:`docs/source/contributing/` that no other toctree lists.
* :class:`TestStatusTables` -- the status tables on :file:`process.rst` are the ones
  :file:`util/project_status.py`'s docstring holds (#164), so neither copy goes
  stale alone.
* :class:`TestDependabotDefaults` -- :file:`.github/dependabot.yml` sets neither
  ``commit-message`` nor ``labels``, which :file:`process.rst` says leaves
  Dependabot's subjects and its pull requests' labels to Dependabot (#164).
* :class:`TestSweepRounds` -- :file:`releasing.rst`'s docs-sweep step holds the
  ``sweep-rounds`` label, alone of the pages, and says over what the rounds run,
  when they end and what a nit is; :file:`maintenance.rst`'s nit bullet links it
  (#164).
* :class:`TestWhereAChangeGoes` -- :file:`process.rst`'s *Branches* says which
  change goes to ``main`` and which to ``develop``, a fix to 2.0.0 after
  ``develop``'s merge into ``main`` going to ``main`` (#235), and *Release Lines*,
  the direct-change target and :file:`CONTRIBUTING.md`'s *Contribution Flow* say the
  same.
* :class:`TestChangelogCitations` -- :file:`documentation.rst` and
  :file:`CONTRIBUTING.md` give a changelog entry the same citations: its issue and its
  pull request, or whichever of the two alone holds the change (#211).

Ported from DictDumper's :file:`tests/project/test_contributing_pages.py`
(DictDumper#148). The Docs build runs ``-W -n``, which already fails a dangling
reference and a page no toctree lists; these check what a build does not, such as a
page listed in the wrong toctree. The source distribution ships none of these pages,
nor :file:`.github/` or :file:`CONTRIBUTING.md`, so there every check skips, and a
checkout missing the pages or :file:`CONTRIBUTING.md` fails.
The :file:`.github/dependabot.yml` checks need PyYAML and skip without it.

"""

#: Test tier (#172): reads the Contributing pages and CONTRIBUTING.md, a question about the tree.
__tier__ = 'LATEST'

import ast
import pathlib
import re
import unittest

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None

ROOT = pathlib.Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'docs' / 'source'
PAGES = SOURCE / 'contributing'
CONVENTIONS = PAGES / 'conventions'
DEPENDABOT = ROOT / '.github' / 'dependabot.yml'
CONTRIBUTING = ROOT / 'CONTRIBUTING.md'
#: The subject Dependabot words itself, as :file:`process.rst` gives it.
SUBJECT = 'Bump <dependency> from <old> to <new>'
#: :file:`releasing.rst`'s docs-sweep step and the step after it, as each opens.
SWEEP_STEP, AUDIT_STEP = '#. **A docs sweep**', '#. **At a minor or major release, a test-suite audit**'
#: The label :file:`maintenance.rst`'s nit bullet links, at any indent.
SWEEP_ROUNDS = re.compile(r'^[ \t]*\.\. _sweep-rounds:[ \t]*$', re.MULTILINE)
#: Whether this tree is a source distribution, which carries ``PKG-INFO`` at its root.
SDIST = (ROOT / 'PKG-INFO').is_file()


def shipped():
    """Skip the caller where :file:`docs/source/contributing` is missing in the source distribution; fail a
    checkout without it."""
    if PAGES.is_dir():
        return
    name = PAGES.relative_to(ROOT).as_posix()
    if SDIST:
        raise unittest.SkipTest('{} is not shipped in the source distribution'.format(name))
    raise AssertionError('{} is missing'.format(name))


def section(case, path, start, end):
    """The text of ``path`` between ``start`` and ``end``, each found once and in that order, its whitespace runs
    collapsed."""
    text = path.read_text(encoding='utf-8')
    for marker in (start, end):
        case.assertEqual(text.count(marker), 1, '{} has no one {!r}'.format(path.name, marker))
    case.assertLess(text.index(start), text.index(end), '{} has {!r} before {!r}'.format(path.name, end, start))
    return ' '.join(text.split(start, 1)[1].split(end, 1)[0].split())


def toctree(path, caption=None):
    """The entries of the toctree in ``path``, the one with ``caption`` where given."""
    text = path.read_text(encoding='utf-8')
    for block in re.finditer(r'^\.\. toctree::\n((?:   .*\n|\n)+)', text, re.MULTILINE):
        body = block.group(1)
        if caption is not None and '   :caption: {}\n'.format(caption) not in body:
            continue
        return [line.strip() for line in body.splitlines() if line.strip() and not line.strip().startswith(':')]
    captioned = ' captioned {!r}'.format(caption) if caption else ''
    raise AssertionError('{} has no toctree{}'.format(path.relative_to(ROOT).as_posix(), captioned))


def labels(path):
    """The ``.. _label:`` targets ``path`` defines."""
    return re.findall(r'^\.\. _([\w-]+):$', path.read_text(encoding='utf-8'), re.MULTILINE)


def unlisted(root, conventions, pages):
    """The pages, relative to :data:`SOURCE` and without a suffix, that the toctrees list wrongly.

    ``root`` and ``conventions`` are the entries of the root's *Contributing* toctree
    and of the conventions index's; ``pages`` every page under :data:`PAGES`. The
    answer is a pair: the pages the root should list and does not, and the entries it
    lists that it should not.

    """
    nested = {'contributing/conventions/{}'.format(entry) for entry in conventions}
    wanted = set(pages) - nested
    return sorted(wanted - set(root)), sorted(set(root) - wanted)


def tables(text):
    """Every two-column simple table in ``text``, each as its ``(cell, cell)`` rows, the header included."""
    found = []
    lines = text.splitlines()
    rules = [index for index, line in enumerate(lines) if re.match(r'\s*=+\s+=+\s*$', line)]
    for top, mid, bottom in zip(rules[::3], rules[1::3], rules[2::3]):
        rows = [lines[top + 1]] + lines[mid + 1:bottom]
        found.append([tuple(re.split(r'\s{2,}', row.strip(), maxsplit=1)) for row in rows])
    return found


class TestConventionPages(unittest.TestCase):

    def setUp(self):
        shipped()
        self.assertTrue(CONVENTIONS.is_dir(), '{} is missing'.format(CONVENTIONS.relative_to(ROOT)))
        self.pages = sorted(path.stem for path in CONVENTIONS.glob('*.rst') if path.stem != 'index')
        self.assertTrue(self.pages, 'no conventions page found, so these checks check nothing')

    def test_each_page_defines_its_own_label_alone(self):
        for page in self.pages:
            with self.subTest(page=page):
                owners = [path.stem for path in sorted(PAGES.rglob('*.rst')) if page in labels(path)]
                self.assertEqual(owners, [page])

    def test_the_index_lists_each_page(self):
        index = CONVENTIONS / 'index.rst'
        self.assertEqual(sorted(toctree(index)), self.pages)
        governs = re.findall(r'^   \* :ref:`([\w-]+)` -- ', index.read_text(encoding='utf-8'), re.MULTILINE)
        self.assertEqual(sorted(governs), self.pages)


class TestRootToctree(unittest.TestCase):

    def setUp(self):
        shipped()
        self.root = toctree(SOURCE / 'index.rst', 'Contributing')
        self.conventions = toctree(CONVENTIONS / 'index.rst')
        self.pages = [path.relative_to(SOURCE).with_suffix('').as_posix() for path in PAGES.rglob('*.rst')]

    def test_it_lists_every_contributing_page(self):
        self.assertEqual(unlisted(self.root, self.conventions, self.pages), ([], []))

    def test_a_page_listed_wrongly_is_caught(self):
        self.assertIn('contributing/workflows', self.root)
        dropped = [entry for entry in self.root if entry != 'contributing/workflows']
        self.assertEqual(unlisted(dropped, self.conventions, self.pages), (['contributing/workflows'], []))
        nested = self.root + ['contributing/conventions/process']
        self.assertEqual(unlisted(nested, self.conventions, self.pages), ([], ['contributing/conventions/process']))


class TestStatusTables(unittest.TestCase):

    def test_process_repeats_the_scripts_tables(self):
        shipped()
        script = ast.get_docstring(ast.parse((ROOT / 'util' / 'project_status.py').read_text(encoding='utf-8')))
        page = (CONVENTIONS / 'process.rst').read_text(encoding='utf-8')
        documented = tables(script or '')
        self.assertEqual([table[0] for table in documented], [('Status', 'When'), ('Issue status', 'When')])
        self.assertEqual(tables(page), documented)

    def test_a_drifted_row_is_caught(self):
        shipped()
        script = ast.get_docstring(ast.parse((ROOT / 'util' / 'project_status.py').read_text(encoding='utf-8')))
        drifted = (script or '').replace('*Done*  ', '*Shipped*', 1)
        self.assertNotEqual(drifted, script)
        self.assertNotEqual(tables(drifted), tables(script or ''))


@unittest.skipIf(yaml is None, 'PyYAML is not installed')
class TestDependabotDefaults(unittest.TestCase):
    """What :file:`process.rst` says Dependabot picks, :file:`.github/dependabot.yml` leaves to it.

    A ``commit-message`` key on an update entry fixes its subjects' prefix, and a
    ``labels`` key its pull requests' labels, so the page is then wrong.

    """

    def setUp(self):
        shipped()
        if not DEPENDABOT.parent.is_dir():
            raise unittest.SkipTest('.github/ is not shipped in the source distribution')
        # Backticks dropped, so a literal reads as its text. The checks below use
        # assertTrue, as assertIn would print the whole page.
        text = (CONVENTIONS / 'process.rst').read_text(encoding='utf-8').replace('`', '')
        self.page = ' '.join(text.split())
        self.entries = yaml.safe_load(DEPENDABOT.read_text(encoding='utf-8'))['updates']

    def keyed(self, key):
        """The ecosystem of each update entry that sets ``key``."""
        return [entry.get('package-ecosystem') for entry in self.entries if key in entry]

    def test_the_subjects_are_dependabots_own(self):
        self.assertEqual(self.keyed('commit-message'), [],
                         'dependabot.yml sets commit-message there, so process.rst is wrong to say it sets none '
                         "and that the subjects are Dependabot's own")
        self.assertTrue('dependabot.yml sets no commit-message' in self.page,
                        'process.rst does not say dependabot.yml sets no commit-message')
        self.assertTrue(SUBJECT in self.page, 'process.rst does not give the subject {!r}'.format(SUBJECT))

    def test_the_labels_are_dependabots_defaults(self):
        self.assertEqual(self.keyed('labels'), [],
                         'dependabot.yml sets labels there, so process.rst is wrong to say it sets none '
                         "and that each update takes Dependabot's default labels")
        self.assertTrue('no labels: key' in self.page, 'process.rst does not say dependabot.yml sets no labels key')


class TestSweepRounds(unittest.TestCase):
    """The docs sweep's rounds, as :file:`releasing.rst` states them under the label only it defines, which
    :file:`maintenance.rst`'s nit bullet links."""

    def setUp(self):
        shipped()
        self.text = (PAGES / 'releasing.rst').read_text(encoding='utf-8')
        for opening in (SWEEP_STEP, AUDIT_STEP):
            self.assertEqual(self.text.count(opening), 1, 'releasing.rst has no one step opening {!r}'.format(opening))
        self.step = self.text.split(SWEEP_STEP, 1)[1].split(AUDIT_STEP, 1)[0]

    def test_the_docs_sweep_step_holds_the_label(self):
        self.assertEqual(self.step.count('\n   .. _sweep-rounds:\n'), 1,
                         'the docs-sweep step holds no sweep-rounds label indented to its text')

    def test_only_the_releasing_page_defines_the_label(self):
        defined = [path.relative_to(SOURCE).as_posix() for path in sorted(SOURCE.rglob('*.rst'))
                   for _ in SWEEP_ROUNDS.finditer(path.read_text(encoding='utf-8'))]
        self.assertEqual(defined, ['contributing/releasing.rst'])

    def test_the_paragraph_says_when_the_rounds_end_and_what_a_nit_is(self):
        paragraph = ' '.join(self.step.partition('.. _sweep-rounds:')[2].split())
        for phrase in ("It runs in rounds over the scope the release's scope issue sets",
                       "each on ``develop``'s tip, ``main``'s for a patch release and for 2.0.0 from ``develop``'s "
                       "merge into ``main`` (:ref:`process`), once the previous round's fixes have landed",
                       'The rounds end at the first one that finds nothing, or once two rounds in a row find only '
                       'nits, whose nits are fixed before the release goes on.',
                       'A finding is **substantive** when the package, CI, a workflow, a bot or the release does the '
                       'wrong thing',
                       'when a user page, docstring or changelog entry states wrongly what a typical call does',
                       'when it is a security exposure',
                       "or when its fix needs the owner's decision or a change to the repository's settings",
                       'Any other finding, such as an edge case worded loosely, a comment, help text or a missing '
                       'test pin, is a **nit**'):
            with self.subTest(phrase=phrase):
                self.assertTrue(phrase in paragraph, 'the sweep-rounds paragraph does not say {!r}'.format(phrase))

    def test_the_nit_bullet_links_the_label(self):
        page = ' '.join((PAGES / 'maintenance.rst').read_text(encoding='utf-8').split())
        self.assertTrue('* **A nit is fixed where it is found** (:ref:`what counts as one <sweep-rounds>`), in the '
                        'same round' in page, "maintenance.rst's nit bullet does not link the sweep-rounds label")


class TestWhereAChangeGoes(unittest.TestCase):
    """A patch release's fixes and ``main``'s upkeep go to ``main``, and everything else, a feature included, to
    ``develop``, which carries only the next minor or major release: as :file:`process.rst`'s *Branches* rules it
    (#130) and as the pages that repeat it say. A fix to 2.0.0 after ``develop``'s merge into ``main`` goes to
    ``main``, ruled on #235 for that release alone."""

    def assertSays(self, text, where, *phrases):
        # assertTrue, as assertIn would print the whole section.
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                self.assertTrue(phrase in text, '{} does not say {!r}'.format(where, phrase))

    def test_process_branches(self):
        shipped()
        text = section(self, CONVENTIONS / 'process.rst', '\nBranches\n', '\nMilestones and the Project Board\n')
        self.assertSays(text, "process.rst's Branches",
                        '``develop`` carries only the next minor or major release (:issue:`130`)',
                        '**A patch release,** ``X.Y.Z``, **ships fixes to the released line, plus the upkeep** '
                        '``main`` **needs to keep CI and the release running**, and that work targets ``main``, '
                        'through a pull request or a direct push',
                        '**everything else, a feature included, targets** ``develop`` for the next minor, '
                        '``X.Y.0``, or major, ``N.0.0``, release',
                        '``develop`` merges into ``main`` only at a minor or major release',
                        '**A fix to 2.0.0 targets** ``main`` **after** ``develop`` **has merged into it for that '
                        "release**, a docs sweep's or test-suite audit's included, so it ships in 2.0.0, and Sync "
                        'Develop carries it to ``develop``. Ruled on :pr:`235`; no issue holds the ruling.')

    def test_releasing_release_lines(self):
        shipped()
        text = section(self, PAGES / 'releasing.rst', '\nRelease Lines\n', '\nThe Version Bump\n')
        self.assertSays(text, "releasing.rst's Release Lines",
                        'its patch releases, ``X.Y.Z``, ship fixes to it, plus the upkeep ``main`` needs to keep CI '
                        'and the release running; a feature waits for the next minor',
                        '``main`` **is the released line, and** ``develop`` **carries only the next minor or major '
                        'release** (:issue:`130`)',
                        'a fix to the released line or that upkeep goes to ``main`` and is merged into ``develop`` '
                        'from there',
                        '``develop`` merges into ``main`` only at a minor or major release',
                        'Its changes land in ``develop`` before ``develop`` merges into ``main``, or in ``main`` '
                        'after it for 2.0.0 (:ref:`process`)')

    def test_maintenance_direct_changes(self):
        shipped()
        text = section(self, PAGES / 'maintenance.rst', '.. _maintenance-direct-changes:', '**Verifying a worker**')
        self.assertSays(text, "maintenance.rst's direct changes",
                        'the coordinator alone pushes it straight to the branch it targets, ``main`` for a fix to '
                        "the released line or to 2.0.0 after its merge, or ``main``'s CI and release upkeep, "
                        '``develop`` for a minor or major release')

    def test_maintenance_worker_base(self):
        shipped()
        text = section(self, PAGES / 'maintenance.rst', '\nThe Board Sweep\n', '\nLabel State Machines\n')
        self.assertSays(text, "maintenance.rst's Board Sweep",
                        "**A worker's**: check its base is ``main`` for a fix to the released line or to 2.0.0 after "
                        "its merge, or ``main``'s CI and release upkeep, and ``develop`` for a minor or major release "
                        '(:ref:`process`)')

    def test_maintenance_pull_request_lifecycle(self):
        # A node's <br/> breaks are its line wrapping, so they read as spaces.
        shipped()
        text = section(self, PAGES / 'maintenance.rst', '\nThe Pull Request Lifecycle\n',
                       '.. _maintenance-direct-changes:').replace('<br/>', ' ')
        self.assertSays(text, "maintenance.rst's Pull Request Lifecycle",
                        "opens a pull request into main for a fix to the released line or to 2.0.0 after its merge, "
                        "or main's CI and release upkeep, or into develop for a minor or major release, where CI runs",
                        "opens the pull request into main for a fix to the released line or to 2.0.0 after its merge, "
                        "or main's CI and release upkeep, or into develop for a minor or major release, from the "
                        'repository template')

    def test_maintenance_pull_request_target(self):
        shipped()
        text = section(self, PAGES / 'maintenance.rst', '**Verifying a worker**', '\nThe Decision Loop\n')
        self.assertSays(text, "maintenance.rst's pull request bullet",
                        '**The pull request** targets ``main`` for a fix to the released line or to 2.0.0 after its '
                        "merge, or ``main``'s CI and release upkeep, and ``develop`` for a minor or major release "
                        '(:ref:`process`)')

    def test_maintenance_worker_brief(self):
        shipped()
        text = section(self, PAGES / 'maintenance.rst', '**A worker brief carries**',
                       '\nFollowing DictDumper and PyPCAPKit\n')
        self.assertSays(text, "maintenance.rst's worker brief",
                        'the pull request from the template into ``main`` for a fix to the released line or to 2.0.0 '
                        "after its merge, or ``main``'s CI and release upkeep, or into ``develop`` for a minor or "
                        'major release (a direct change stops at its local commits)')

    def test_contributing_flow(self):
        if SDIST and not CONTRIBUTING.is_file():
            raise unittest.SkipTest('CONTRIBUTING.md is not shipped in the source distribution')
        text = section(self, CONTRIBUTING, '## Contribution Flow', '## Running the Tests')
        self.assertSays(text, "CONTRIBUTING.md's Contribution Flow",
                        'Create a topic branch from `develop`, which carries the next minor or major release, or '
                        'from `main`, the released line, for a fix to it or the upkeep `main` needs to keep CI and '
                        'the release running.',
                        'A patch release ships only those, so a feature starts from `develop`.',
                        'A fix to 2.0.0 starts from `main` too once `develop` has merged into it for that release '
                        '(*Branches* in `docs/source/contributing/conventions/process.rst`).')


class TestChangelogCitations(unittest.TestCase):
    """A changelog entry cites its issue and its pull request, or whichever of the two alone holds the change, as
    1.2.0's entries for #53 and #55 cite their issues alone: both pages that state the rule say so."""

    #: The clause both pages close the rule with.
    EITHER = 'or whichever of the two alone holds the change'

    def test_documentation(self):
        shipped()
        text = section(self, CONVENTIONS / 'documentation.rst', '\nParaphrasing a Ruling\n', '\nAccuracy\n')
        self.assertTrue('a changelog entry cites its issue and its pull request, {}, so a reader can find the '
                        'change.'.format(self.EITHER) in text,
                        "documentation.rst's Paraphrasing a Ruling gives a changelog entry other citations")

    def test_contributing(self):
        if SDIST and not CONTRIBUTING.is_file():
            raise unittest.SkipTest('CONTRIBUTING.md is not shipped in the source distribution')
        text = section(self, CONTRIBUTING, '## Changelog Entries', '**Pull requests add no changelog entry')
        self.assertTrue('each entry a bullet citing its issue and its pull request, `` (:issue:`NNN`, :pr:`NNN`) ``, '
                        '{};'.format(self.EITHER) in text,
                        "CONTRIBUTING.md's Changelog Entries gives a changelog entry other citations")


if __name__ == '__main__':
    unittest.main()
