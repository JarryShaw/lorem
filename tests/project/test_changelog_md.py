# -*- coding: utf-8 -*-
"""#139: :file:`util/changelog_md.py` generates ``CHANGELOG.md`` from the newest entry.

Each conversion rule has a test asserting both that the Markdown form arrived and
that the reStructuredText form is gone, since a rule firing in the wrong place and
one not firing at all both leave markup in the generated file. Others pin which
entry is newest (the toctree's first line, not a version sort, so the committed
toctree is held to descending version order), the role tables, the residual guard
and the entry line each complaint cites, ``--check``, which is worthless if it cannot
fail, the changelog pages themselves, what the source distribution ships of them,
and the trailer's URL against the package metadata's changelog URL and the README's
release-notes link.

Most tests build their own changelog tree in a temporary directory, so they pass on
a source distribution, which ships the changelog pages and no other file of
:file:`docs/`. The ones that read the rest of the tree skip there on a file it
leaves out, naming it, and fail a checkout missing it.

Plain :mod:`unittest`, as the script it loads.

"""

import contextlib
import importlib.util
import io
import pathlib
import re
import shutil
import tempfile
import textwrap
import tomllib
import unittest
from unittest import mock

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


#: One entry exercising every rule: a setext heading, a wrapped paragraph, ``*``
#: bullets whose text wraps, an ``:issue:`` role, a double-backtick literal, and a
#: footnote reference with its definition.
RULES_ENTRY = """\
9.9.9 -- 2026-01-02
===================

An entry whose prose is wrapped across
two source lines, so that rule 6 has
something to collapse.

* **Added** -- seeded draws [:issue:`12`], with a ``literal`` in it
  and a continuation line.
* **Fixed** -- empty pools [1]_.

.. [1] An empty pool is refused on the call, not on the first draw.
"""

#: An ``extlinks`` table with a slug role and a role without a caption, which
#: :data:`EXTLINKS` of the script has neither of, for the paths only they reach.
WIKI = {
    'wikipedia': ('https://en.wikipedia.org/wiki/%s', '%s'),
    'raw': ('https://example.org/r/%s', None),
}


def padded_entry(*tail, padding=60):
    """An entry whose one bullet wraps over ``padding`` source lines, then ``tail``.

    Rule 6 joins the lot onto one output line, so a construct in ``tail`` sits on a
    line of the entry far past the end of the converted body.

    """
    lines = [
        '9.9.9 -- 2026-01-02',
        '===================',
        '',
        '* **Added** -- a bullet whose prose wraps over many source lines, so that',
    ]
    lines += ['  padding line {} of the wrapped bullet.'.format(number) for number in range(1, padding + 1)]
    lines += ['  ' + line for line in tail]
    return '\n'.join(lines) + '\n'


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

    def as_written(self, entry=RULES_ENTRY):
        """Convert ``entry`` as :func:`render` does, with no dedent."""
        return self.script.convert(entry)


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

    def test_rule_1_a_mod_role_in_a_section_title_renders_as_a_code_span(self):
        title = ':mod:`lorem`'
        markdown = self.as_written('\n{}\n{}\n\nProse.\n'.format(title, '-' * len(title)))
        self.assertIn('### `lorem`\n', markdown)
        self.assertEqual(self.script.residual(markdown), [])

    def test_rule_2_leaves_an_rfc_role_to_the_guard(self):
        # Rule 2 has no ``:rfc:`` half, so an RFC role, with an anchor or without, is refused rather than copied.
        for role in (':rfc:`8259`', ':rfc:`8259#section-7`', ':rfc:`8259#section 7`'):
            with self.subTest(role=role):
                markdown = self.as_written(RULES_ENTRY + '\nSee {} for more.\n'.format(role))
                self.assertIn(role, markdown)
                self.assertTrue(any('role' in problem for problem in self.script.residual(markdown)),
                                'an :rfc: role was neither converted nor reported')

    def test_rule_4_converts_a_bullet_at_any_indent(self):
        self.assertEqual(self.as_written('* outer\n\n  * inner\n'), '- outer\n\n  - inner\n')

    def test_rule_6_paragraphs_and_bullets_are_unwrapped(self):
        markdown = self.as_written()
        self.assertIn('An entry whose prose is wrapped across two source lines, so that '
                      'rule 6 has something to collapse.', markdown)
        self.assertIn('with a `literal` in it and a continuation line.', markdown)
        # Only blank lines separate the blocks, so no line continues the one above.
        for line in markdown.split('\n'):
            if line and not line.startswith(('## ', '- ', '[^')):
                self.assertTrue(line[0].isupper(), '{!r} looks like a wrapped continuation line'.format(line[:50]))

    def test_rule_6_ends_a_block_at_a_heading_and_at_a_footnote(self):
        self.assertEqual(self.as_written('Intro\n\nSection\n-------\nText under it\nwraps.\n'),
                         'Intro\n\n### Section\nText under it wraps.\n')
        self.assertEqual(self.as_written('9.9.9\n=====\nText under it\nwraps.\n'), '## 9.9.9\nText under it wraps.\n')
        self.assertEqual(self.as_written('Added\n~~~~~\nText under it\nwraps.\n'), '#### Added\nText under it wraps.\n')
        self.assertEqual(self.as_written('.. [1] One\n   wraps.\n.. [2] Two.\n'), '[^1]: One wraps.\n[^2]: Two.\n')

    def test_rule_1_converts_a_title_only_where_it_starts_a_block(self):
        # docutils reads a title under a line of prose as part of the paragraph, so the guard refuses it.
        markdown = self.as_written('Intro\nSection\n-------\nText under it.\n')
        self.assertEqual(markdown, 'Intro Section ------- Text under it.\n')
        self.assertEqual([problem.split(': ')[1] for problem in self.script.residual(markdown)],
                         ['a setext underline joined into the prose above it'])

    def test_rule_1_reads_an_underline_as_docutils_does(self):
        # One punctuation character repeated, under a title that may end the entry; ``=-=-=`` is text.
        self.assertEqual(self.as_written('Title\n=-=-=\n\nProse.\n'), 'Title =-=-=\n\nProse.\n')
        self.assertEqual(self.as_written('Prose.\n\nFixed\n~~~~~\n'), 'Prose.\n\n#### Fixed\n')
        self.assertEqual(self.as_written('Prose.\n\nA\n-\n'), 'Prose.\n\n### A\n')

    def test_rule_6_collapses_blank_runs_and_drops_a_leading_one(self):
        markdown = self.as_written('\n\n9.9.9 -- 2026-01-02\n===================\n\n\n\n'
                                   'One paragraph.\n\n\nAnother.\n')
        self.assertEqual(markdown, '## 9.9.9 -- 2026-01-02\n\nOne paragraph.\n\nAnother.\n')

    def test_rule_7_escapes_a_hash_quote_or_tag_opening_a_paragraph_or_a_bullet(self):
        # docutils reads each as prose; Markdown, unescaped, as a heading, a block quote or HTML.
        # An autolink is a link to both, and GitHub breaks it once escaped.
        cases = {
            '## two hashes\nwraps.\n': '\\## two hashes wraps.\n',
            '# one hash\n': '\\# one hash\n',
            '> a quote\n': '\\> a quote\n',
            '<div>\n': '\\<div>\n',
            'Intro\n\n## after a blank line\n': 'Intro\n\n\\## after a blank line\n',
            'Section\n-------\n# under its title\n': '### Section\n\\# under its title\n',
            '* ## a bullet\n': '- \\## a bullet\n',
            '* # a bullet\n': '- \\# a bullet\n',
            '* > a bullet\n': '- \\> a bullet\n',
            '* <div> a bullet\n': '- \\<div> a bullet\n',
            '<https://example.com> opens it\n': '<https://example.com> opens it\n',
            '* <mailto:jarryshaw@icloud.com> opens it\n': '- <mailto:jarryshaw@icloud.com> opens it\n',
            # CommonMark's scheme is 2 to 32 characters, so one letter is no autolink.
            '<a:b> x\n': '\\<a:b> x\n',
            '<ab:c> x\n': '<ab:c> x\n',
        }
        wrong = {entry: self.as_written(entry) for entry in cases}
        self.assertEqual(wrong, cases)

    def test_rule_7_leaves_a_line_joined_onto_another_as_written(self):
        # Mid-line, Markdown reads each as text, and rule 6 joins a ``## `` line as docutils does.
        cases = {
            'A paragraph\n## two hashes\n': 'A paragraph ## two hashes\n',
            'A paragraph\n# one hash\n': 'A paragraph # one hash\n',
            'A paragraph\n> a quote\n': 'A paragraph > a quote\n',
            '* a bullet\n  # one hash\n': '- a bullet # one hash\n',
            '* a bullet\n  > a quote\n': '- a bullet > a quote\n',
        }
        wrong = {entry: self.as_written(entry) for entry in cases}
        self.assertEqual(wrong, cases)

    def test_rule_4_opens_a_bullet_only_where_docutils_does(self):
        # docutils reads a ``*`` or ``-`` line under a paragraph's line, or deeper under a bullet's
        # or a footnote's with no blank line between, as part of it, and one shallower than its
        # block's first line as a new list item.
        cases = {
            'A paragraph line\n* continues it\n': 'A paragraph line * continues it\n',
            'A paragraph line\n- continues it\n': 'A paragraph line - continues it\n',
            '* one\n* two\n- three\n': '- one\n- two\n- three\n',
            '* one wraps\n  on\n* two\n': '- one wraps on\n- two\n',
            '* A bullet line\n  * deeper continues it\n': '- A bullet line * deeper continues it\n',
            '* A bullet line\n  - deeper continues it\n': '- A bullet line - deeper continues it\n',
            '.. [1] A note.\n* a bullet\n': '[^1]: A note.\n- a bullet\n',
            '.. [1] A note line\n   * deeper continues it\n': '[^1]: A note line * deeper continues it\n',
            '.. [1] A note line\n   - deeper continues it\n': '[^1]: A note line - deeper continues it\n',
            '* a\n\n  later para\n* b\n': '- a\n\n  later para\n- b\n',
            '* a\n\n  * b\n\n    later\n  * c\n': '- a\n\n  - b\n\n    later\n  - c\n',
            # docutils warns that explicit markup ends without a blank line here, so Sphinx's
            # ``-W`` keeps this shape out of an entry.
            '.. [1] A note.\n\n   More of it.\n* a bullet\n': '[^1]: A note.\n\n    More of it.\n- a bullet\n',
            '* outer\n\n  * inner\n* next\n': '- outer\n\n  - inner\n- next\n',
            '* outer\n\n  * inner\n* next\n  * deeper continues it\n':
                '- outer\n\n  - inner\n- next * deeper continues it\n',
            'Section\n-------\nText line\n* continues it\n': '### Section\nText line * continues it\n',
        }
        wrong = {entry: self.as_written(entry) for entry in cases}
        self.assertEqual(wrong, cases)
        self.assertEqual([problem for entry in cases for problem in self.script.residual(self.as_written(entry))],
                         [])

    def test_rule_6_nests_a_block_at_its_bullets_text(self):
        # After a blank line, docutils nests a bullet or a paragraph at a bullet's text, and
        # Markdown nests one at that indent.
        cases = {
            '* A bullet\n\n  * nested after a blank line\n': '- A bullet\n\n  - nested after a blank line\n',
            '* One\n\n  * two in one\n\n    * three in two\n\n  * four beside two\n\n* five beside one\n':
                '- One\n\n  - two in one\n\n    - three in two\n\n  - four beside two\n\n- five beside one\n',
            '* A bullet\n\n  * nested\n  * and its sibling\n': '- A bullet\n\n  - nested\n  - and its sibling\n',
            '* A bullet\n\n  Its later paragraph\n\n  * nested after it\n':
                '- A bullet\n\n  Its later paragraph\n\n  - nested after it\n',
            '* A bullet\n\n  * # nested, rule 7 escapes it\n': '- A bullet\n\n  - \\# nested, rule 7 escapes it\n',
        }
        wrong = {entry: self.as_written(entry) for entry in cases}
        self.assertEqual(wrong, cases)
        self.assertEqual([problem for entry in cases for problem in self.script.residual(self.as_written(entry))],
                         [])

    def test_rule_6_moves_a_footnotes_later_blocks_to_four_columns(self):
        # docutils reads each indented block as part of footnote 1 and a flush one as body text,
        # and GitHub continues a footnote only through lines indented four columns.
        cases = {
            '.. [1] A note.\n\n   More of it.\n': '[^1]: A note.\n\n    More of it.\n',
            '.. [1] A note.\n\n   More of it.\n\nAfter.\n': '[^1]: A note.\n\n    More of it.\n\nAfter.\n',
            '.. [1] A note.\n\n   More of it\n   wraps onto here.\n':
                '[^1]: A note.\n\n    More of it wraps onto here.\n',
            '.. [1] A note.\n\n     Indented five.\n': '[^1]: A note.\n\n    Indented five.\n',
            '.. [1] A note.\n\n   * a bullet\n\n     its later paragraph\n':
                '[^1]: A note.\n\n    - a bullet\n\n      its later paragraph\n',
            '.. [1] A note.\n\n   * a bullet\n\n     its later paragraph\n\n   Back in the note.\n':
                '[^1]: A note.\n\n    - a bullet\n\n      its later paragraph\n\n    Back in the note.\n',
            '.. [1] A note\n       wraps.\n\n.. [2] B\n   wraps.\n\n   Later.\n':
                '[^1]: A note wraps.\n\n[^2]: B wraps.\n\n    Later.\n',
            '.. [1] A note.\n\n   More of it.\n\n* a bullet\n\n  its later paragraph\n':
                '[^1]: A note.\n\n    More of it.\n\n- a bullet\n\n  its later paragraph\n',
        }
        wrong = {entry: self.as_written(entry) for entry in cases}
        self.assertEqual(wrong, cases)
        self.assertEqual([problem for entry in cases for problem in self.script.residual(self.as_written(entry))],
                         [])


class NewestEntryTests(ChangelogTreeMixin):
    """The newest entry is the toctree's head, never a version sort."""

    def test_newest_is_the_toctree_head_not_a_version_sort(self):
        for head, other in (('1.9.0', '1.10.0'), ('1.10.0', '1.9.0')):
            with self.subTest(head=head):
                index = self.make_tree(index=INDEX.replace('{version}', '{version}\n   changelog/' + other),
                                       version=head)
                (self.tmp / 'changelog' / (other + '.rst')).write_text(ENTRY, encoding='utf-8')
                self.assertEqual(self.script.newest(index)[0], head)

    def test_an_explicit_title_is_reduced_to_the_docname(self):
        index = self.make_tree(index=INDEX.replace('changelog/{version}', 'Nine <changelog/{version}>'))
        self.assertEqual(self.script.newest(index)[0], '9.9.9')

    def test_a_missing_toctree_is_an_error(self):
        index = self.make_tree(index='Changelog\n=========\n')
        with self.assertRaises(ValueError) as caught:
            self.script.newest(index)
        self.assertEqual(str(caught.exception), 'no toctree directive in {}'.format(index))

    def test_an_empty_toctree_is_an_error(self):
        index = self.make_tree(index='.. toctree::\n   :hidden:\n')
        with self.assertRaisesRegex(ValueError, 'lists no entries'):
            self.script.newest(index)

    def test_a_head_naming_a_missing_file_is_an_error(self):
        index = self.make_tree(index=INDEX.replace('{version}', '0.0.0'))
        with self.assertRaises(FileNotFoundError):
            self.script.newest(index)

    def test_toctree_options_and_blank_lines_are_not_entries(self):
        self.assertEqual(self.script.read_toctree(self.make_tree()), ['changelog/9.9.9'])

    def test_an_entry_on_the_line_after_the_directive_is_read(self):
        # docutils reads a body that follows the directive line with no option or blank line.
        index = self.make_tree(index='.. toctree::\n   changelog/9.9.9\n   changelog/9.9.8\n')
        self.assertEqual(self.script.read_toctree(index), ['changelog/9.9.9', 'changelog/9.9.8'])

    def test_a_dedented_line_ends_the_toctree(self):
        index = self.make_tree(index=INDEX + '\nchangelog/9.9.8 is prose here, not an entry.\n\n.. note::\n\n'
                               '   changelog/9.9.7 is in the body of another directive.\n')
        self.assertEqual(self.script.read_toctree(index), ['changelog/9.9.9'])

    def test_dotted_version_is_not_mistaken_for_a_file_extension(self):
        version, entry = self.script.newest(self.make_tree())
        self.assertEqual((version, entry.name), ('9.9.9', '9.9.9.rst'))


class ExtlinksTests(ChangelogTreeMixin):
    """Rule 2's ``extlinks`` half, and its table pinned to the Sphinx configuration's."""

    def body(self, line):
        return self.as_written(RULES_ENTRY + '\n{}\n'.format(line))

    def test_the_constant_has_not_drifted_from_conf_py(self):
        conf = DOCS / 'conf.py'
        shipped(conf)
        self.assertEqual(self.script.CONF, conf)
        self.assertEqual(self.script.read_extlinks(conf), self.script.EXTLINKS)
        self.assertEqual(self.script.read_extlinks(), self.script.EXTLINKS)

    def test_a_conf_py_without_a_table_reads_as_empty(self):
        conf = self.tmp / 'conf.py'
        conf.write_text("project = 'lorem'\n", encoding='utf-8')
        self.assertEqual(self.script.read_extlinks(conf), {})

    def test_each_configured_role_becomes_a_link(self):
        gh = 'https://github.com/JarryShaw/lorem'
        cases = {
            ':issue:`29`': '[#29]({}/issues/29)'.format(gh),
            ':pr:`30`': '[#30]({}/pull/30)'.format(gh),
            ':discussion:`31`': '[#31]({}/discussions/31)'.format(gh),
        }
        markdown = self.body('\n\n'.join('See {} here.'.format(role) for role in cases))
        self.assertEqual([role for role, expected in cases.items() if 'See {} here.'.format(expected) not in markdown],
                         [])
        self.assertEqual(self.script.residual(markdown), [])

    def test_an_explicit_title_is_the_text_and_the_bracket_the_target(self):
        markdown = self.body('See :issue:`the empty pool <12>` now.')
        self.assertIn('See [the empty pool](https://github.com/JarryShaw/lorem/issues/12) now.', markdown)

    def test_a_slug_argument_is_carried_into_text_and_target(self):
        self.assertEqual(self.script.extlink('wikipedia', 'Lorem_ipsum', WIKI),
                         '[Lorem_ipsum](https://en.wikipedia.org/wiki/Lorem_ipsum)')
        self.assertEqual(self.script.extlink('wikipedia', 'Placeholder text <Lorem_ipsum>', WIKI),
                         '[Placeholder text](https://en.wikipedia.org/wiki/Lorem_ipsum)')

    def test_a_role_without_a_caption_is_titled_with_its_url(self):
        self.assertEqual(self.script.extlink('raw', '7', WIKI), '[https://example.org/r/7](https://example.org/r/7)')

    def test_markdown_metacharacters_are_escaped_in_text_and_target(self):
        # Sphinx emits HTML and needs none of this; in Markdown a ``]`` ends the
        # text early, and a space or ``)`` the destination.
        self.assertEqual(self.script.extlink('wikipedia', 'a [b] <Foo_(bar) baz>', WIKI),
                         r'[a \[b\]](https://en.wikipedia.org/wiki/Foo_%28bar%29%20baz)')

    def test_a_role_inside_a_wrapped_bullet_is_converted_in_place(self):
        markdown = self.as_written(RULES_ENTRY.replace('continuation line.', 'see :pr:`30`.'))
        self.assertIn('see [#30](https://github.com/JarryShaw/lorem/pull/30).', markdown)

    def test_the_conf_py_reader_parses_without_executing(self):
        # In the one form the reader reads, the table's ``}`` opening a line of its own, as conf.py has it.
        conf = self.tmp / 'conf.py'
        conf.write_text("raise SystemExit('executed')\n"
                        "extlinks = {\n    'bug': ('https://example.org/b/%s', 'bug %s'),\n}\n", encoding='utf-8')
        self.assertEqual(self.script.read_extlinks(conf), {'bug': ('https://example.org/b/%s', 'bug %s')})

    def test_conversion_does_not_need_conf_py(self):
        with mock.patch.object(self.script, 'CONF', pathlib.Path('/nonexistent/conf.py')):
            markdown = self.body('See :issue:`29`.')
        self.assertIn('[#29](https://github.com/JarryShaw/lorem/issues/29)', markdown)
        self.assertEqual(self.script.residual(markdown), [])

    def test_an_unknown_role_is_still_fatal(self):
        index = self.make_tree(entry=RULES_ENTRY + '\nSee :issue:`29` and :ref:`changelog` for more.\n')
        with self.assertRaises(self.script.ResidualMarkupError) as caught:
            self.script.render(index)
        self.assertIn(':ref:', str(caught.exception))
        self.assertNotIn(':issue:', str(caught.exception))


class PythonRoleTests(ChangelogTreeMixin):
    """Rule 2's Python-domain half: each role becomes a code span of the name Sphinx displays."""

    def body(self, line):
        return self.as_written(RULES_ENTRY + '\n{}\n'.format(line))

    def test_each_role_becomes_a_code_span_of_its_name(self):
        cases = {
            ':class:`lorem.LoremGenerator`': '`lorem.LoremGenerator`',
            ':exc:`ValueError`': '`ValueError`',
            ':attr:`lorem.LoremGenerator.pool`': '`lorem.LoremGenerator.pool`',
            ':data:`lorem.__version__`': '`lorem.__version__`',
            ':mod:`lorem`': '`lorem`',
            ':meth:`lorem.LoremGenerator.gen_word`': '`lorem.LoremGenerator.gen_word()`',
            ':func:`lorem.get_word`': '`lorem.get_word()`',
        }
        # One assertion over every role: a failing ``subTest`` can leave its
        # parent reported as passed.
        markdown = self.body('\n\n'.join('See {} here.'.format(role) for role in cases))
        self.assertEqual([role for role, expected in cases.items() if 'See {} here.'.format(expected) not in markdown],
                         [])
        self.assertEqual(self.script.residual(markdown), [])

    def test_a_tilde_keeps_only_the_last_component(self):
        markdown = self.body(':class:`~lorem.LoremGenerator` and :meth:`~lorem.LoremGenerator.gen_word`.')
        self.assertIn('`LoremGenerator` and `gen_word()`.', markdown)
        self.assertNotIn('lorem.', markdown)
        self.assertIn('`LoremGenerator` alone.', self.body(':class:`~LoremGenerator` alone.'))

    def test_a_leading_dot_is_dropped_from_the_name(self):
        markdown = self.body(':exc:`.ValueError`, :meth:`.LoremGenerator.gen_word` and :class:`~.LoremGenerator`.')
        self.assertIn('`ValueError`, `LoremGenerator.gen_word()` and `LoremGenerator`.', markdown)

    def test_an_explicit_title_is_shown_as_written(self):
        markdown = self.body(':meth:`LoremGenerator.gen_word <lorem.LoremGenerator.gen_word>`'
                             ' and :class:`LoremGenerator() <lorem.LoremGenerator>`.')
        self.assertIn('`LoremGenerator.gen_word` and `LoremGenerator()`.', markdown)
        self.assertNotIn('<lorem', markdown)

    def test_a_callable_already_ending_in_parentheses_gains_no_more(self):
        markdown = self.body(':meth:`.LoremGenerator.gen_word()` and :func:`!print`.')
        self.assertIn('`LoremGenerator.gen_word()` and `print()`.', markdown)
        self.assertNotIn('()()', markdown)

    def test_a_suppressed_link_keeps_the_rest_as_written(self):
        self.assertIn('`~lorem.LoremGenerator`.', self.body(':class:`!~lorem.LoremGenerator`.'))

    def test_the_domain_prefixed_spelling_is_converted_too(self):
        markdown = self.body(':py:class:`~lorem.LoremGenerator`.')
        self.assertIn('`LoremGenerator`.', markdown)
        self.assertNotIn(':py:', markdown)

    def test_a_role_entry_renders_without_residual_markup(self):
        index = self.make_tree(entry=RULES_ENTRY + '\n* raises :exc:`ValueError`\n'
                                                   '  from :meth:`~lorem.LoremGenerator.gen_word`.\n')
        rendered = self.script.render(index)
        self.assertIn('- raises `ValueError` from `gen_word()`.', rendered)
        self.assertNotIn(':exc:', rendered)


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
        # The source distribution ships the entries, so this runs there too.
        pages = DOCS / 'changelog'
        shipped(pages)
        self.assertEqual(self.script.INDEX.parent / 'changelog', pages)
        self.assertTrue(list(pages.glob('*.rst')), 'no entries under {}'.format(pages))
        for page in sorted(pages.glob('*.rst')):
            with self.subTest(page=page.name):
                body, sources = self.script.convert_traced(page.read_text(encoding='utf-8'))
                self.assertEqual(self.script.residual(body, sources), [])

    def refuse(self, tail, expected):
        """Assert :data:`RULES_ENTRY` ending in ``tail`` is refused, naming ``expected``."""
        index = self.make_tree(entry=RULES_ENTRY + tail)
        with self.assertRaises(self.script.ResidualMarkupError) as caught:
            self.script.render(index)
        self.assertIn(expected, str(caught.exception))

    def test_an_anonymous_hyperlink_reference_is_fatal(self):
        self.refuse('\nSee `the docs <https://lorem.readthedocs.io/>`__ for more.\n', 'hyperlink reference')

    def test_a_substitution_reference_is_fatal(self):
        self.refuse('\nShipped in |version| of the library.\n', 'substitution')

    def test_a_field_list_is_fatal(self):
        self.refuse('\n:Author: Jarry Shaw\n:Version: 9.9.9\n', 'field list')

    def test_a_line_block_is_fatal(self):
        self.refuse('\n| One line\n| Another line\n', 'line block')

    def test_a_grid_table_is_fatal(self):
        self.refuse('\n+----------+----------+\n| Column A | Column B |\n+==========+==========+\n'
                    '| a        | b        |\n+----------+----------+\n', 'grid table')

    def test_a_simple_table_is_fatal(self):
        self.refuse('\n========  ========\nColumn A  Column B\n========  ========\na         b\n'
                    '========  ========\n', 'simple table')

    def test_an_unconverted_bullet_is_fatal(self):
        self.refuse('\n*\tA tabbed bullet.\n', 'unconverted bullet')

    def test_a_setext_underline_left_on_its_own_line_is_fatal(self):
        for line in ('=' * 8, '~' * 8):
            with self.subTest(line=line[0]):
                self.refuse('\nSome prose.\n\n{}\n\nMore prose.\n'.format(line), 'leftover setext underline')

    def test_a_sub_heading_underline_joined_into_the_prose_is_fatal(self):
        # ``^`` is outside rule 1's levels, so rule 6 joins it onto its title.
        self.refuse('\nA sub heading\n^^^^^^^^^^^^^\n\nSome prose.\n', 'setext underline joined')

    def test_dash_and_tilde_sub_headings_become_atx_headings(self):
        rendered = self.script.render(self.make_tree(
            entry=RULES_ENTRY + '\nA section\n---------\n\nAdded\n~~~~~\n\nSome prose.\n'))
        self.assertIn('### A section', rendered)
        self.assertIn('#### Added', rendered)
        self.assertNotIn('A section ---------', rendered)
        self.assertNotIn('Added ~~~~~', rendered)

    def test_an_over_long_underline_is_fatal(self):
        # Rule 1 needs an exact-length underline; reStructuredText accepts a longer one.
        for underline in ('=' * 18, '-' * 18, '~' * 18):
            with self.subTest(underline=underline[0]):
                self.refuse('\nA sub heading\n{}\n\nSome prose.\n'.format(underline), 'setext underline joined')

    def test_a_definition_list_is_fatal(self):
        # docutils reads a line indented under a paragraph's line as a definition, which no rule converts.
        self.refuse('\nA term\n  its definition.\n', 'definition list')
        self.refuse('\n.. [2] A note.\n\n   A term\n     its definition.\n', 'definition list')

    def test_an_indented_block_is_fatal(self):
        # docutils reads a block indented other than to a bullet's text or a footnote's body as a block
        # quote or a definition list, which no rule converts.
        cases = {
            'an indented paragraph': '\nA paragraph.\n\n  An indented one.\n',
            'an indented bullet under a paragraph': '\nA paragraph.\n\n  * An indented bullet.\n',
            "a paragraph deeper than a bullet's text": '\n* A bullet.\n\n    A deeper paragraph.\n',
            "a paragraph deeper than a footnote's body": '\n.. [2] A note\n   wraps.\n\n     A deeper paragraph.\n',
            'four columns under [^a]:, since only a digit label is a footnote': '\n[^a]: A note.\n\n    later\n',
            "a paragraph shallower than a footnote's first indented line":
                '\n.. [2] A note.\n\n       Later.\n\n   Shallower.\n',
            "a footnote's wrapped line deeper than its later paragraph":
                '\n.. [2] A note\n       wraps.\n\n   Later.\n',
        }
        for name, tail in cases.items():
            with self.subTest(name):
                self.refuse(tail, 'block quote')

    def test_an_indented_continuation_of_a_bullet_or_a_footnote_is_not_a_leftover(self):
        cases = {
            'a wrapped bullet': '* A bullet\n  wraps onto here.\n',
            'a wrapped footnote': '.. [1] A note\n   wraps onto here.\n',
            "a footnote's later paragraph": '.. [1] A note.\n\n   More of it.\n',
            'a flush paragraph': 'A paragraph\nwraps onto here.\n',
        }
        found = {name: self.script.residual(self.as_written(entry)) for name, entry in cases.items()}
        self.assertEqual(found, dict.fromkeys(cases, []))

    def test_the_generated_files_own_trailer_is_not_a_leftover(self):
        self.assertEqual(self.script.residual(self.script.render(self.make_tree(entry=RULES_ENTRY))), [])

    def test_markup_quoted_inside_a_code_span_is_not_a_leftover(self):
        markdown = self.as_written(RULES_ENTRY + '\nPyPI rejected a Sphinx-only ``:mod:`` role in ``README.rst``.\n')
        self.assertEqual(self.script.residual(markdown), [])


class ComplaintLocationTests(ChangelogTreeMixin):
    """A complaint cites the entry line holding the construct, not a converted-body line."""

    def complaints(self, entry):
        """Render ``entry``, which must be refused, and return its complaints."""
        index = self.make_tree(entry=entry)
        with self.assertRaises(self.script.ResidualMarkupError) as caught:
            self.script.render(index)
        return [line.strip() for line in str(caught.exception).split('\n') if line.strip().startswith('line ')]

    def cited(self, complaints):
        """The line numbers ``complaints`` point at."""
        numbers = []
        for complaint in complaints:
            found = re.match(r'line (\d+):', complaint)
            self.assertIsNotNone(found, '{!r} cites no line'.format(complaint))
            numbers.append(int(found.group(1)))
        return numbers

    def test_a_block_quote_cites_its_own_line(self):
        entry = RULES_ENTRY + '\nA paragraph.\n\n  Quoted.\n\nMore prose.\n'
        number, = self.cited(self.complaints(entry))
        self.assertEqual(entry.split('\n')[number - 1], '  Quoted.')

    def test_a_cited_line_holds_the_construct_and_lies_past_the_body(self):
        entry = padded_entry('and then :term:`sys.modules` at the very end.')
        number, = self.cited(self.complaints(entry))
        self.assertIn(':term:`sys.modules`', entry.split('\n')[number - 1])
        # Counted in the converted body, the number could never reach that far.
        self.assertGreater(number, len(self.script.convert(entry).split('\n')))

    def test_constructs_joined_onto_one_line_keep_their_own_lines(self):
        entry = padded_entry('first :term:`sys.modules`,', 'then :envvar:`HOME`,', 'and last :ref:`dict`.')
        joined = [line for line in self.script.convert(entry).split('\n') if ':term:' in line]
        self.assertEqual(len(joined), 1, 'the three roles were meant to be joined')
        self.assertIn(':ref:', joined[0], 'the three roles were meant to be joined')
        numbers = self.cited(self.complaints(entry))
        self.assertEqual(len(set(numbers)), 3, 'three constructs on three source lines cited {}'.format(numbers))
        for number, role in zip(numbers, (':term:', ':envvar:', ':ref:')):
            self.assertIn(role, entry.split('\n')[number - 1], 'line {} does not hold {}'.format(number, role))

    def test_a_construct_opening_a_paragraph_cites_its_own_line(self):
        entry = RULES_ENTRY + '\n:term:`sys.modules` opens a paragraph.\n'
        number, = self.cited(self.complaints(entry))
        self.assertEqual(entry.split('\n')[number - 1], ':term:`sys.modules` opens a paragraph.')

    def test_a_construct_in_a_title_cites_the_title_line(self):
        entry = RULES_ENTRY + '\nThe |version| section\n---------------------\n\nProse.\n'
        number, = self.cited(self.complaints(entry))
        self.assertEqual(entry.split('\n')[number - 1], 'The |version| section')

    def test_a_construct_closing_a_paragraph_cites_its_own_line(self):
        entry = RULES_ENTRY + '\nA paragraph that ends on |x|.\n\nThe next one.\n'
        number, = self.cited(self.complaints(entry))
        self.assertEqual(entry.split('\n')[number - 1], 'A paragraph that ends on |x|.')

    def test_complaints_arrive_in_the_entrys_order(self):
        # The patterns list the hyperlink before the substitution; a reader walks the file.
        entry = RULES_ENTRY + '\nA |substitution| reference.\n\nA `link <https://example.invalid/>`_ reference.\n'
        numbers = self.cited(self.complaints(entry))
        self.assertEqual(len(numbers), 2, 'expected one substitution and one link')
        self.assertEqual(numbers, sorted(numbers), 'complaints are out of order')
        self.assertIn('|substitution|', entry.split('\n')[numbers[0] - 1])

    def test_complaints_follow_the_line_numbers_not_their_text(self):
        complaints = self.script.residual('A |sub| here.\n' + '\n' * 8 + 'A `link <https://example.invalid/>`_.\n')
        self.assertEqual([complaint.split(':')[0] for complaint in complaints],
                         ['converted line 1', 'converted line 10'])

    def test_two_unreached_literals_are_two_located_complaints(self):
        # Rule 3's ``[^`]+`` cannot cross a backtick, so only the guard sees these.
        entry = padded_entry('an ``a`b`` literal,', 'and a ``c`d`` literal.')
        complaints = self.complaints(entry)
        numbers = self.cited(complaints)
        self.assertEqual(len(complaints), 2, complaints)
        self.assertIn('`` literal', complaints[0])
        self.assertIn('``a`b``', entry.split('\n')[numbers[0] - 1])
        self.assertIn('``c`d``', entry.split('\n')[numbers[1] - 1])

    def test_residual_without_a_source_map_says_which_frame_it_counted(self):
        text = RULES_ENTRY + '\nSee :ref:`changelog` for more.\n'
        unmapped = self.script.residual(self.script.convert(text))
        mapped = self.script.residual(*self.script.convert_traced(text))
        self.assertEqual(len(unmapped), 1)
        self.assertTrue(unmapped[0].startswith('converted line '), unmapped[0])
        number = int(re.match(r'converted line (\d+):', unmapped[0]).group(1))
        self.assertIn(':ref:`changelog`', self.script.convert(text).split('\n')[number - 1])
        self.assertEqual(len(mapped), 1)
        self.assertTrue(mapped[0].startswith('line '), mapped[0])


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
        self.assertEqual(output.read_text(encoding='utf-8'), self.script.render(index))

    def test_check_passes_when_the_file_is_in_step(self):
        index, output = self.make_tree(), self.tmp / 'CHANGELOG.md'
        output.write_text(self.script.render(index), encoding='utf-8')
        code, out, _ = self.run_main('--check', '--index', str(index), '--output', str(output))
        self.assertEqual(code, 0)
        self.assertIn('in step', out)

    def test_check_fails_on_a_one_character_edit(self):
        index, output = self.make_tree(), self.tmp / 'CHANGELOG.md'
        output.write_text(self.script.render(index).replace('9.9.9', '9.9.8', 1), encoding='utf-8')
        code, _, err = self.run_main('--check', '--index', str(index), '--output', str(output))
        self.assertEqual(code, 1)
        self.assertIn('drifted', err)
        # A unified diff of what moved, one line of the file per line.
        self.assertIn('\n-## 9.9.8 -- 2099-01-01\n+## 9.9.9 -- 2099-01-01\n', err)

    def test_check_fails_when_only_the_final_newline_differs(self):
        index, output = self.make_tree(), self.tmp / 'CHANGELOG.md'
        want = self.script.render(index)
        for why, have in (('lost', want[:-1]), ('doubled', want + '\n')):
            with self.subTest(newline=why):
                with open(str(output), 'w', encoding='utf-8', newline='') as file:
                    file.write(have)
                code, _, err = self.run_main('--check', '--index', str(index), '--output', str(output))
                self.assertEqual(code, 1)
                self.assertIn('drifted', err)

    def test_check_fails_when_the_file_is_missing(self):
        index = self.make_tree()
        code, _, err = self.run_main('--check', '--index', str(index), '--output', str(self.tmp / 'CHANGELOG.md'))
        self.assertEqual(code, 1)
        self.assertIn('drifted', err)

    def test_the_generated_file_ends_in_the_trailer(self):
        markdown = self.script.render(self.make_tree())
        self.assertTrue(markdown.endswith('\n\n---\n\nFull changelog: <{}>\n'.format(self.script.DOCS_URL)),
                        markdown[-120:])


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
        # What a bare ``python util/changelog_md.py`` reads and writes.
        self.assertEqual((self.script.INDEX, self.script.OUTPUT), (self.index, ROOT / 'CHANGELOG.md'))
        self.assertTrue(self.script.OUTPUT.is_file(), 'CHANGELOG.md is missing')
        self.assertEqual(self.script.OUTPUT.read_text(encoding='utf-8'), self.script.render(),
                         'run python util/changelog_md.py')

    def test_every_page_is_in_the_toctree_and_each_entry_is_a_page(self):
        pages = sorted('changelog/' + page.name[:-len('.rst')] for page in (DOCS / 'changelog').glob('*.rst'))
        self.assertEqual(sorted(self.toctree), pages)

    def test_every_page_is_a_final_release(self):
        for entry in self.toctree:
            with self.subTest(entry=entry):
                self.assertRegex(entry, r'\Achangelog/\d+\.\d+\.\d+\Z', 'a pre- or post-release gets no page')

    def test_the_toctree_lists_the_newest_release_first(self):
        """In descending version order, as ``CHANGELOG.md``, and so the release body, is the first entry's."""
        versions = [tuple(map(int, match.groups())) for entry in self.toctree
                    for match in [re.fullmatch(r'changelog/(\d+)\.(\d+)\.(\d+)', entry)] if match is not None]
        self.assertTrue(versions)
        self.assertEqual(versions, sorted(set(versions), reverse=True), 'list each release once, the newest first')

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
        self.assertRegex(root, r'(?m)^\.\. toctree::\n(?:   :.*\n)*\n   changelog\n')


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
        with pyproject.open('rb') as file:
            self.assertEqual(tomllib.load(file)['project']['urls']['changelog'], url.group(1))

    def test_the_trailer_links_the_readme_release_notes_link(self):
        # README.md is PyPI's project description, so its link is read away from the repository too.
        readme = ROOT / 'README.md'
        self.assertTrue(readme.is_file(), 'README.md is missing')
        linked = re.search(r'(?m)^Release notes are [^\[\n]*\[[^\]\n]+\]\(([^)\s]+)\)',
                           readme.read_text(encoding='utf-8'))
        self.assertIsNotNone(linked, 'README.md has no release-notes link')
        self.assertEqual(linked.group(1), load_script().DOCS_URL)


class SourceDistributionTests(unittest.TestCase):
    """The source distribution ships ``CHANGELOG.md``, the newest release, and the pages, every release."""

    def test_the_source_distribution_ships_the_changelog(self):
        manifest = ROOT / 'MANIFEST.in'
        shipped(manifest)
        text = manifest.read_text(encoding='utf-8')
        self.assertRegex(text, r'(?m)^include CHANGELOG\.md$')
        self.assertRegex(text, r'(?m)^recursive-include docs/source/changelog \*\.rst$')


if __name__ == '__main__':
    unittest.main()
