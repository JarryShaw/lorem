# -*- coding: utf-8 -*-
"""The :mod:`lorem` package as a whole: what it exports, that it ships typed, and that its hints resolve."""

#: Test tier (#172): the package's surface and type hints, on every Python it supports.
__tier__ = 'ALL'

import inspect
import os
import re
import typing
import unittest

import lorem

#: The public names, in :data:`lorem.__all__`'s order.
PUBLIC = ['LoremGenerator', 'word', 'sentence', 'paragraph', 'get_word', 'get_sentence', 'get_paragraph']
#: A :pep:`440` public version.
VERSION = re.compile(r'^\d+(\.\d+)*((a|b|rc)\d+)?(\.post\d+)?(\.dev\d+)?$')


class TestSurface(unittest.TestCase):
    """``__all__``, ``__version__`` and the package layout (#136)."""

    def test_all(self) -> None:
        self.assertEqual(lorem.__all__, PUBLIC)
        for name in PUBLIC:
            with self.subTest(name=name):
                self.assertEqual(getattr(lorem, name).__module__, 'lorem')

    def test_version(self) -> None:
        self.assertIsInstance(lorem.__version__, str)
        self.assertRegex(lorem.__version__, VERSION)

    def test_typed_package(self) -> None:
        """PEP 561 marks a package as typed, never a single module."""
        self.assertTrue(hasattr(lorem, '__path__'))
        self.assertEqual(os.path.basename(lorem.__file__), '__init__.py')
        self.assertTrue(os.path.isfile(os.path.join(os.path.dirname(lorem.__file__), 'py.typed')))

    def test_type_hints_resolve(self) -> None:
        """:func:`typing.get_type_hints` resolves the hints of each function and method :mod:`lorem` defines (#134).

        Members come from the module's and the class's own namespaces: PyPy's :class:`object` slots are
        plain functions, which :func:`inspect.getmembers` would add without hints.

        """
        members = [member for member in vars(lorem).values()
                   if inspect.isfunction(member) and member.__module__ == 'lorem']
        members += [member.fget if isinstance(member, property) else member
                    for member in vars(lorem.LoremGenerator).values()
                    if inspect.isfunction(member) or isinstance(member, property)]
        names = {member.__qualname__ for member in members}
        self.assertLessEqual(set(PUBLIC[1:]), names)
        self.assertLessEqual({'LoremGenerator.' + name for name in ('__init__', '_gen_pool', 'gen_word')}, names)
        for member in members:
            with self.subTest(member=member.__qualname__):
                hints = typing.get_type_hints(member)
                self.assertIn('return', hints)


if __name__ == '__main__':
    unittest.main()
