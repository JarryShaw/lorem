# -*- coding: utf-8 -*-
"""#172: every Mermaid flowchart and state diagram under :file:`docs/source/` runs top to bottom.

A horizontal diagram renders too small to read.

* :class:`FlowchartTests` -- a flowchart is ``TD`` or ``TB``. Each ``direction`` in one
  is ``TB``, and a subgraph no link crosses sets one, as Mermaid otherwise lays it out
  in the other direction.
* :class:`StateDiagramTests` -- a state diagram sets ``direction TB``, and nothing in
  it sets another.

The source distribution ships only the changelog pages of :file:`docs/`, so the checks
of the tree skip there, and fail a checkout without :file:`docs/source/conf.py`.
Ported from DictDumper's.

"""

from __future__ import annotations

#: Test tier (#172): reads the docs, a question about the tree.
__tier__ = 'LATEST'

import itertools
import pathlib
import re
import tempfile
import unittest

from tests.project.test_docs_mermaid_labels_unit import FLOWCHARTS, OPTION, blocks
from tests.project.test_docs_mermaid_links_unit import SOURCE_DIR, docs

#: The state diagram types.
STATES = ('stateDiagram', 'stateDiagram-v2')
#: The directions a flowchart runs top to bottom in.
DOWN = ('TD', 'TB')
#: A quoted label, which may hold any character a statement is read by.
QUOTED = re.compile(r'"[^"]*"')
#: An ``accDescr`` block left open on its line.
DESCRIPTION = re.compile(r'^accDescr\s*\{[^}]*$')
#: A ``subgraph`` statement, capturing its id: the first word, short of a ``[`` title.
SUBGRAPH = re.compile(r'^subgraph\s+(?P<id>[^\s\[]+)')
#: The first word of a flowchart statement that links no node.
UNLINKED = frozenset({'accTitle', 'accDescr', 'class', 'classDef', 'click', 'direction', 'linkStyle', 'style'})
#: A link's label, between bars.
LABEL = re.compile(r'\|[^|]*\|')
#: A node's shape around its label, innermost first, and the ``>label]`` flag.
SHAPE = re.compile(r'\[[^\[\]]*\]|\([^()]*\)|\{[^{}]*\}|(?<=\w)>[^\]]*\]')
#: A node's ``:::class``.
CLASSED = re.compile(r':::[\w-]+')
#: A link's end, as Mermaid's lexer reads one: ``---``, ``-->``, ``===``, ``==>``, ``-.-`` or ``-.->``,
#: any of them longer, and with an ``x``, ``o`` or ``<`` head.
_END = r'[xo<]?(?:-{2,}[-xo>]|={2,}[=xo>]|-?\.+-[xo>]?)'
#: A link: a text link (``-- text -->``), one of :data:`_END`'s, or an invisible ``~~~``.
LINK = re.compile(rf'(?<![-=.])[xo<]?(?:--|==|-\.)(?![-=.>xo])[^|]*?{_END}|{_END}|~{{3,}}')


def statements(body: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """A diagram's statements by line number, its header first.

    Directive options, front matter, blank lines, ``%%`` comments and an ``accDescr``
    block are left out.

    """
    lines = [(number, text.strip()) for number, text in body if text.strip()]
    while lines and OPTION.match(lines[0][1]):
        lines.pop(0)
    if lines[:1] and lines[0][1] == '---':
        lines = lines[[text for _, text in lines].index('---', 1) + 1:]
    found: list[tuple[int, str]] = []
    described: bool = False
    for number, text in lines:
        if described or DESCRIPTION.match(text):
            described = '}' not in text if described else True
        elif not text.startswith('%%'):
            found.append((number, text))
    return found


def _chain(statement: str) -> list[list[str]]:
    """The nodes a flowchart statement names, its quotes blanked, grouped between its links."""
    text = CLASSED.sub('', LABEL.sub(' ', statement))
    while (bare := SHAPE.sub('', text)) != text:
        text = bare
    return [part.replace('&', ' ').split() for part in LINK.split(text)]


def _closure(members: dict[str, set[str]], ident: str) -> set[str]:
    """A subgraph and everything in it, nested subgraphs' contents included."""
    found: set[str] = set()
    todo: list[str] = [ident]
    while todo:
        name = todo.pop()
        if name not in found:
            found.add(name)
            todo.extend(members.get(name, ()))
    return found


def _flowchart(lines: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Each line of a flowchart, and its fault, that runs it other than top to bottom.

    A subgraph holds the nodes its own statements name and the subgraphs inside it,
    less those a subgraph closed before it holds, as Mermaid assigns them. A link the
    check cannot read counts as none, so at worst it asks for a ``direction TB`` that
    Mermaid would ignore.

    """
    start, header = lines[0]
    found: list[tuple[int, str]] = []
    run = header.split()[1].rstrip(';') if len(header.split()) > 1 else ''
    if run not in DOWN:
        found.append((start, f'{header}: a flowchart is TD or TB'))
    opened: list[tuple[str, int, str]] = []
    closed: list[tuple[str, int, str]] = []
    named: dict[str, set[str]] = {}
    directed: set[str] = set()
    pairs: list[tuple[str, str]] = []
    for number, text in lines[1:]:
        for statement in (part.strip() for part in QUOTED.sub('""', text).split(';')):
            words, subgraph = statement.split(), SUBGRAPH.match(statement)
            if subgraph is not None:
                if opened:
                    named[opened[-1][0]].add(subgraph['id'])
                opened.append((subgraph['id'], number, text))
                named[subgraph['id']] = set()
            elif words == ['end'] and opened:
                closed.append(opened.pop())
            elif words[:1] == ['direction']:
                if words[1:] != ['TB']:
                    found.append((number, f'{text}: a direction is TB'))
                if opened:
                    directed.add(opened[-1][0])
            elif words and words[0].rstrip(':') not in UNLINKED:
                chain = _chain(statement)
                if opened:
                    named[opened[-1][0]].update(name for group in chain for name in group)
                pairs += [(tail, head) for left, right in itertools.pairwise(chain) for tail in left for head in right]
    members: dict[str, set[str]] = {}
    claimed: set[str] = set()
    for ident, _, _ in closed:
        members[ident] = named[ident] - claimed
        claimed |= members[ident]
    for ident, number, text in closed:
        inside = _closure(members, ident)
        if ident not in directed and not any((tail in inside) != (head in inside) for tail, head in pairs):
            found.append((number, f'{text}: no link crosses it, so it sets direction TB'))
    return sorted(found)


def _state(lines: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Each line of a state diagram, and its fault, that runs it other than top to bottom; a note's text is not read."""
    start, header = lines[0]
    found: list[tuple[int, str]] = []
    depth, top, note = 0, False, False
    for number, text in lines[1:]:
        bare = QUOTED.sub('""', text)
        words = bare.replace(';', ' ').split()
        if note:
            note = words[:2] != ['end', 'note']
        elif words[:1] == ['note']:
            note = ':' not in bare
        else:
            if words[:1] == ['direction']:
                if words[1:] != ['TB']:
                    found.append((number, f'{text}: a direction is TB'))
                elif not depth:
                    top = True
            depth += bare.count('{') - bare.count('}')
    if not top:
        found.append((start, f'{header}: sets no direction TB'))
    return sorted(found)


def flowchart_faults(page: pathlib.Path, root: pathlib.Path) -> list[str]:
    """The ``<path>:<line>: <statement>: <fault>`` of each line running a flowchart on ``page`` otherwise."""
    path = page.relative_to(root).as_posix()
    return [f'{path}:{number}: {fault}' for kind, body in blocks(page) if kind in FLOWCHARTS
            for number, fault in _flowchart(statements(body))]


def state_faults(page: pathlib.Path, root: pathlib.Path) -> list[str]:
    """The ``<path>:<line>: <statement>: <fault>`` of each line running a state diagram on ``page`` otherwise."""
    path = page.relative_to(root).as_posix()
    return [f'{path}:{number}: {fault}' for kind, body in blocks(page) if kind in STATES
            for number, fault in _state(statements(body))]


def pages() -> list[pathlib.Path]:
    """Each page under :file:`docs/source/`; the caller skips where the Sphinx project is not shipped."""
    docs()
    return sorted(SOURCE_DIR.rglob('*.rst'))


def _write(scratch: str, name: str, *diagrams: str) -> pathlib.Path:
    """A page named ``name`` under ``scratch`` holding each of ``diagrams`` as a ``mermaid`` directive."""
    page = pathlib.Path(scratch) / name
    page.write_text(''.join(f'.. mermaid::\n\n{diagram}\n' for diagram in diagrams), encoding='utf-8')
    return page


class FlowchartTests(unittest.TestCase):
    """Every flowchart, and every subgraph in one, runs top down."""

    def test_the_tree_has_a_flowchart(self) -> None:
        """A reading that missed every flowchart would leave the check below passing vacuously."""
        self.assertTrue([kind for page in pages() for kind, _ in blocks(page) if kind in FLOWCHARTS],
                        'no Mermaid flowchart under docs/source')

    def test_every_flowchart_runs_top_down(self) -> None:
        """A horizontal flowchart, or a subgraph laid out sideways, renders too small to read."""
        self.assertEqual([fault for page in pages() for fault in flowchart_faults(page, SOURCE_DIR)], [])

    def test_a_sideways_flowchart_is_named(self) -> None:
        """An LR, RL, BT or bare header and a direction other than TB are named, past front matter and comments;
        TD, TB and a sequence diagram pass."""
        with tempfile.TemporaryDirectory() as scratch:
            page = _write(scratch, 'page.rst',
                          '   ---\n'                    # 3
                          '   config:\n'
                          '     flowchart:\n'
                          '       curve: basis\n'
                          '   ---\n'
                          '   flowchart LR\n'           # 8
                          '       subgraph a [A]\n'
                          '           direction LR\n'   # 10
                          '           A1\n'
                          '       end\n'
                          '       subgraph b [B]\n'
                          '           direction RL\n'   # 14
                          '           B1 --> A1\n'
                          '       end\n'
                          '       subgraph c [C]\n'
                          '           direction TB\n'
                          '           C1\n'
                          '       end\n',
                          '   %% a comment\n'               # 24
                          '   flowchart TB\n'
                          '       accDescr {\n'
                          '           direction LR, in prose\n'
                          '       }\n'
                          '       direction BT\n',          # 29
                          '   graph RL;\n',                 # 33
                          '   flowchart\n',                 # 37
                          '   graph TD;\n'                  # 41
                          '       A --> B\n',
                          '   flowchart BT\n'               # 46
                          '       A --> B\n',
                          '   sequenceDiagram\n'            # 51
                          '       A->>B: direction LR\n')
            self.assertEqual(flowchart_faults(page, pathlib.Path(scratch)), [
                'page.rst:8: flowchart LR: a flowchart is TD or TB',
                'page.rst:10: direction LR: a direction is TB',
                'page.rst:14: direction RL: a direction is TB',
                'page.rst:29: direction BT: a direction is TB',
                'page.rst:33: graph RL;: a flowchart is TD or TB',
                'page.rst:37: flowchart: a flowchart is TD or TB',
                'page.rst:46: flowchart BT: a flowchart is TD or TB',
            ])

    def test_a_subgraph_no_link_crosses_is_named(self) -> None:
        """A subgraph no link crosses, counting its nested subgraphs, is named unless it sets TB. A link to a
        node in it or to the subgraph, invisible, labelled, chained, with text or after a ``;``, crosses it, and
        a node stays in the subgraph that closes first, as Mermaid assigns it."""
        with tempfile.TemporaryDirectory() as scratch:
            page = _write(scratch, 'page.rst',
                          '   flowchart TD\n'
                          '       subgraph lone [Nothing crosses it]\n'          # 4
                          '           A --> B\n'
                          '       end\n'
                          '       subgraph set [Sets its own]\n'
                          '           direction TB\n'
                          '           C\n'
                          '       end\n'
                          '       subgraph linked [A node links out]\n'
                          '           D["Shaped; and labelled"]\n'
                          '       end\n'
                          '       E --> D; E --> X\n'
                          '       subgraph whole ["Linked as a whole"]\n'
                          '           F\n'
                          '       end\n'
                          '       E -.-> whole\n'
                          '       subgraph hidden [Linked invisibly]\n'
                          '           G:::cls\n'
                          '       end\n'
                          '       G ~~~ E\n'
                          '       subgraph chained [Linked down a chain]\n'
                          '           H&I\n'
                          '       end\n'
                          '       E -->|"label"| J{"J"} -- text --> I\n'
                          '       subgraph held [Holds a node first]\n'
                          '           Q\n'
                          '       end\n'
                          '       subgraph again [Links to that node]\n'
                          '           R --> Q\n'
                          '       end\n'
                          '       subgraph first [Text links only]\n'             # 33
                          '           K -- yes --> L -->|"back"| K\n'
                          '       end\n'
                          '       subgraph second [Text links only too]\n'        # 36
                          '           M -- yes --> N -->|"back"| M\n'
                          '       end\n'
                          '       subgraph outer [Holds a linked subgraph]\n'     # 39
                          '           subgraph inner [Links to its parent]\n'
                          '               O\n'
                          '           end\n'
                          '           O --> P\n'
                          '       end\n')
            self.assertEqual(flowchart_faults(page, pathlib.Path(scratch)), [
                'page.rst:4: subgraph lone [Nothing crosses it]: no link crosses it, so it sets direction TB',
                'page.rst:33: subgraph first [Text links only]: no link crosses it, so it sets direction TB',
                'page.rst:36: subgraph second [Text links only too]: no link crosses it, so it sets direction TB',
                'page.rst:39: subgraph outer [Holds a linked subgraph]: no link crosses it, so it sets direction TB',
            ])


class StateDiagramTests(unittest.TestCase):
    """Every state diagram sets ``direction TB``, and nothing in it another direction."""

    def test_the_tree_has_a_state_diagram(self) -> None:
        """A reading that missed every state diagram would leave the check below passing vacuously."""
        self.assertTrue([kind for page in pages() for kind, _ in blocks(page) if kind in STATES],
                        'no Mermaid state diagram under docs/source')

    def test_every_state_diagram_runs_top_down(self) -> None:
        """Without ``direction TB``, or with another in a composite state, it runs sideways."""
        self.assertEqual([fault for page in pages() for fault in state_faults(page, SOURCE_DIR)], [])

    def test_a_sideways_state_diagram_is_named(self) -> None:
        """A diagram whose only ``direction TB`` is nested, and any other direction, are named; a quoted
        label's braces, a note's text and a flowchart are not read."""
        with tempfile.TemporaryDirectory() as scratch:
            page = _write(scratch, 'page.rst',
                          '   stateDiagram-v2\n'                  # 3
                          '       state Outer {\n'
                          '           direction TB\n'
                          '           [*] --> A\n'
                          '       }\n',
                          '   stateDiagram-v2\n'
                          '       state "a {b" as B\n'
                          '       note left of B : a { in a note\n'
                          '       direction TB\n'
                          '       note right of B\n'
                          '           direction LR\n'
                          '       end note\n'
                          '       state C {\n'
                          '           direction LR\n'             # 19
                          '       }\n',
                          '   stateDiagram\n'                     # 24
                          '       direction LR\n',                # 25
                          '   flowchart LR\n')
            self.assertEqual(state_faults(page, pathlib.Path(scratch)), [
                'page.rst:3: stateDiagram-v2: sets no direction TB',
                'page.rst:19: direction LR: a direction is TB',
                'page.rst:24: stateDiagram: sets no direction TB',
                'page.rst:25: direction LR: a direction is TB',
            ])


if __name__ == '__main__':
    unittest.main()
