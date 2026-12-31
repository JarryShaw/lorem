# -*- coding: utf-8 -*-
"""#172: each Mermaid diagram under :file:`docs/source/` has a text alternative.

Mermaid writes a diagram's ``accTitle`` and ``accDescr`` into its SVG as the title and
description, while the pinned ``sphinxcontrib-mermaid`` drops a directive's ``:alt:``
from the ``raw`` HTML :file:`docs/source/conf.py` keeps.

* :class:`TextAlternativeTests` -- each diagram has an ``accTitle`` and an ``accDescr``
  with text, the ``accDescr`` on one line or as an ``accDescr { ... }`` block; Mermaid
  takes no block for a title.

The source distribution ships only the changelog pages of :file:`docs/`, so there
these skip, and a checkout without :file:`docs/source/conf.py` fails. Ported from
DictDumper's.

"""

from __future__ import annotations

#: Test tier (#172): reads the docs, a question about the tree.
__tier__ = 'LATEST'

import pathlib
import re
import tempfile
import unittest

from tests.project.test_docs_mermaid_links_unit import MERMAID, SOURCE_DIR, _body, docs

#: The statements a diagram's text alternative is written in.
NAMES = ('accTitle', 'accDescr')
#: A one-line ``accTitle`` or ``accDescr``, capturing its name and text.
LINE = re.compile(r'^(?P<name>accTitle|accDescr)\s*:(?P<text>.*)$')
#: An ``accDescr`` block, capturing the text on its opening line and the ``}`` closing it there.
BLOCK = re.compile(r'^accDescr\s*\{(?P<text>[^}]*)(?P<end>\})?$')


def diagrams(page: pathlib.Path) -> list[tuple[int, list[str]]]:
    """The line of each ``mermaid`` directive on ``page``, and its statements, stripped, blank lines dropped."""
    lines = page.read_text(encoding='utf-8').splitlines()
    return [(index + 1, [text.strip() for text in _body(lines, index, len(match['indent'])) if text.strip()])
            for index, line in enumerate(lines) if (match := MERMAID.match(line)) is not None]


def described(statements: list[str]) -> dict[str, str]:
    """The text of each ``accTitle`` and ``accDescr`` in a diagram's ``statements``, a block's lines joined."""
    found: dict[str, str] = {}
    lines = iter(statements)
    for statement in lines:
        line, block = LINE.match(statement), BLOCK.match(statement)
        if line is not None:
            name, text = line['name'], line['text']
        elif block is not None:
            name, text = 'accDescr', block['text']
            if block['end'] is None:  # a block left open on its line, to its "}"
                for rest in lines:
                    text += ' ' + rest.split('}', 1)[0]
                    if '}' in rest:
                        break
        else:
            continue
        found[name] = f'{found.get(name, "")} {text}'.strip()
    return found


def faults(page: pathlib.Path, root: pathlib.Path) -> list[str]:
    """Each diagram on ``page`` lacking an ``accTitle`` or ``accDescr`` with text, as ``<path>:<line>: no <name>``."""
    path = page.relative_to(root).as_posix()
    return [f'{path}:{number}: no {name}' for number, statements in diagrams(page)
            for texts in [described(statements)] for name in NAMES if not texts.get(name)]


class TextAlternativeTests(unittest.TestCase):
    """Each Mermaid diagram has an ``accTitle`` and an ``accDescr``."""

    def setUp(self) -> None:
        docs()
        self.pages = sorted(SOURCE_DIR.rglob('*.rst'))

    def test_the_tree_has_a_diagram(self) -> None:
        """A pattern that missed every diagram would leave the check below passing vacuously."""
        self.assertTrue([found for page in self.pages for found in diagrams(page)],
                        'no Mermaid diagram under docs/source')

    def test_every_diagram_has_a_text_alternative(self) -> None:
        """A diagram without both reaches a screen reader as an unnamed image."""
        self.assertEqual([found for page in self.pages for found in faults(page, SOURCE_DIR)], [],
                         'the raw HTML drops :alt:, so a diagram is described by its accTitle and accDescr')

    def test_the_check_names_a_missing_or_empty_one(self) -> None:
        """A one-line and a block ``accDescr`` both count, open on one line or several; a missing or an empty one, a
        title written as a block, which Mermaid cannot parse, and one in a ``%%`` comment are named."""
        with tempfile.TemporaryDirectory() as scratch:
            root = pathlib.Path(scratch)
            page = root / 'page.rst'
            page.write_text('\n'.join((
                '.. mermaid::', '', '   flowchart TD', '       accTitle: A', '       accDescr: Flowchart: A to B.',
                '', '       A --> B', '',                                                           # 1
                '.. mermaid::', '', '   flowchart TD', '       accTitle: B', '       accDescr {',
                '           Flowchart:', '           B to C.', '       }', '',                          # 9
                '.. mermaid::', '', '   flowchart TD', '       accDescr { Flowchart: C to D. }', '',     # 18
                '.. mermaid::', '', '   flowchart TD', '       accTitle: D', '       accDescr:', '',     # 23
                '.. mermaid::', '', '   flowchart TD', '       accTitle:', '       accDescr {', '       }', '',  # 29
                '.. mermaid::', '', '   flowchart TD', '       F --> G', '',                            # 36
                '.. mermaid::', '', '   flowchart TD', '       accTitle { G }', '       %% accDescr: G',
                '       G --> H', '',                                                               # 41
            )), encoding='utf-8')
            self.assertEqual(faults(page, root), [
                'page.rst:18: no accTitle', 'page.rst:23: no accDescr', 'page.rst:29: no accTitle',
                'page.rst:29: no accDescr', 'page.rst:36: no accTitle', 'page.rst:36: no accDescr',
                'page.rst:41: no accTitle', 'page.rst:41: no accDescr',
            ])
            self.assertEqual(described(diagrams(page)[1][1]), {'accTitle': 'B', 'accDescr': 'Flowchart: B to C.'})


if __name__ == '__main__':
    unittest.main()
