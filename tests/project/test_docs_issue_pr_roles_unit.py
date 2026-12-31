# -*- coding: utf-8 -*-
"""#167: rendered text cites this repository's issues, pull requests and Discussions by role.

Sphinx renders ``.rst`` pages, docstrings and ``#:`` attribute doc-comments, and
there an issue is cited as ``:issue:`NNN```, a pull request as ``:pr:`NNN``` and a
Discussion as ``:discussion:`NNN```. The roles render the same ``#NNN`` caption a
hand-written link would, from one template in :file:`docs/source/conf.py`, and
they say which of the three the number is. A bare ``#NNN`` in rendered text is not
a link at all. Plain ``#`` comments, tests and other unrendered files keep
``#NNN``.

* :class:`ScannerTests` -- the scanners skip literals, code blocks, comments,
  link captions and URL fragments, and flag the rest; a link to an issue, a pull
  request or a Discussion of this repository is flagged at its URL, whatever form
  of link holds it, and one with a fragment, a further path or a suffix is skipped.
* :class:`KindTests` -- up to :data:`NEWEST`, an ``:issue:`` or ``:pr:`` role is
  flagged when :data:`KINDS` records its number as the other kind or as neither,
  and a ``:discussion:`` role when it records the number at all, as GitHub numbers
  issues, pull requests and Discussions from one sequence; a role above
  :data:`NEWEST` is skipped.
* :class:`RefreshScriptTests` -- :file:`util/issue_pr_kinds.py` writes
  :data:`KINDS_FILE` in its committed form from every page of the tracker, whose
  items its ``--jq`` filter, run with ``jq``, reads as issues and pull requests,
  and fails on an error or an empty tracker. The script needs Python 3.7, so these
  skip below it.
* :class:`RenderedTextTests` -- no ``.rst`` page under :file:`docs/source`, no
  :file:`lorem/` docstring and no ``#:`` doc-comment holds the URL of an issue, a
  pull request or a Discussion of this repository, in a link of any form or on its
  own, a bare ``#NNN`` or a role :func:`wrong_kinds` flags.

Links to other repositories, and to an issue, a pull request or a Discussion with
a fragment, a further path or a suffix, such as a comment, a pull request's files
or its ``.diff``, keep their explicit URLs, which a role cannot express;
``GH-NNN`` is a deliberate issue form and a Unicode report such as
``UAX #29`` names no issue, so neither is matched. Everything is read as text or
parsed with :mod:`ast` and :mod:`tokenize`; :mod:`lorem` is not imported and
nothing is built. The source distribution ships only the changelog pages of
:file:`docs/`, so there the scans of the repository skip. Ported from DictDumper's,
itself from PyPCAPKit's.

"""

#: Test tier (#172): reads the docs and drives util/issue_pr_kinds.py, which runs on one interpreter.
__tier__ = 'LATEST'

import ast
import importlib
import io
import itertools
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import tokenize
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[2]
SOURCE_DIR = ROOT / 'docs' / 'source'
PACKAGE = ROOT / 'lorem'


def _anycase(text):
    """A pattern matching ``text`` in any case, as Python 3.5 has no scoped ``(?i:...)`` flag."""
    return ''.join('[{}{}]'.format(char.lower(), char.upper()) if char.isalpha() else re.escape(char)
                   for char in text)


#: The URL of an issue, a pull request or a Discussion of this repository, which
#: makes a hand-written link whatever form holds it: an inline link, a standalone
#: URL or a named or an anonymous target. ``http``, a ``www.`` host and any case
#: of the scheme, the host, the owner and the repository match too. It ends at the
#: number, or a ``/`` after it, where what follows past any closing punctuation is
#: a space, a ``>`` or the end, so one with a fragment, a further path or a suffix,
#: such as a comment on an issue, a pull request's files or its ``.diff``, is not
#: matched: no role can express it.
HAND_LINK = re.compile(
    '{}?://(?:{})?{}'.format(_anycase('https'), _anycase('www.'), _anycase('github.com/JarryShaw/lorem'))
    + r'''/(?:issues|pull|discussions)/\d+/?(?=[.,;:!?)\]'"]*(?:[\s>]|$))''')

#: A bare ``#NNN``. The look-behind leaves out URL fragments (``page#12``),
#: character references (``&#12;``) and ``##12``.
BARE_NUMBER = re.compile(r'(?<![\w&#/])#\d+(?![\w-])')

#: A Unicode report cited by its number, such as ``UAX #29``, which names no
#: issue or pull request.
UNICODE_REPORT = re.compile(r'\bU(?:AX|TR|TS)\s+#\d+')

#: An ``:issue:``, ``:pr:`` or ``:discussion:`` role, with or without a caption,
#: and its number.
ROLE = re.compile(r'(?<![\w`]):(issue|pr|discussion):`(?:[^`<]*<)?(\d+)>?`')

#: Each issue and pull request number of this repository's tracker, mapped to the
#: role it takes, as ``python util/issue_pr_kinds.py`` last wrote them; re-run it to
#: check a role citing a number above :data:`NEWEST`.
KINDS_FILE = pathlib.Path(__file__).resolve().with_name('issue_pr_roles_fixtures') / 'kinds.json'
KINDS = {number: kind for kind, numbers in json.loads(KINDS_FILE.read_text('utf-8')).items()
         for number in numbers}
#: The highest number :data:`KINDS` records. A lower one it lacks, such as a
#: Discussion's, is neither an issue nor a pull request.
NEWEST = max(KINDS)

#: Each kind :data:`KINDS` records, as a failure message names it.
KIND_NAMES = {'issue': 'an issue', 'pr': 'a pull request'}

#: An inline literal, which renders verbatim.
INLINE_LITERAL = re.compile(r'``.+?``', re.DOTALL)

#: Interpreted text that is already a link or a role: a phrase reference, with
#: or without an embedded target, or a role's argument. Its text is the link's
#: own caption, such as a section title that names an issue, so a ``#NNN`` in it
#: is not a bare number. One to an issue, a pull request or a Discussion of this
#: repository is caught as a :data:`HAND_LINK` before this is removed.
INTERPRETED = re.compile(r'(?<![\w`]):[\w:+.-]+:`[^`]*`|(?<![\w:`])`[^`]+`_{1,2}')

#: Directives whose body renders verbatim, or is not text at all.
LITERAL_DIRECTIVES = frozenset({
    'code', 'code-block', 'sourcecode', 'literalinclude', 'highlight', 'doctest',
    'testcode', 'testoutput', 'mermaid', 'math', 'raw', 'graphviz',
})

#: An explicit markup start: a directive, a target, a substitution or a footnote.
#: Spaces follow its ``..``, or tabs, which this reads unexpanded where docutils
#: and Sphinx expand them.
DIRECTIVE = re.compile(r'\.\.[ \t]+([\w:-]+)::')

#: Explicit markup that is not a comment: a hyperlink target, a substitution
#: definition or a footnote.
NOT_COMMENT = ('.. _', '.. |', '.. [')

#: A bullet or an enumerator opening a list item, before the item's text, as in
#: docutils' ``Body.patterns``; one may follow another, nesting an item in an item.
ITEM = re.compile(r'(?:[-+*\u2022\u2023\u2043]|\(?(?:[0-9]+|[a-z]|[A-Z]|[ivxlcdm]+|[IVXLCDM]+|#)\)'
                  r'|(?:[0-9]+|[a-z]|[A-Z]|[ivxlcdm]+|[IVXLCDM]+|#)\.)(?: +|$)')

#: A field marker, before its body's first line, as in docutils' ``Body.patterns``.
FIELD = re.compile(r':(?![: ])(?:[^:\\]|\\.|:(?![ `]|$))*(?<! ):(?: +|$)')

#: A character opening a quoted literal block, docutils' ``nonalphanum7bit``.
QUOTE = re.compile(r'[!-/:-@\[-`{-~]')

#: The statements an attribute docstring follows; Python 3.5 has no annotated assignment.
ASSIGNMENTS = tuple(getattr(ast, name) for name in ('Assign', 'AnnAssign') if hasattr(ast, name))


def docs():
    """Skip the caller where the Sphinx project is missing, as in the source distribution, whose
    :file:`docs/` holds only the changelog pages."""
    conf = SOURCE_DIR / 'conf.py'
    if not conf.is_file():
        raise unittest.SkipTest('{} is not shipped in the source distribution'.format(
            conf.relative_to(ROOT).as_posix()))


def kinds_script():
    """:file:`util/issue_pr_kinds.py`, imported as ``util.issue_pr_kinds``; it needs Python 3.7, so the caller
    skips below it."""
    if sys.version_info < (3, 7):
        raise unittest.SkipTest('util/issue_pr_kinds.py needs Python 3.7')
    return importlib.import_module('util.issue_pr_kinds')


def _indent(line):
    return len(line) - len(line.lstrip())


def _opening(line):
    """Where ``line``'s reST starts, past its indent, any :data:`ITEM` and a :data:`FIELD`,
    and where that field marker starts, or :data:`None` for a line opening no field."""
    start = _indent(line)
    item = ITEM.match(line, start)
    while item is not None:
        start = item.end()
        item = ITEM.match(line, start)
    field = FIELD.match(line, start)
    return (start, None) if field is None else (field.end(), start)


def _body(lines, index, field):
    """The indent of the body of a field marked at column ``field`` of ``lines[index]``:
    the least of its lines after, those indented past ``field`` up to the first that is
    not, as docutils' ``get_first_known_indented`` takes it, or for none one past
    ``field``, where none opens."""
    indents = []
    for line in lines[index + 1:]:
        if line.strip():
            if _indent(line) <= field:
                break
            indents.append(_indent(line))
    return min(indents, default=field + 1)


def _quoted(lines, index, indent):
    """The index past the quoted literal block after ``lines[index]``, a paragraph
    ending ``::`` whose block is past ``indent``, or ``index + 1`` for none: as
    docutils' ``QuotedLiteralBlock`` reads one, its next line that is not blank opens
    at ``indent`` with a :data:`QUOTE`, and it holds each line right after that
    opening there with the same character."""
    first = next((n for n in range(index + 1, len(lines)) if lines[n].strip()), None)
    if first is None or lines[first][:indent].strip() or not QUOTE.match(lines[first], indent):
        return index + 1
    end = first + 1
    while end < len(lines) and lines[end][:indent + 1] == lines[first][:indent + 1]:
        end += 1
    return end


def rendered_lines(text):
    """``text`` with comments and literal or code blocks blanked, line for line.

    reST comments do not render, and a literal block or a code directive renders
    verbatim, so neither can hold a role. A blanked line stays in place as an
    empty string, which keeps the line numbers of what is left. A line's markup
    is read past any bullet, enumerator or field marker (:func:`_opening`), and a
    block it opens holds the lines indented past that, or in a field past its
    :func:`_body`, as docutils indents a list item's body and a field's, or is a
    paragraph's :func:`_quoted` literal block. A directive's name matches in any
    case, as docutils matches it.

    """
    lines = text.splitlines()
    out = []
    skip_deeper_than = None
    literal_next, doctest, base, quote = False, False, 0, 0
    for index, line in enumerate(lines):
        stripped = line.strip()
        if index < quote:
            out.append('')
            continue
        if doctest:
            # A doctest block runs until the next blank line.
            doctest = bool(stripped)
            out.append('')
            continue
        if skip_deeper_than is not None:
            if not stripped or _indent(line) > skip_deeper_than:
                out.append('')
                continue
            skip_deeper_than = None
        if literal_next and stripped:
            literal_next = False
            # The literal block is whatever follows, indented deeper than the
            # paragraph that introduced it.
            if _indent(line) > base:
                skip_deeper_than = base
                out.append('')
                continue
        start, field = _opening(line)
        markup = line[start:].rstrip()
        block = start if field is None else _body(lines, index, field)  # what a block opened here is past
        if markup.startswith('>>>'):
            doctest = True
            out.append('')
            continue
        directive = DIRECTIVE.match(markup)
        if directive is not None:
            if directive.group(1).lower() in LITERAL_DIRECTIVES:
                skip_deeper_than = block
                out.append('')
                continue
            out.append(line)
            continue
        if (markup == '..' or markup.startswith('.. ')) and not markup.startswith(NOT_COMMENT):
            # A comment: ``..`` followed by anything that is not explicit markup.
            skip_deeper_than = block
            out.append('')
            continue
        if markup.endswith('::'):  # not a field marker's own colons, as in ``:F::``
            base = block
            quote = _quoted(lines, index, base)
            literal_next = quote == index + 1
            # ``Text::`` renders ``Text:``, so the paragraph itself still counts.
        out.append(line)
    return out


def _blank(match):
    """The newlines of ``match``, so that removing it keeps the line numbers."""
    return '\n' * match.group().count('\n')


def scan_text(text, first_line=1):
    """The line and text of each hand-written link's URL and bare ``#NNN`` in ``text``.

    Inline literals render verbatim, so they are removed first; then the
    hand-written links are reported at their URLs, and every link, role and
    :data:`UNICODE_REPORT` is removed, so that neither a caption nor a report's
    number is read as a bare number.

    """
    body = INLINE_LITERAL.sub(_blank, '\n'.join(rendered_lines(text)))
    for match in HAND_LINK.finditer(body):
        yield first_line + body.count('\n', 0, match.start()), match.group()
    rest = UNICODE_REPORT.sub(_blank, INTERPRETED.sub(_blank, body))
    for match in BARE_NUMBER.finditer(rest):
        yield first_line + rest.count('\n', 0, match.start()), match.group()


def _string(node):
    """The text of ``node`` where it is a string literal standing as a statement, else :data:`None`.

    Python 3.8 and later parse a literal as ``ast.Constant``, earlier ones as ``ast.Str``, which 3.14 removed,
    so each is matched by its name. Before 3.8 a string's line number is that of its last line.

    """
    if not isinstance(node, ast.Expr):
        return None
    kind = type(node.value).__name__
    if kind == 'Constant':
        text = node.value.value
    elif kind == 'Str':
        text = node.value.s
    else:
        return None
    return text if isinstance(text, str) else None


def docstrings(source):
    """The first line and text of each docstring, attribute docstrings included."""
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        body = node.body
        for index, child in enumerate(body):
            text = _string(child)
            if text is None:
                continue
            # A docstring, or an attribute docstring right after an assignment.
            if index == 0 or isinstance(body[index - 1], ASSIGNMENTS):
                yield child.lineno, text


def comments_in(source):
    """The line and text of each ``#`` comment of ``source``, in order."""
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type == tokenize.COMMENT:
            yield token.start[0], token.string


def doc_comments(source):
    """The first line and joined text of each run of consecutive ``#:`` comments."""
    start, block, last = 0, [], -1
    for line, comment in comments_in(source):
        if not comment.startswith('#:'):
            continue
        if block and line != last + 1:
            yield start, '\n'.join(block)
            block = []
        if not block:
            start = line
        block.append(comment[2:])
        last = line
    if block:
        yield start, '\n'.join(block)


def scan_python(source):
    """Every match in the docstrings and ``#:`` doc-comments of ``source``."""
    for line, text in docstrings(source):
        yield from scan_text(text, line)
    for line, text in doc_comments(source):
        yield from scan_text(text, line)


def scan_roles(text, first_line=1):
    """The line, role and number of each ``:issue:``, ``:pr:`` and ``:discussion:`` role in ``text``."""
    body = INLINE_LITERAL.sub(_blank, '\n'.join(rendered_lines(text)))
    for match in ROLE.finditer(body):
        yield first_line + body.count('\n', 0, match.start()), match.group(1), int(match.group(2))


def rendered_texts():
    """The path, first line and text of each ``.rst`` page, docstring and ``#:`` doc-comment."""
    for path in sorted(SOURCE_DIR.rglob('*.rst')):
        yield path.relative_to(ROOT).as_posix(), 1, path.read_text(encoding='utf-8')
    for path in sorted(PACKAGE.rglob('*.py')):
        name, source = path.relative_to(ROOT).as_posix(), path.read_text(encoding='utf-8')
        for line, text in itertools.chain(docstrings(source), doc_comments(source)):
            yield name, line, text


def repository_matches():
    """Every match in the rendered text of the repository."""
    return [(name, line, text) for name, first, body in rendered_texts()
            for line, text in scan_text(body, first)]


def repository_roles():
    """Every ``:issue:``, ``:pr:`` and ``:discussion:`` role in the rendered text of the repository."""
    return [(name, line, role, number) for name, first, body in rendered_texts()
            for line, role, number in scan_roles(body, first)]


def wrong_kinds(roles, kinds):
    """Each role up to the highest number in ``kinds`` whose number is of another kind.

    GitHub numbers issues, pull requests and Discussions from one sequence, and
    ``kinds`` records no Discussion, so a number up to that highest it lacks is
    taken as a Discussion's: an ``:issue:`` or ``:pr:`` role is flagged there and
    where ``kinds`` records the other kind, and a ``:discussion:`` role wherever
    ``kinds`` records its number. A number above that highest is newer than
    ``kinds`` and is skipped.

    """
    newest = max(kinds)
    return ['{}:{}: :{}:`{}` {}'.format(path, line, role, number,
                                        'names {}'.format(KIND_NAMES[kinds[number]]) if number in kinds
                                        else 'is neither an issue nor a pull request')
            for path, line, role, number in roles
            if number <= newest and (number in kinds if role == 'discussion' else kinds.get(number) != role)]


class ScannerTests(unittest.TestCase):
    """The scanners flag rendered text only."""

    def matches(self, text):
        return [match for _, match in scan_text(text)]

    def test_flags_a_hand_written_link(self):
        """An inline link is flagged at its URL, on the line its URL is on."""
        text = 'See `#12\n<https://github.com/JarryShaw/lorem/issues/12>`__,\n' \
               '`the fix <https://github.com/JarryShaw/lorem/pull/34>`_ and\n' \
               '`the thread <https://github.com/JarryShaw/lorem/discussions/56>`__.\n'
        self.assertEqual(list(scan_text(text)), [(2, 'https://github.com/JarryShaw/lorem/issues/12'),
                                                 (3, 'https://github.com/JarryShaw/lorem/pull/34'),
                                                 (4, 'https://github.com/JarryShaw/lorem/discussions/56')])

    def test_flags_a_link_of_any_form_at_its_url(self):
        """A standalone URL, whether in parentheses, brackets or quotes or before closing punctuation, a named or
        an anonymous target, ``http``, a ``www.`` host, a scheme, a host, an owner or a repository in another case
        and a trailing ``/`` each render a link to the issue."""
        url = 'https://github.com/JarryShaw/lorem/issues/12'
        for text, flagged in (('See {}.\n'.format(url), [url]),
                              ('See the fix (see {}).\n'.format(url), [url]),
                              ('See the fix [{}].\n'.format(url), [url]),
                              ("See '{}'.\n".format(url), [url]),
                              ('See "{}".\n'.format(url), [url]),
                              ('See {}, then\n'.format(url), [url]),
                              ('See {}; then\n'.format(url), [url]),
                              ('See {}: then\n'.format(url), [url]),
                              ('See {}!\n'.format(url), [url]),
                              ('See <{0}>, or {0}?\n'.format(url), [url, url]),
                              ('See `the fix`_.\n\n.. _the fix: {}\n'.format(url), [url]),
                              ('See `#12`_.\n\n.. _#12:\n   {}\n'.format(url), [url]),
                              ('See `the fix`__.\n\n__ {}\n'.format(url), [url]),
                              ('See `the fix`__.\n\n.. __: {}\n'.format(url), [url]),
                              ('See `the fix <http://github.com/JarryShaw/lorem/pull/34>`_.\n',
                               ['http://github.com/JarryShaw/lorem/pull/34']),
                              ('See https://github.com/jarryshaw/LOREM/discussions/56 (or\n'
                               '`it <https://github.com/JARRYSHAW/lorem/issues/12>`__).\n',
                               ['https://github.com/jarryshaw/LOREM/discussions/56',
                                'https://github.com/JARRYSHAW/lorem/issues/12']),
                              ('See https://GitHub.com/JarryShaw/lorem/pull/34.\n',
                               ['https://GitHub.com/JarryShaw/lorem/pull/34']),
                              ('See https://www.github.com/JarryShaw/lorem/issues/12 and\n'
                               '`it <HTTP://WWW.GitHub.COM/JarryShaw/lorem/discussions/56>`__.\n',
                               ['https://www.github.com/JarryShaw/lorem/issues/12',
                                'HTTP://WWW.GitHub.COM/JarryShaw/lorem/discussions/56']),
                              ('See {0}/ and `the fix <{0}/>`__.\n'.format(url), [url + '/', url + '/'])):
            with self.subTest(text=text):
                self.assertEqual(self.matches(text), flagged)

    def test_keeps_a_url_past_the_number_and_a_literal_one(self):
        """A fragment, a further path or a suffix, such as a comment, a pull request's files or its ``.diff``,
        is no role's target, and an inline literal renders no link."""
        url = 'https://github.com/JarryShaw/lorem/pull/34'
        text = ('See {0}#issuecomment-9, {0}/#discussion_r9, {0}/files,\n'
                '{0}.diff, {0}?w=1, `the files <{0}/files>`__ and ``{0}``.\n').format(url)
        self.assertEqual(self.matches(text), [])

    def test_flags_a_bare_number(self):
        self.assertEqual(self.matches('Fixed in #12 (#34).\n'), ['#12', '#34'])

    def test_keeps_roles_and_other_links(self):
        text = (':issue:`12`, :pr:`34`, :discussion:`78`, GH-56,\n'
                '`a comment <https://github.com/JarryShaw/lorem/issues/12#issuecomment-9>`__,\n'
                '`a reply <https://github.com/JarryShaw/lorem/discussions/78#discussioncomment-9>`__,\n'
                '`upstream #90 <https://github.com/pallets/werkzeug/issues/90>`__ and &#91;,\n'
                'see `Workflow Scripts (#92)`_.\n')
        self.assertEqual(self.matches(text), [])

    def test_keeps_unicode_reports(self):
        """A report's number may follow its name on the next line, as a reflow leaves it."""
        self.assertEqual(self.matches('Not UAX #29, UTS\n   #46 or UTR #36, but #12.\n'), ['#12'])
        self.assertEqual(self.matches('A QUAX #29.\n'), ['#29'])

    def test_skips_literals_and_code(self):
        text = ('A ``#12`` literal::\n\n    # see #34\n\nback.\n\n'
                '.. code-block:: yaml\n\n   # #56\n\n.. a comment on #78\n   still #90\n\nEnd.\n')
        self.assertEqual(self.matches(text), [])

    def test_skips_code_named_in_any_case(self):
        """docutils matches a directive's name in any case, so a ``Code-Block``'s body is skipped."""
        self.assertEqual(self.matches('.. Code-Block:: yaml\n\n   # #56\n\nEnd #12.\n'), ['#12'])

    def test_reads_list_items_and_fields_as_docutils_indents_them(self):
        """Markup is read past a bullet, an enumerator or a field marker, and a block it opens holds the
        lines past the item's text, or past the least indent of the field's lines after its marker."""
        text = ('* Example::\n\n     # #1\n\n  Fixed in #2.\n\n'
                ':Example: Text::\n\n               # #3\n\n           Fixed in #4.\n\n'
                '* .. code-block:: yaml\n\n     # #5\n\n  Fixed in #6.\n\n'
                '#. .. a comment on #7\n\n      still #8\n\n   Fixed in #9.\n\n'
                '* .. note::\n\n     Fixed in #10.\n')
        self.assertEqual(self.matches(text), ['#2', '#4', '#6', '#9', '#10'])

    def test_skips_quoted_literal_blocks(self):
        """docutils takes the next line after a paragraph ending ``::``, at the paragraph's
        block indent and opening with punctuation, as a quoted literal block holding each
        line after it opening there with the same character, which ends before another."""
        for text in ('Top::\n\n> #1\n> #2\n', '* Item::\n\n  > #1\n', '#. Enum::\n\n   > #1\n',
                     ':Field: Text::\n\n    > #1\n'):
            with self.subTest(text=text):
                self.assertEqual(self.matches(text + '\nFixed in #9.\n'), ['#9'])
        self.assertEqual(self.matches('Mixed::\n\n> #1\n#2 again.\n'), ['#2'])

    def test_reads_past_a_field_without_a_body(self):
        """docutils ends a field before a line no further indented than its marker, so
        that line is read, in the page's docinfo and in a field list after a paragraph."""
        for text in (':Field: Text::\n\n#99 here.\n', 'Para.\n\n:Field: Text::\n\n#99 here.\n'):
            with self.subTest(text=text):
                self.assertEqual(self.matches(text), ['#99'])

    def test_reads_under_a_field_marker_ending_in_its_delimiter(self):
        """A field name may end in ``:``, as in ``:Field::``, whose ``::`` is its
        marker's, not its body's, so its body is read, in the page's docinfo and in a
        field list after a paragraph."""
        for text in (':Field::\n\n   #99 here.\n', 'Para.\n\n:Field::\n\n   #99 here.\n'):
            with self.subTest(text=text):
                self.assertEqual(self.matches(text), ['#99'])

    def test_reads_an_alphanumeric_line_after_a_literal_marker(self):
        """A line opening with a letter or a digit opens no quoted literal block, so a
        number or a role on it is read."""
        self.assertEqual(self.matches('Ex::\n\nFixed in #3.\n'), ['#3'])
        self.assertEqual(list(scan_roles('Ex::\n\nSee :issue:`12`.\n')), [(3, 'issue', 12)])

    def test_reads_explicit_markup_after_spaces_or_tabs_only(self):
        """docutils takes only spaces after ``..``, once a page's or a docstring's tabs
        are expanded, so a tab there opens a code block and a non-breaking space makes
        a paragraph."""
        self.assertEqual(self.matches('..\tcode-block:: yaml\n\n   # #56\n'), [])
        self.assertEqual(self.matches('..\u00a0code-block:: yaml\n\n   # #56\n'), ['#56'])

    def test_skips_doctest_blocks_only(self):
        text = 'Example:\n\n>>> f()  # #12\n#34\n\nFixed in #56.\n'
        self.assertEqual(self.matches(text), ['#56'])

    def test_keeps_admonition_bodies(self):
        self.assertEqual(self.matches('.. note::\n\n   Fixed in #12.\n'), ['#12'])

    def test_reads_docstrings_and_doc_comments(self):
        source = ('"""Module, #1."""\n#: Doc-comment,\n#: #2.\nX = 1\n"""Attribute, #3."""\n'
                  'def f():\n    """Function, #4."""\n    # plain #5\n    return "#6"\n')
        self.assertEqual([match for _, match in scan_python(source)], ['#1', '#3', '#4', '#2'])

    def test_reads_no_other_string(self):
        """A string after a statement other than an assignment, or a bytes literal, is no docstring."""
        source = ('def f():\n    """Function, #2."""\n    g()\n    """Not one, #3."""\n'
                  'class C:\n    b"#4"\n')
        self.assertEqual([match for _, match in scan_python(source)], ['#2'])

    def test_numbers_a_doc_comment_run_from_its_own_first_line(self):
        self.assertEqual(list(scan_python('#: First.\nX = 1\n#: Second, #7.\nY = 2\n')), [(3, '#7')])

    def test_skips_an_empty_comments_indented_block(self):
        self.assertEqual(self.matches('..\n   a comment on #78\n\nEnd #12.\n'), ['#12'])

    def test_reads_roles_outside_literals(self):
        text = (':issue:`12`, :pr:`34`, :issue:`a caption <56>`, :discussion:`78`,\n'
                '``:issue:`90``` and::\n\n    :pr:`91`\n\nend :pr:`92`.\n')
        self.assertEqual(list(scan_roles(text)),
                         [(1, 'issue', 12), (1, 'pr', 34), (1, 'issue', 56), (1, 'discussion', 78), (6, 'pr', 92)])


class KindTests(unittest.TestCase):
    """A role is checked against the kind its number is recorded as."""

    def test_flags_the_other_kind_and_a_gap_and_skips_a_newer_number(self):
        roles = [('a.rst', 1, 'issue', 2), ('a.rst', 2, 'pr', 3), ('a.rst', 3, 'issue', 4),
                 ('a.rst', 4, 'pr', 5), ('a.rst', 5, 'issue', 7), ('a.rst', 6, 'pr', 8)]
        self.assertEqual(wrong_kinds(roles, {2: 'pr', 3: 'issue', 4: 'issue', 6: 'pr'}),
                         ['a.rst:1: :issue:`2` names a pull request',
                          'a.rst:2: :pr:`3` names an issue',
                          'a.rst:4: :pr:`5` is neither an issue nor a pull request'])

    def test_flags_a_discussion_role_on_an_issue_or_a_pull_request(self):
        """130 is an issue and 66 a pull request, and a newer number is skipped; a number below the highest that
        neither kind records, as a Discussion's is, is not flagged."""
        self.assertEqual((KINDS.get(130), KINDS.get(66)), ('issue', 'pr'))
        roles = [('a.rst', 1, 'discussion', 130), ('a.rst', 2, 'discussion', 66),
                 ('a.rst', 3, 'discussion', NEWEST + 1)]
        self.assertEqual(wrong_kinds(roles, KINDS),
                         ['a.rst:1: :discussion:`130` names an issue',
                          'a.rst:2: :discussion:`66` names a pull request'])
        self.assertEqual(wrong_kinds([('a.rst', 1, 'discussion', 5)], {4: 'issue', 6: 'pr'}), [])

    def test_kinds_file_records_each_number_once(self):
        data = json.loads(KINDS_FILE.read_text('utf-8'))
        self.assertEqual(sorted(data), sorted(KIND_NAMES))
        for kind, numbers in data.items():
            with self.subTest(kind=kind):
                self.assertEqual(numbers, sorted(set(numbers)))
        self.assertEqual(set(data['issue']) & set(data['pr']), set())


#: What ``gh api`` writes for a page holding issue 2 and pull request 3.
PAGE = '2\tissue\n3\tpr\n'


class RefreshScriptTests(unittest.TestCase):
    """:file:`util/issue_pr_kinds.py` writes :data:`KINDS_FILE` from the tracker."""

    def setUp(self):
        self.script = kinds_script()

    def test_render_writes_the_committed_form(self):
        self.assertEqual(self.script.render(KINDS), KINDS_FILE.read_text('utf-8'))
        self.assertEqual(self.script.OUTPUT, KINDS_FILE)

    def test_render_sorts_each_roles_numbers(self):
        self.assertEqual(self.script.render({5: 'pr', 3: 'issue', 2: 'pr', 1: 'issue'}),
                         '{\n  "issue": [\n    1, 3\n  ],\n  "pr": [\n    2, 5\n  ]\n}\n')
        self.assertEqual(self.script.render({}), '{\n  "issue": [],\n  "pr": []\n}\n')

    @unittest.skipIf(shutil.which('jq') is None, 'needs jq')
    def test_the_filter_reads_each_items_role(self):
        """:data:`~util.issue_pr_kinds.JQ`, run with ``jq -r`` as gh runs a ``--jq``, over a page of the tracker.

        The API lists a pull request among the issues, carrying a ``pull_request`` object an issue lacks.
        """
        page = [{'number': 2, 'title': 'An issue', 'state': 'open', 'labels': []},
                {'number': 3, 'title': 'A pull request', 'state': 'closed',
                 'pull_request': {'url': 'https://api.github.com/repos/o/r/pulls/3', 'merged_at': None}}]
        jq = [str(shutil.which('jq')), '-r', self.script.JQ]
        done = subprocess.run(jq, input=json.dumps(page), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, check=True, timeout=30)
        self.assertEqual(done.stdout, PAGE)

    def test_fetch_reads_every_page(self):
        done = subprocess.CompletedProcess([], 0, stdout=PAGE, stderr='')
        with mock.patch.object(self.script.subprocess, 'run', return_value=done) as run:
            self.assertEqual(self.script.fetch('o/r'), {2: 'issue', 3: 'pr'})
        command = run.call_args[0][0]
        self.assertEqual(command, ['gh', 'api', '--paginate', 'repos/o/r/issues?state=all&per_page=100', '--jq',
                                   self.script.JQ])

    def test_fetch_fails_on_an_error_or_an_empty_tracker(self):
        for done, reason in ((subprocess.CompletedProcess([], 1, stdout='', stderr='HTTP 401'), 'failed (1): HTTP 401'),
                             (subprocess.CompletedProcess([], 0, stdout='', stderr=''),
                              'returned no issue or pull request of o/r')):
            with self.subTest(returncode=done.returncode), \
                    mock.patch.object(self.script.subprocess, 'run', return_value=done), \
                    self.assertRaisesRegex(RuntimeError, re.escape(reason)):
                self.script.fetch('o/r')

    def test_main_writes_the_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = pathlib.Path(tmp, 'kinds.json')
            with mock.patch.object(self.script, 'fetch', return_value={3: 'pr', 2: 'issue'}), \
                    mock.patch('sys.stdout', new_callable=io.StringIO) as out:
                self.assertEqual(self.script.main(['--output', str(output)]), 0)
            self.assertEqual(json.loads(output.read_text('utf-8')), {'issue': [2], 'pr': [3]})
            self.assertEqual(out.getvalue(), '{}: 2 numbers, up to #3\n'.format(output))


class RenderedTextTests(unittest.TestCase):
    """No rendered text cites an issue, a pull request or a Discussion without a role of its kind."""

    def setUp(self):
        docs()

    def test_rendered_text_uses_roles(self):
        offending = ['{}:{}: {}'.format(path, line, text) for path, line, text in repository_matches()]
        self.assertEqual(offending, [], 'cite issues as :issue:`NNN`, pull requests as :pr:`NNN` and '
                                        'Discussions as :discussion:`NNN` in .rst pages, docstrings and '
                                        '#: doc-comments')

    def test_roles_name_what_the_number_is(self):
        self.assertEqual(wrong_kinds(repository_roles(), KINDS), [],
                         'use the role of what the number is, recording an unlisted one in '
                         '{}'.format(KINDS_FILE.relative_to(ROOT).as_posix()))

    def test_the_scan_reads_the_pages_and_the_package(self):
        """A positive control: the scans read the changelog's roles and :mod:`lorem`'s docstrings."""
        names = {name for name, _, _ in rendered_texts()}
        self.assertIn('docs/source/changelog/1.2.0.rst', names)
        self.assertIn('lorem/__init__.py', names)
        self.assertIn(('docs/source/changelog/1.2.0.rst', 'issue', 53),
                      {(name, role, number) for name, _, role, number in repository_roles()})


if __name__ == '__main__':
    unittest.main()
