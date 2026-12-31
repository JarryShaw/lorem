# -*- coding: utf-8 -*-
"""Generate the root ``CHANGELOG.md`` from the newest per-version changelog entry.

``docs/source/changelog/<version>.rst`` is the single source of every entry, and
Sphinx renders them as the project's history. ``CHANGELOG.md`` is generated from
exactly one of them, the newest, for the readers of Markdown rather than
reStructuredText, such as a GitHub release body. Nothing edits it by hand, so the
two cannot drift.

Which entry is newest
---------------------

**The first entry of the toctree in** ``docs/source/changelog.rst``, not a sort of
the version strings: ``1.10.0`` sorts below ``1.9.0`` lexically, and
reimplementing :pep:`440` here would be a second source of truth for an order the
toctree, newest first for Sphinx, already records.

The conversion
--------------

The entries are written in a small reStructuredText subset, so the conversion is
these mechanical rules rather than a document converter:

1. a setext heading that starts a block becomes an ATX heading, one level per
   underline character: ``=`` (the version heading) is ``##``, ``-`` (a section)
   is ``###`` and ``~`` (a subsection) is ``####``;
2. every role in :data:`EXTLINKS` (``:issue:``, ``:pr:`` ...) becomes a link to
   that role's URL, and the Python-domain roles in :data:`PY_ROLES` (``:class:``,
   ``:func:`` ...) code spans of the name Sphinx displays;
3. ``double backtick`` literals become single-backtick code spans;
4. ``*`` bullets become ``-`` bullets, where docutils opens one: at a block's first
   line, under a bullet's or a footnote's line at no deeper indent, or under any
   line at a shallower indent than its block's first; a ``*`` or ``-`` line under a
   paragraph's line at its indent, or deeper under a bullet's or a footnote's,
   continues it;
5. ``[n]_`` / ``.. [n]`` footnotes become GitHub's ``[^n]`` / ``[^n]:``;
6. each paragraph and each bullet is unwrapped onto one line, because a release
   body renders a single newline as a hard line break, a nested bullet or a
   bullet's later paragraph keeps its indent to its bullet's text, so Markdown nests
   it, and a footnote's later paragraph is indented four columns, where GitHub
   continues a footnote;
7. a ``#``, ``>`` or ``<`` opening a paragraph or a bullet, which docutils reads
   as prose and Markdown as a heading, a block quote or HTML, is escaped with a
   backslash, but for a ``<`` opening an autolink, ``<scheme:...>``, which both
   read as a link and GitHub breaks once escaped.

Everything else (``**strong**``, ``*emphasis*``) is already Markdown and is
copied verbatim.

A construct no rule covers would be copied through as literal text, so
:func:`residual` re-reads the converted entry and :func:`render` refuses to emit
while any of these is left: a ``double backtick`` literal, an interpreted-text
role, a directive or comment (which also catches the ``.. _name: url`` target a
bare ``name_`` reference needs), a ``*`` bullet, a ``[n]_`` footnote reference, a
hyperlink reference ```text <url>`_``, a substitution reference, a field list, a
line block, a grid or simple table, a block quote or a definition list (a line
indented, but not to a bullet's text or a footnote's), and a setext underline left
on its own line or joined into the prose above it.

It does **not** catch a bare ``name_`` reference, since a pattern loose enough to
spot one fires on ordinary identifiers, nor an enumerated list, a ``+`` bullet, a
doctest block or an option list, since the patterns that would spot them fire on
prose docutils reads as a paragraph (``Mix. It works.``), nor a construct rule 6
joins into the middle of a line, where the line-anchored patterns have nothing to
anchor to.

A complaint cites a line of the **entry file**, the frame a reader can act on.
Rule 6 makes the converted body far shorter than the file, so
:func:`convert_traced` returns a source map beside the Markdown and
:func:`residual` resolves every hit through it.

Usage
-----

.. code-block:: shell

   python util/changelog_md.py            # regenerate CHANGELOG.md
   python util/changelog_md.py --check    # exit non-zero, with a diff, if it has drifted

``tests/project/test_changelog_md.py`` fails where the committed file has drifted.

The script is standard library only, and runs on every Python lorem supports.

"""

import argparse
import ast
import difflib
import pathlib
import re
import sys

__all__ = ['ResidualMarkupError', 'read_toctree', 'newest', 'read_extlinks', 'extlink',
           'py_role', 'convert', 'convert_traced', 'unwrap', 'residual', 'render', 'main']

#: Repository root, from this file rather than the working directory.
ROOT = pathlib.Path(__file__).resolve().parent.parent

#: The page carrying the changelog's title, preamble and toctree.
INDEX = ROOT / 'docs' / 'source' / 'changelog.rst'

#: The generated file.
OUTPUT = ROOT / 'CHANGELOG.md'

#: The Sphinx configuration whose ``extlinks`` table :data:`EXTLINKS` mirrors.
CONF = ROOT / 'docs' / 'source' / 'conf.py'

#: The ``sphinx.ext.extlinks`` roles of ``docs/source/conf.py``: role name to
#: ``(URL template, caption template)``. A constant rather than a read of that file,
#: so the script works where ``conf.py`` is absent, as in a source distribution;
#: ``tests/project/test_changelog_md.py`` fails if the two drift apart.
EXTLINKS = {
    'issue': ('https://github.com/JarryShaw/lorem/issues/%s', '#%s'),
    'pr': ('https://github.com/JarryShaw/lorem/pull/%s', '#%s'),
    'discussion': ('https://github.com/JarryShaw/lorem/discussions/%s', '#%s'),
}

#: The ``extlinks = {...}`` assignment of ``conf.py``, from its opening line to the
#: ``}`` closing it at the start of a line, capturing the table.
_EXTLINKS_TABLE = re.compile(r'^extlinks[ \t]*=[ \t]*(\{.*?^\})', re.DOTALL | re.MULTILINE)

#: Every :data:`EXTLINKS` role with its content, longest name first so a role that
#: is a prefix of another cannot shadow it.
_EXTLINK_ROLE = re.compile(
    ':(' + '|'.join(map(re.escape, sorted(EXTLINKS, key=len, reverse=True))) + r'):`([^`\n]+)`')

#: Sphinx's split of role content into an explicit title and a target, verbatim
#: from ``sphinx.util.nodes.explicit_title_re``.
_EXPLICIT_TITLE = re.compile(r'^(.+?)\s*(?<!\x00)<([^<]*?)>$', re.DOTALL)

#: The Python-domain roles rule 2 renders, each mapped to whether Sphinx appends
#: ``()`` to its displayed name, as ``sphinx.domains.python`` does for ``:func:``
#: and ``:meth:``.
PY_ROLES = {
    'attr': False,
    'class': False,
    'data': False,
    'exc': False,
    'func': True,
    'meth': True,
    'mod': False,
}

#: Every :data:`PY_ROLES` role, bare or with its ``py:`` domain prefix.
_PY_ROLE = re.compile(
    r':(?:py:)?(' + '|'.join(sorted(PY_ROLES, key=len, reverse=True)) + r'):`([^`\n]+)`')

#: Where the full history lives: the changelog page of the GitHub Pages site, which
#: serves ``main``'s build. The generated file is read away from the repository, so
#: its trailer links the rendered page rather than a path.
DOCS_URL = 'https://jarryshaw.github.io/lorem/changelog.html'

#: Closing note on the generated file, pointing at the rest of the history.
TRAILER = (
    '---\n'
    '\n'
    'Full changelog: <' + DOCS_URL + '>\n'
)

#: A single-backtick code span, masked before :func:`residual` looks for leftover
#: markup, since an entry may discuss markup in one: ```:mod:``` is prose about a
#: role, not a role that escaped rule 2. Never spans a newline.
_CODE_SPAN = re.compile(r'`[^`\n]*`')

#: Stands in for each character of a masked code span. A marker rather than
#: nothing, because whether a code span follows ``:name:`` or encloses it is what
#: tells a leftover role from prose about one; one per character, so an offset in
#: the masked text is an offset in the Markdown.
_SPAN = '\x00'

#: A run of markers, quoted back as one code span in a complaint.
_SPAN_RUN = re.compile(_SPAN + '+')

#: A ``double backtick`` literal rule 3 did not reach: holding a backtick, empty,
#: or closed on another source line. Checked before masking, which would eat
#: ``````` as an empty code span.
_LITERAL = re.compile(r'``[^\n]*?``|``')

#: Markup that should be gone once conversion finishes, checked against the masked
#: text; each hit means a rule did not fire.
_RESIDUAL = (
    (re.compile(r':[a-zA-Z][a-zA-Z0-9_+:.-]*:' + _SPAN),
     'an unconverted interpreted-text role'),
    (re.compile(r'(?m)^[ \t]*\.\.[ \t]'), 'an unconverted directive or comment'),
    (re.compile(r'(?m)^[ \t]*\*[ \t]'), 'an unconverted bullet'),
    (re.compile(r'\[\d+\]_'), 'an unconverted footnote reference'),
    # A masked code span then an underscore: what ```text <url>`_`` and its
    # anonymous ``__`` form reduce to.
    (re.compile(_SPAN + '_'),
     'an unconverted hyperlink reference (the link target would be lost)'),
    (re.compile(r'\|\S[^|\n]*\|'), 'an unconverted substitution reference'),
    (re.compile(r'(?m)^[ \t]*:[^:\n]+:[ \t]'), 'an unconverted field list'),
    (re.compile(r'(?m)^[ \t]*\|[ \t]'), 'an unconverted line block'),
    (re.compile(r'(?m)^[ \t]*\+[-=]+\+'), 'an unconverted grid table'),
    (re.compile(r'(?m)^[ \t]*=+[ \t]+=+'), 'an unconverted simple table'),
    (re.compile(r'(?m)^=+$'), 'a leftover setext underline'),
    (re.compile(r'(?m)^~+$'), 'a leftover setext underline'),
    # Rule 6 joins an unconverted underline onto its heading text. The leading
    # ``\S[ \t]+`` keeps this off a ``---`` alone on its line, the trailer's. ``=``,
    # ``-`` and ``~`` belong here too: rule 1 needs an exact-length underline, and
    # reStructuredText accepts a longer one.
    (re.compile(r'(?m)\S[ \t]+(?:={3,}|-{3,}|~{3,}|\^{3,}|"{3,})(?:[ \t]|$)'),
     'a setext underline joined into the prose above it'),
)

#: What rule 7 escapes at a block's start, after a bullet's ``- ``: a ``#``, ``>`` or
#: ``<``, but not a ``<`` opening a CommonMark autolink, which docutils reads as a link
#: too and GitHub renders ``\<https://example.com>`` as a link to
#: ``https://example.com%3E``.
_LEAD = re.compile(r'^((?:- )?)(#|>|<(?![A-Za-z][A-Za-z0-9+.-]{1,31}:[^\s<>]*>))')


class ResidualMarkupError(RuntimeError):
    """Conversion finished with reStructuredText still in the output.

    Fatal, since the markup would otherwise reach the generated file as literal
    text. The message names each construct and the line of the entry file it was
    written on.

    """


def read_toctree(index: 'pathlib.Path') -> 'list[str]':
    """Return the document names in ``index``'s first ``toctree``, in order.

    A ``Title <docname>`` entry is reduced to its document name.

    Raises:
        ValueError: If ``index`` carries no ``toctree``, or it lists no entries.

    """
    lines = index.read_text(encoding='utf-8').split('\n')

    for start, line in enumerate(lines):
        if line.strip() == '.. toctree::':
            indent = len(line) - len(line.lstrip())
            break
    else:
        raise ValueError('no toctree directive in {}'.format(index))

    entries = []  # type: list[str]
    for line in lines[start + 1:]:
        if not line.strip():
            continue  # blank lines are allowed inside a directive body
        if len(line) - len(line.lstrip()) <= indent:
            break  # a dedent ends the directive
        body = line.strip()
        if body.startswith(':'):
            continue  # a directive option, such as :maxdepth:
        explicit = re.search(r'<([^<>]+)>\Z', body)
        entries.append(explicit.group(1) if explicit else body)

    if not entries:
        raise ValueError('the toctree in {} lists no entries'.format(index))
    return entries


def newest(index: 'pathlib.Path' = INDEX) -> 'tuple[str, pathlib.Path]':
    """The newest entry's version string and file, from ``index``'s toctree.

    Raises:
        FileNotFoundError: If the toctree's first entry names a missing document,
            which is what half of a release addition looks like.

    """
    first = read_toctree(index)[0]
    # Not ``with_suffix``: a version ends in what looks like an extension, so
    # ``changelog/1.5.0`` would become ``changelog/1.5.rst``.
    entry = index.parent / (first + '.rst')
    if not entry.is_file():
        raise FileNotFoundError(
            '{} lists {!r} as the newest entry, but {} does not exist'.format(index, first, entry))
    return entry.name[:-len('.rst')], entry


def read_extlinks(conf: 'pathlib.Path' = CONF) -> 'dict[str, tuple[str, str | None]]':
    """Read the ``extlinks`` table of the Sphinx configuration, for the drift check.

    The assignment alone is evaluated, with :func:`ast.literal_eval`: importing
    ``conf.py`` would import :mod:`lorem`, and parsing it whole fails on a Python
    older than its syntax. Reads the one form ``conf.py`` uses, ``extlinks = {``
    with the table's ``}`` opening a line of its own; returns an empty dict where
    there is none, so the drift check fails on any other form.

    """
    match = _EXTLINKS_TABLE.search(conf.read_text(encoding='utf-8'))
    if match is None:
        return {}
    return dict(ast.literal_eval(match.group(1)))


def extlink(name: str, text: str, table: 'dict[str, tuple[str, str | None]] | None' = None) -> str:
    """Render one ``extlinks`` role as a Markdown link, as ``sphinx.ext.extlinks`` does.

    An explicit ``title <target>`` supplies both; otherwise the whole content is the
    target, titled by the caption template, or by the URL if there is none.
    ``table`` defaults to :data:`EXTLINKS`.

    """
    base_url, caption = (EXTLINKS if table is None else table)[name]
    match = _EXPLICIT_TITLE.match(text)
    title, part = match.groups() if match else (text, text)
    url = base_url % part
    if not match:
        title = url if caption is None else caption % part
    # Markdown's own metacharacters: a bracket ends the text early, a space or a
    # parenthesis the destination.
    title = title.replace('[', '\\[').replace(']', '\\]')
    url = url.replace(' ', '%20').replace('(', '%28').replace(')', '%29')
    return '[{}]({})'.format(title, url)


def py_role(name: str, text: str) -> str:
    """Render one Python-domain role as a code span of the name Sphinx displays.

    A code span rather than a link, since which page documents an object is known
    only to a documentation build. As Sphinx's ``PyXRefRole``: an explicit
    ``title <target>`` displays the title; a leading ``!`` displays the rest as
    written; otherwise a leading ``.`` is dropped and a leading ``~`` keeps the last
    dotted component; ``:func:`` and ``:meth:`` gain ``()`` unless already there.

    """
    match = _EXPLICIT_TITLE.match(text)
    if match:
        title = match.group(1)
    else:
        title = text[1:] if text.startswith('!') else text
        if PY_ROLES[name] and not title.endswith('()'):
            title += '()'
        if not text.startswith('!'):
            title = title.lstrip('.')
            if title.startswith('~'):
                title = title[1:].rpartition('.')[2]
    return '`{}`'.format(title)


def convert(rst: str) -> str:
    """Apply the conversion rules to one entry; the Markdown ends in one newline."""
    return convert_traced(rst)[0]


def convert_traced(rst: str) -> 'tuple[str, list[tuple[int, int]]]':
    """Apply the conversion rules, recording where each piece of output came from.

    Returns:
        The Markdown, as :func:`convert` returns it, and its source map:
        ``(offset, line)`` pairs in ascending offset order, each saying the Markdown
        from ``offset`` on was written on 1-based ``line`` of ``rst``.

    """
    lines = rst.rstrip('\n').split('\n')
    out = []  # type: list[str]
    origin = []  # type: list[int]
    headings = set()  # type: set[int]
    # Whether a line opens a block, whether the open block is a paragraph, as rule 6 splits
    # them, and the indent of its first line.
    lead, prose, margin = True, False, 0

    index = 0
    while index < len(lines):
        line = lines[index]

        # 1. setext heading -> ATX, on an underline exactly as long as a title that
        #    starts a block, as docutils reads one; a longer underline, or a title
        #    under prose, is joined by rule 6 and caught by the residual guard.
        if (index + 1 < len(lines) and line and len(lines[index + 1]) == len(line)
                and (index == 0 or not lines[index - 1].strip())):
            underline = lines[index + 1]
            level = {'=': '##', '-': '###', '~': '####'}.get(underline[0] if underline else '')
            if level and set(underline) == {underline[0]}:
                # A title's Python role renders as it does in prose.
                title = _PY_ROLE.sub(lambda match: py_role(match.group(1), match.group(2)), line)
                headings.add(len(out))
                out.append('{} {}'.format(level, title))
                origin.append(index + 1)
                index += 2
                lead = True
                continue

        # 2. roles.
        line = _EXTLINK_ROLE.sub(lambda match: extlink(match.group(1), match.group(2)), line)
        line = _PY_ROLE.sub(lambda match: py_role(match.group(1), match.group(2)), line)
        # 3. literals.
        line = re.sub(r'``([^`]+)``', r'`\1`', line)
        # 4. bullets, at any indent, but not under a paragraph's line, nor deeper under a
        #    bullet's or a footnote's, which docutils joins one to. One shallower than its
        #    block's first line ends that block, as docutils ends a list item at an unindent.
        depth = len(line) - len(line.lstrip())
        bullet = re.match(r'^\s*[*-] ', line) is not None and (
            lead or depth < margin or not prose and depth <= margin)
        if bullet:
            line = re.sub(r'^(\s*)\* ', r'\1- ', line)
        # 5. footnotes.
        footnote = re.match(r'^\.\. \[\d+\] ', line) is not None
        if lead or bullet or footnote:
            prose, margin = not (bullet or footnote), depth
        line = re.sub(r'^\.\. \[(\d+)\] ', r'[^\1]: ', line)
        line = re.sub(r'\[(\d+)\]_', r'[^\1]', line)

        out.append(line)
        origin.append(index + 1)
        index += 1
        lead = not line.strip()

    markdown, sources = unwrap(out, origin, headings=headings)
    return markdown.rstrip('\n') + '\n', sources


def unwrap(lines: 'list[str]', origin: 'list[int]', *,
           headings: 'set[int]') -> 'tuple[str, list[tuple[int, int]]]':
    """Rules 6 and 7: join each paragraph and each bullet onto one line, then escape its lead.

    A block ends at a blank line, a bullet, a footnote definition, or a line
    indented under a paragraph's line, and before and after a heading rule 1 wrote.
    A block keeps its first line's indent, so Markdown nests one at a bullet's text
    and :func:`residual` reports any other, a block quote or a definition list no
    rule converts; in a footnote, the column of its first indented line in the entry
    moves to four, where GitHub continues a footnote, and a later block shallower
    than that column keeps an indent :func:`residual` reports. The subset is
    indentation-sensitive only at a block's first line, so joining its lines with
    one space is lossless.

    Args:
        lines: The entry's lines, rules 1 to 5 applied.
        origin: The 1-based source line of each of ``lines``.
        headings: The indices in ``lines`` of the headings rule 1 wrote. No other
            line is a heading, since docutils reads a ``#`` line as prose.

    Returns:
        The joined text and its source map, as :func:`convert_traced` describes.

    """
    rows = []  # type: list[list[tuple[str, int]]]
    current = []  # type: list[tuple[str, int]]
    titles = set()  # type: set[int]
    # The indent each row keeps, by index; whether a footnote is open; and the column its
    # body sits at in the entry, zero until a line shows it.
    pads = {}  # type: dict[int, int]
    note, body = False, 0

    def flush() -> None:
        if current:
            rows.append(list(current))
            del current[:]

    def indent(text: str) -> int:
        return len(text) - len(text.lstrip())

    for position, (line, source) in enumerate(zip(lines, origin)):
        if not line.strip():
            flush()
            # One blank row per run of blank lines, and none before the first block.
            if rows and rows[-1]:
                rows.append([])
            continue
        # A heading is a block of its own, as docutils reads a title the next line follows.
        heading = position in headings
        paragraph = bool(current) and re.match(r'\s*- |\[\^\d+\]: ', current[0][0]) is None
        # A bullet rule 4 opened: one under a paragraph's line, or deeper under a bullet's
        # or a footnote's, continues it, and one shallower than the open block's first line
        # opens a bullet, as docutils ends a list item there.
        bullet = re.match(r'^\s*- ', line) is not None and (
            not current or indent(line) < indent(current[0][0])
            or not paragraph and indent(line) <= indent(current[0][0]))
        # A line indented under a paragraph's line is a definition list, which no rule
        # converts: its row keeps the indent, which the residual guard reports.
        nested = paragraph and indent(line) > indent(current[0][0])
        footnote = re.match(r'^\[\^\d+\]: ', line) is not None
        if heading or bullet or nested or footnote:
            flush()
        if not current:
            depth = indent(line)
            if not depth:
                note, body = footnote, 0
            elif note:
                # GitHub continues a footnote only through lines indented four columns,
                # so its body moves there; a block shallower than the body keeps an indent,
                # which residual() reports.
                body = body or depth
                pads[len(rows)] = max(depth - body + 4, 1)
            else:
                pads[len(rows)] = depth
        current.append((line, source))
        if note and not body:
            body = indent(line)
        if heading:
            titles.add(len(rows))
            flush()
    flush()

    out = []  # type: list[str]
    sources = []  # type: list[tuple[int, int]]
    offset = 0

    for index, row in enumerate(rows):
        if index:
            out.append('\n')
            offset += 1
        for position, (line, source) in enumerate(row):
            text = line.strip()
            # 7. a block's first line only: a ``#``, ``>`` or ``<`` on a line joined onto
            #    another sits mid-line, where Markdown reads it as text.
            if not position and index not in titles:
                text = _LEAD.sub(r'\1\\\2', text)
            text = (' ' if position else ' ' * pads.get(index, 0)) + text
            sources.append((offset, source))
            out.append(text)
            offset += len(text)

    return ''.join(out), sources


def residual(markdown: str, sources: 'list[tuple[int, int]] | None' = None) -> 'list[str]':
    """Report reStructuredText left in ``markdown`` that no rule converted.

    Args:
        markdown: One converted entry, as :func:`convert` returns it.
        sources: Its source map from :func:`convert_traced`. With one, each
            complaint cites a line of the entry; without, a line of ``markdown``,
            and says so.

    Returns:
        One complaint per leftover construct, in source order; empty when clean.

    """
    offsets = [offset for offset, _ in sources] if sources is not None else []

    def locate(offset: int) -> int:
        """The 1-based line ``offset`` is reported against."""
        if sources is None:
            return markdown.count('\n', 0, offset) + 1
        line = 1
        for index, start in enumerate(offsets):
            if start > offset:
                break
            line = sources[index][1]
        return line

    frame = 'line' if sources is not None else 'converted line'
    problems = []  # type: list[tuple[int, str]]

    def report(offset: int, label: str, found: str) -> None:
        line = locate(offset)
        problems.append((line, '{} {}: {}: {!r}'.format(frame, line, label, found)))

    for match in _LITERAL.finditer(markdown):
        report(match.start(), 'an unconverted `` literal', match.group(0)[:70])

    masked = _CODE_SPAN.sub(lambda match: _SPAN * len(match.group(0)), markdown)
    for pattern, label in _RESIDUAL:
        for match in pattern.finditer(masked):
            report(match.start(), label, _SPAN_RUN.sub('`...`', match.group(0)))

    # Rule 6 indents a row only to the text of a bullet above it or to a footnote's four
    # columns, so any other indent is a block quote or a definition list, which no rule
    # converts.
    columns = []  # type: list[int]
    start = 0
    for line in masked.split('\n'):
        depth = len(line) - len(line.lstrip(' \t'))
        if line.strip():
            while columns and columns[-1] > depth:
                columns.pop()
            if depth and not (columns and columns[-1] == depth):
                report(start, "an unconverted block quote or definition list "
                       "(a line indented, but not to a bullet's text or a footnote's)",
                       _SPAN_RUN.sub('`...`', line[:depth + 1]))
            elif line.startswith('- ', depth):
                columns.append(depth + 2)
            elif not depth and re.match(r'\[\^\d+\]: ', line):
                columns.append(4)
        start += len(line) + 1

    # Stable, so hits on one line keep the order the patterns found them in.
    return [complaint for _, complaint in sorted(problems, key=lambda item: item[0])]


def render(index: 'pathlib.Path' = INDEX) -> str:
    """Render the complete ``CHANGELOG.md`` from the newest entry ``index`` lists.

    Raises:
        ResidualMarkupError: If the entry leaves the supported subset.

    """
    _, entry = newest(index)
    body, sources = convert_traced(entry.read_text(encoding='utf-8'))

    problems = residual(body, sources)
    if problems:
        raise ResidualMarkupError(
            '{} uses reStructuredText the conversion rules do not cover, '
            'so CHANGELOG.md would carry it through as literal text:\n  '.format(entry)
            + '\n  '.join(problems)
            + '\nEither rewrite the entry in the supported subset, or teach '
              'util/changelog_md.py the construct.'
        )

    return body + '\n' + TRAILER


def main(argv: 'list[str] | None' = None) -> int:
    """Write ``CHANGELOG.md``, or with ``--check`` compare it; ``1`` if it has drifted."""
    parser = argparse.ArgumentParser(
        prog='changelog_md.py',
        description='Generate CHANGELOG.md from the newest per-version changelog entry.',
    )
    parser.add_argument('--check', action='store_true',
                        help='write nothing; exit non-zero if the committed file has drifted')
    parser.add_argument('--index', type=pathlib.Path, default=INDEX,
                        help='page carrying the toctree that orders the entries (default: %(default)s)')
    parser.add_argument('--output', type=pathlib.Path, default=OUTPUT,
                        help='file to generate (default: %(default)s)')
    args = parser.parse_args(argv)

    version, entry = newest(args.index)
    want = render(args.index)

    if not args.check:
        args.output.write_text(want, encoding='utf-8')
        print('wrote {} from {} ({} lines)'.format(args.output, entry, len(want.splitlines())))
        return 0

    have = args.output.read_text(encoding='utf-8') if args.output.is_file() else ''
    if have == want:
        print('{} is in step with {}'.format(args.output, entry))
        return 0

    print('{} has drifted from {}'.format(args.output, entry), file=sys.stderr)
    sys.stderr.writelines(difflib.unified_diff(
        have.splitlines(True),
        want.splitlines(True),
        fromfile='{} (committed)'.format(args.output.name),
        tofile='{} (regenerated from {})'.format(args.output.name, version),
    ))
    return 1


if __name__ == '__main__':
    sys.exit(main())
