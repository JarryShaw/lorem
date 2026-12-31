# -*- coding: utf-8 -*-
"""#172: no Mermaid flowchart under :file:`docs/source/` escapes an underscore.

From Mermaid 11.13, and so under the release :file:`docs/source/conf.py` pins, a
flowchart label is plain text: an underscore is written as it is, and a ``\\_`` renders
with its backslash. A state diagram's label is Markdown, where an underscore that opens
or closes a name stays ``\\_``, or the name renders as emphasis.

* :class:`EscapeTests` -- no line of a ``flowchart`` or ``graph`` diagram holds
  ``\\_``, and a state diagram may.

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

#: The diagram types whose labels are plain text, so ``\_`` renders as written.
FLOWCHARTS = ('flowchart', 'graph')
#: A directive option, which comes before a diagram's text.
OPTION = re.compile(r'^:[\w-]+:')


def blocks(page: pathlib.Path) -> list[tuple[str, list[tuple[int, str]]]]:
    """The type of each ``mermaid`` directive on ``page``, and its lines by line number."""
    lines = page.read_text(encoding='utf-8').splitlines()
    found: list[tuple[str, list[tuple[int, str]]]] = []
    for index, line in enumerate(lines):
        match = MERMAID.match(line)
        if match is None:
            continue
        body = list(enumerate(_body(lines, index, len(match['indent'])), index + 2))
        content = [text.strip() for _, text in body if text.strip()]
        while content and OPTION.match(content[0]):
            content.pop(0)
        if content[:1] == ['---']:  # front matter
            content = content[content.index('---', 1) + 1:]
        kind = next((text.split()[0] for text in content if not text.startswith('%%')), '')
        found.append((kind, body))
    return found


def escapes(page: pathlib.Path, root: pathlib.Path) -> list[str]:
    """The ``<path>:<line>`` of each line of a flowchart on ``page`` that holds ``\\_``."""
    path = page.relative_to(root).as_posix()
    return [f'{path}:{number}' for kind, body in blocks(page) if kind in FLOWCHARTS
            for number, text in body if '\\_' in text]


class EscapeTests(unittest.TestCase):
    """A flowchart label writes ``_`` as it is."""

    def setUp(self) -> None:
        docs()
        self.pages = sorted(SOURCE_DIR.rglob('*.rst'))

    def test_the_tree_has_a_flowchart(self) -> None:
        """A pattern that missed every flowchart would leave the check below passing vacuously."""
        self.assertTrue([kind for page in self.pages for kind, _ in blocks(page) if kind in FLOWCHARTS],
                        'no Mermaid flowchart under docs/source')

    def test_no_flowchart_label_escapes_an_underscore(self) -> None:
        """A ``\\_`` in a flowchart renders with its backslash."""
        self.assertEqual([found for page in self.pages for found in escapes(page, SOURCE_DIR)], [],
                         'a flowchart label is plain text: write _ as it is')

    def test_the_check_reads_each_diagram_type(self) -> None:
        """A flowchart, or a graph past front matter, is flagged; a state diagram and plain text are not."""
        with tempfile.TemporaryDirectory() as scratch:
            root = pathlib.Path(scratch)
            (root / 'page.rst').write_text('Text names lorem.\\_\\_version\\_\\_.\n'       # 1
                                           '\n'
                                           '.. mermaid::\n'                                 # 3
                                           '\n'
                                           '   flowchart TD\n'
                                           '       A["a\\_b"] --> B["c_d"]\n'             # 6
                                           '\n'
                                           '.. mermaid::\n'                                 # 8
                                           '\n'
                                           '   ---\n'
                                           '   config:\n'
                                           '     flowchart:\n'
                                           '       curve: basis\n'
                                           '   ---\n'
                                           '   graph TD\n'
                                           '       C["e\\_f"]\n'                           # 16
                                           '\n'
                                           '.. mermaid::\n'
                                           '\n'
                                           '   %% a comment\n'
                                           '   stateDiagram-v2\n'
                                           '       state "g\\_h\\_" as G\n'
                                           '\n'
                                           'More text, i\\_j.\n', encoding='utf-8')
            self.assertEqual(escapes(root / 'page.rst', root), ['page.rst:6', 'page.rst:16'])


if __name__ == '__main__':
    unittest.main()
