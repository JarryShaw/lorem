# -*- coding: utf-8 -*-
"""#220: a module docstring's ``=`` title underline runs six past the title.

The *Heading Case and Shape* section of
:file:`docs/source/contributing/conventions/documentation.rst` rules that where a
module docstring opens on a title underlined with ``=``, the underline is the
title's length plus six, and that every module under :file:`lorem/` opens on one.
The title is measured as written, stripped of surrounding whitespace, with any
inline markup counted character for character.

* :class:`TestTheModules` -- every module under :data:`TREES` whose docstring opens
  on such a heading keeps the rule, and every module under :file:`lorem/`, private
  ones included, opens on one.

The check is textual and imports nothing it scans. It reads the modules the tree
has, so it runs in the source distribution too, over what that ships. Ported from
PyPCAPKit's.

"""

from __future__ import annotations

#: Test tier (#172): reads the repository's modules as text, a question about the tree.
__tier__ = 'LATEST'

import ast
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
#: The trees whose module docstrings are held to the rule.
TREES = ('lorem', 'tests', 'util', 'docs')
#: The tree each of whose modules opens on a heading.
PACKAGE = 'lorem'
#: How far the underline runs past the title.
OVERHANG = 6


def heading(docstring: str | None) -> tuple[str, str] | None:
    """The title and ``=`` underline ``docstring`` opens on, or :data:`None` if it opens on neither."""
    lines = (docstring or '').split('\n')
    if len(lines) < 2:
        return None
    title, underline = lines[0].strip(), lines[1].strip()
    if not title or not underline or set(underline) != {'='}:
        return None
    return title, underline


def balanced(title: str, underline: str) -> bool:
    """Whether ``underline`` runs exactly :data:`OVERHANG` past ``title``."""
    return len(underline) == len(title) + OVERHANG


def module_headings() -> dict[str, tuple[str, str]]:
    """The heading of every module under :data:`TREES` whose docstring opens on one, by path."""
    found = {}
    for tree in TREES:
        for path in sorted((ROOT / tree).rglob('*.py')):
            name = path.relative_to(ROOT).as_posix()
            pair = heading(ast.get_docstring(ast.parse(path.read_text(encoding='utf-8'), name), clean=False))
            if pair is not None:
                found[name] = pair
    return found


class TestTheModules(unittest.TestCase):
    """Every module docstring's ``=`` underline runs six past its title."""

    headings = module_headings()

    def test_every_package_module_opens_on_a_heading(self) -> None:
        """Every module under :data:`PACKAGE` opens on one, private ones included, so the sweep is never vacuous."""
        modules = sorted(path.relative_to(ROOT).as_posix() for path in (ROOT / PACKAGE).rglob('*.py'))
        self.assertIn('lorem/__init__.py', modules)
        missing = [name for name in modules if name not in self.headings]
        self.assertEqual(missing, [], 'open each docstring on a Title Case title over its = underline')

    def test_every_underline_runs_six_past_its_title(self) -> None:
        """An underline of any other length names its module and the length it needs."""
        off = sorted(f'{name}: {len(underline)} for a title of {len(title)}, needs {len(title) + OVERHANG}'
                     for name, (title, underline) in self.headings.items()
                     if not balanced(title, underline))
        self.assertEqual(off, [], 'rewrite each underline to the title length plus six')

    def test_markup_is_counted_as_written(self) -> None:
        """A title carrying a role or a literal is measured with its markup, not as it renders."""
        self.assertTrue(balanced(':mod:`lorem.strings` Functions', '=' * 36))
        self.assertFalse(balanced(':mod:`lorem.strings` Functions', '=' * 30))

    def test_the_heading_reader(self) -> None:
        """Only a non-empty title over a run of ``=`` counts as a heading."""
        self.assertEqual(heading('Some Module\n=================\n'), ('Some Module', '=' * 17))
        self.assertIsNone(heading('Some Module\n-----------------\n'))
        self.assertIsNone(heading('A summary line.\n\nA body.\n'))
        self.assertIsNone(heading('One line'))
        self.assertIsNone(heading(None))


if __name__ == '__main__':
    unittest.main()
