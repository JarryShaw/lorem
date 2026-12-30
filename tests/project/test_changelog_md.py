# -*- coding: utf-8 -*-
"""#139: :file:`util/changelog_md.py` generates ``CHANGELOG.md`` from the newest entry.

Each conversion rule has a test asserting both that the Markdown form arrived and
that the reStructuredText form is gone. Others pin which entry is newest (the
toctree's first line, not a version sort), the residual guard, ``--check``, which
is worthless if it cannot fail, the changelog pages themselves, and the trailer's
URL against the package metadata's changelog URL.

Most tests build their own changelog tree in a temporary directory, so they pass on
a source distribution. The ones that read the real tree skip there on a file it
leaves out, naming it, and fail a checkout missing it.

Plain :mod:`unittest` in Python 3.5 syntax, as the rest of the suite.

"""

import contextlib
import importlib.util
import io
import pathlib
import re
import shutil
import sys
import tempfile
import textwrap
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]

#: :file:`util/changelog_md.py`.
SCRIPT = ROOT / 'util' / 'changelog_md.py'

#: :file:`docs/source`, which a source distribution leaves out.
DOCS = ROOT / 'docs' / 'source'

#: The releases whose pages were reconstructed from the history rather than written
#: at release time, each saying so under its title.
RECONSTRUCTED = ('1.0.0', '1.1.0', '1.1.1', '1.1.2', '1.2.0', '1.3.0')


#: Whether this tree is a source distribution, which carries ``PKG-INFO`` at its root
#: where a checkout never does.
SDIST = (ROOT / 'PKG-INFO').is_file()


def shipped(path):
    """Skip the caller in a source distribution leaving ``path`` out; fail a checkout without it."""
    if path.exists():
        return
    name = path.relative_to(ROOT).as_posix()
    if SDIST:
        raise unittest.SkipTest('{} is not shipped in the source distribution'.format(name))
    raise AssertionError('{} is missing'.format(name))


def load_script():
    """Load :data:`SCRIPT` as a module, without running its ``main``.

    Never skipped: the source distribution ships every ``.py`` file.

    """
    spec = importlib.util.spec_from_file_location('changelog_md', str(SCRIPT))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ENTRY = """\
9.9.9 -- 2099-01-01
===================

A release. See :issue:`12`.

* **Fixed** -- :func:`~lorem.word` keeps ``count``
  across lines.
"""

INDEX = """\
=========
Changelog
=========

.. toctree::
   :hidden:
   :maxdepth: 1

   changelog/{version}
"""


class ChangelogTreeMixin(unittest.TestCase):
    """A changelog tree of its own in a temporary directory, per test."""

    def setUp(self):
        self.script = load_script()
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix='lorem-changelog-'))
        self.addCleanup(shutil.rmtree, str(self.tmp))

    def make_tree(self, entry=ENTRY, index=INDEX, version='9.9.9'):
        """Write ``changelog.rst`` and one entry; return the index's path."""
        (self.tmp / 'changelog').mkdir(exist_ok=True)
        (self.tmp / 'changelog' / (version + '.rst')).write_text(entry, encoding='utf-8')
        path = self.tmp / 'changelog.rst'
        path.write_text(index.format(version=version), encoding='utf-8')
        return path

    def convert(self, entry):
        return self.script.convert(textwrap.dedent(entry))


class ConversionRuleTests(ChangelogTreeMixin):
    """Each rule's Markdown arrives, and its reStructuredText is gone."""

    def test_rule_1_setext_headings_become_atx(self):
        markdown = self.convert("""\
            1.0.0 -- 2019-09-27
            ===================

            Added
            -----

            Words
            ~~~~~
            """)
        self.assertEqual(markdown.splitlines()[0], '## 1.0.0 -- 2019-09-27')
        self.assertIn('### Added', markdown)
        self.assertIn('#### Words', markdown)
        self.assertNotRegex(markdown, r'(?m)^[=~-]{3,}$')

    def test_rule_2_extlinks_roles_become_links(self):
        markdown = self.convert('See :issue:`53` and :pr:`66`.\n')
        self.assertIn('[#53](https://github.com/JarryShaw/lorem/issues/53)', markdown)
        self.assertIn('[#66](https://github.com/JarryShaw/lorem/pull/66)', markdown)
        self.assertNotIn(':issue:', markdown)

    def test_rule_2_python_roles_become_code_spans(self):
        markdown = self.convert(
            ':func:`~lorem.word`, :func:`get_word`, :class:`~lorem.LoremGenerator`, '
            ':data:`lorem._TEXT` and :exc:`ValueError`.\n')
        self.assertEqual(markdown, '`word()`, `get_word()`, `LoremGenerator`, `lorem._TEXT` and `ValueError`.\n')

    def test_rule_3_double_backtick_literals_become_code_spans(self):
        self.assertEqual(self.convert('``pool`` is keyword-only.\n'), '`pool` is keyword-only.\n')

    def test_rule_4_and_6_bullets_become_dashes_on_one_line(self):
        markdown = self.convert("""\
            * **Fixed** -- one
              bullet over two lines.
            * **Added** -- another.
            """)
        self.assertEqual(markdown, '- **Fixed** -- one bullet over two lines.\n- **Added** -- another.\n')

    def test_rule_5_footnotes_become_github_footnotes(self):
        markdown = self.convert("""\
            A claim [1]_.

            .. [1] Its source.
            """)
        self.assertIn('A claim [^1].', markdown)
        self.assertIn('[^1]: Its source.', markdown)

    def test_rule_7_escapes_a_hash_opening_a_paragraph(self):
        self.assertEqual(self.convert('#66 is a pull request.\n'), '\\#66 is a pull request.\n')


class NewestEntryTests(ChangelogTreeMixin):
    """The newest entry is the toctree's head, never a version sort."""

    def test_newest_is_the_toctree_head_not_a_version_sort(self):
        index = self.make_tree(index=INDEX.replace('changelog/{version}', 'changelog/1.9.0\n   changelog/{version}'),
                               version='1.10.0')
        (self.tmp / 'changelog' / '1.9.0.rst').write_text(ENTRY, encoding='utf-8')
        self.assertEqual(self.script.newest(index)[0], '1.9.0')

    def test_an_explicit_title_is_reduced_to_the_docname(self):
        index = self.make_tree(index=INDEX.replace('changelog/{version}', 'Nine <changelog/{version}>'))
        self.assertEqual(self.script.newest(index)[0], '9.9.9')

    def test_a_missing_toctree_is_an_error(self):
        index = self.make_tree(index='Changelog\n=========\n')
        with self.assertRaisesRegex(ValueError, 'no toctree'):
            self.script.newest(index)

    def test_an_empty_toctree_is_an_error(self):
        index = self.make_tree(index='.. toctree::\n   :hidden:\n')
        with self.assertRaisesRegex(ValueError, 'lists no entries'):
            self.script.newest(index)

    def test_a_head_naming_a_missing_file_is_an_error(self):
        index = self.make_tree(index=INDEX.replace('{version}', '0.0.0'))
        with self.assertRaises(FileNotFoundError):
            self.script.newest(index)


class ExtlinksTests(ChangelogTreeMixin):
    """The script's role table is the Sphinx configuration's."""

    def test_the_constant_has_not_drifted_from_conf_py(self):
        conf = DOCS / 'conf.py'
        shipped(conf)
        self.assertEqual(self.script.read_extlinks(conf), self.script.EXTLINKS)

    def test_a_conf_py_without_a_table_reads_as_empty(self):
        conf = self.tmp / 'conf.py'
        conf.write_text("project = 'lorem'\n", encoding='utf-8')
        self.assertEqual(self.script.read_extlinks(conf), {})


class ResidualMarkupTests(ChangelogTreeMixin):
    """A construct no rule converts stops the render, naming its line."""

    def reject(self, tail, expected):
        index = self.make_tree(entry=ENTRY + '\n' + tail)
        with self.assertRaises(self.script.ResidualMarkupError) as caught:
            self.script.render(index)
        self.assertIn(expected, str(caught.exception))

    def test_a_directive_is_fatal(self):
        self.reject('.. note::\n\n   A note.\n', 'directive')

    def test_an_unknown_role_is_fatal(self):
        self.reject('See :ref:`process`.\n', 'role')

    def test_a_hyperlink_reference_is_fatal(self):
        self.reject('See `the site <https://example.com>`_.\n', 'hyperlink reference')

    def test_a_complaint_cites_the_entry_line(self):
        self.reject('See :ref:`process`.\n', 'line 9:')

    def test_the_real_entries_are_all_within_the_subset(self):
        pages = DOCS / 'changelog'
        shipped(pages)
        for page in sorted(pages.glob('*.rst')):
            with self.subTest(page=page.name):
                body, sources = self.script.convert_traced(page.read_text(encoding='utf-8'))
                self.assertEqual(self.script.residual(body, sources), [])


class CheckModeTests(ChangelogTreeMixin):
    """``--check`` passes on the generated file and fails on any difference."""

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.script.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_writing_then_checking_round_trips(self):
        index, output = self.make_tree(), self.tmp / 'CHANGELOG.md'
        self.assertEqual(self.run_main('--index', str(index), '--output', str(output))[0], 0)
        self.assertEqual(self.run_main('--check', '--index', str(index), '--output', str(output))[0], 0)

    def test_check_fails_on_a_one_character_edit(self):
        index, output = self.make_tree(), self.tmp / 'CHANGELOG.md'
        output.write_text(self.script.render(index).replace('9.9.9', '9.9.8', 1), encoding='utf-8')
        code, _, err = self.run_main('--check', '--index', str(index), '--output', str(output))
        self.assertEqual(code, 1)
        self.assertIn('-## 9.9.8', err)

    def test_check_fails_when_the_file_is_missing(self):
        index = self.make_tree()
        self.assertEqual(self.run_main('--check', '--index', str(index),
                                       '--output', str(self.tmp / 'CHANGELOG.md'))[0], 1)

    def test_the_generated_file_ends_in_the_trailer(self):
        self.assertTrue(self.script.render(self.make_tree()).endswith('\n\n' + self.script.TRAILER))


#: A summary bullet of :file:`docs/source/changelog.rst`, capturing its version and date.
SUMMARY = re.compile(r'^\* \*\*(\S+)\*\* \(([^)]+)\) -- ', re.M)
#: A page's title line, capturing its version and date.
TITLE = re.compile(r'\A(\S+) -- (\S+)\n=+\n')


class RepositoryStateTests(unittest.TestCase):
    """The committed changelog pages and the file generated from them."""

    def setUp(self):
        self.script = load_script()
        shipped(DOCS / 'changelog.rst')
        self.index = DOCS / 'changelog.rst'
        self.toctree = self.script.read_toctree(self.index)

    def test_the_committed_changelog_is_in_step_with_the_newest_entry(self):
        self.assertTrue((ROOT / 'CHANGELOG.md').is_file(), 'CHANGELOG.md is missing')
        self.assertEqual((ROOT / 'CHANGELOG.md').read_text(encoding='utf-8'), self.script.render(self.index),
                         'run python util/changelog_md.py')

    def test_every_page_is_in_the_toctree_and_each_entry_is_a_page(self):
        pages = sorted('changelog/' + page.name[:-len('.rst')] for page in (DOCS / 'changelog').glob('*.rst'))
        self.assertEqual(sorted(self.toctree), pages)

    def test_every_page_is_a_final_release(self):
        for entry in self.toctree:
            with self.subTest(entry=entry):
                self.assertRegex(entry, r'\Achangelog/\d+\.\d+\.\d+\Z', 'a pre- or post-release gets no page')

    def test_the_summary_tracks_each_pages_own_title(self):
        summary = SUMMARY.findall(self.index.read_text(encoding='utf-8'))
        titles = []
        for entry in self.toctree:
            match = TITLE.match((DOCS / (entry + '.rst')).read_text(encoding='utf-8'))
            self.assertIsNotNone(match, '{} opens with no "<version> -- <date>" title'.format(entry))
            titles.append(match.groups())
        self.assertEqual(summary, titles, 'each summary bullet names its page, in toctree order, dated as it is')

    def test_each_reconstructed_page_says_so(self):
        for version in RECONSTRUCTED:
            with self.subTest(version=version):
                text = (DOCS / 'changelog' / (version + '.rst')).read_text(encoding='utf-8')
                self.assertRegex(TITLE.sub('', text, count=1).lstrip('\n'), r'\A\*Reconstructed from the git history')

    def test_the_root_toctree_lists_the_changelog(self):
        root = (DOCS / 'index.rst').read_text(encoding='utf-8')
        self.assertRegex(root, r'(?m)^   changelog$')


#: The ``[project.urls]`` table of :file:`pyproject.toml`, up to the next table.
URLS_TABLE = re.compile(r'^\[project\.urls\][ \t]*\n(.*?)(?=^\[|\Z)', re.M | re.S)


class ChangelogURLTests(unittest.TestCase):
    """The URL ``CHANGELOG.md`` ends in is the one the package metadata names."""

    def test_the_trailer_links_the_metadata_changelog_url(self):
        pyproject = ROOT / 'pyproject.toml'
        self.assertTrue(pyproject.is_file(), 'pyproject.toml is missing')
        table = URLS_TABLE.search(pyproject.read_text(encoding='utf-8'))
        self.assertIsNotNone(table, 'pyproject.toml has no [project.urls] table')
        url = re.search(r'^changelog[ \t]*=[ \t]*"([^"]*)"', table.group(1), re.M)
        self.assertIsNotNone(url, '[project.urls] names no changelog')
        self.assertEqual(url.group(1), load_script().DOCS_URL)
        try:
            import tomllib  # novermin
        except ImportError:  # before 3.11, where the regular expression alone reads it
            return
        with pyproject.open('rb') as file:
            self.assertEqual(tomllib.load(file)['project']['urls']['changelog'], url.group(1))


if __name__ == '__main__':
    unittest.main()
