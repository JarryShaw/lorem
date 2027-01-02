# -*- coding: utf-8 -*-
"""The :mod:`lorem` package as a whole: what it exports, that it ships typed, and that its hints resolve."""

from __future__ import annotations

#: Test tier (#172): the package's surface and type hints, on every Python it supports.
__tier__ = 'ALL'

import ast
import importlib
import inspect
import os
import pickle
import pkgutil
import re
import types
import typing
import unittest
from collections.abc import Iterator
from unittest import mock

import lorem
import lorem.iterators

#: The public names, in :data:`lorem.__all__`'s order.
PUBLIC = ['LoremGenerator', 'word', 'sentence', 'paragraph', 'get_word', 'get_sentence', 'get_paragraph']
#: Each public module, by the names :mod:`lorem` re-exports from it (#220).
MODULES = {'lorem.generator': ['LoremGenerator'],
           'lorem.iterators': ['word', 'sentence', 'paragraph'],
           'lorem.strings': ['get_word', 'get_sentence', 'get_paragraph']}
#: A :pep:`440` public version.
VERSION = re.compile(r'^\d+(\.\d+)*((a|b|rc)\d+)?(\.post\d+)?(\.dev\d+)?$')


def modules() -> list[types.ModuleType]:
    """:mod:`lorem` and each of its modules, private ones included."""
    return [lorem] + [importlib.import_module(f'lorem.{info.name}') for info in pkgutil.iter_modules(lorem.__path__)]


class TestSurface(unittest.TestCase):
    """``__all__``, ``__version__`` and the package layout (#136, #220)."""

    def test_all(self) -> None:
        self.assertEqual(lorem.__all__, PUBLIC)
        for module, names in MODULES.items():
            for name in names:
                with self.subTest(name=name):
                    self.assertEqual(getattr(lorem, name).__module__, module)
                    self.assertIs(getattr(lorem, name), getattr(importlib.import_module(module), name))

    def test_the_reexports_are_the_public_modules_all(self) -> None:
        """Each public module has an ``__all__``, and :mod:`lorem` re-exports their union alone."""
        public = [module for module in modules()[1:] if not module.__name__.rpartition('.')[2].startswith('_')]
        self.assertEqual(sorted(module.__name__ for module in public), sorted(MODULES))
        for module in public:
            with self.subTest(module=module.__name__):
                self.assertEqual(module.__all__, MODULES[module.__name__])
        self.assertEqual(sorted(lorem.__all__), sorted(name for module in public for name in module.__all__))

    def test_the_package_defines_nothing_of_its_own(self) -> None:
        """:mod:`lorem` binds its modules, its re-exports and its dunders alone, ``_TEXT`` no longer among them."""
        names = {name for name, value in vars(lorem).items()
                 if not name.startswith('__') and not isinstance(value, types.ModuleType)}
        self.assertEqual(names, set(PUBLIC))

    def test_the_default_pool_is_the_word_pools_tuple(self) -> None:
        """``lorem.generator._TEXT``, every signature's default pool, is :mod:`lorem._pool`'s tuple, so a default
        each call shares cannot be changed."""
        pool = importlib.import_module('lorem._pool')
        self.assertIs(lorem.generator._TEXT, pool.TEXT)  # pylint: disable=protected-access
        self.assertIsInstance(pool.TEXT, tuple)

    def test_each_public_name_pickles_by_its_module(self) -> None:
        """A pickle names a public name's own module and loads back, and a protocol 2 pickle naming it on
        :mod:`lorem`, as 1.x wrote, loads it too."""
        for module, names in MODULES.items():
            for name in names:
                with self.subTest(name=name):
                    obj = getattr(lorem, name)
                    self.assertIn(f'c{module}\n{name}\n'.encode(), pickle.dumps(obj, protocol=2))
                    self.assertIs(pickle.loads(pickle.dumps(obj)), obj)
                    self.assertIs(pickle.loads(b'\x80\x02clorem\n' + name.encode() + b'\nq\x00.'), obj)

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

        Members come from each module's and the class's own namespaces: PyPy's :class:`object` slots are plain
        functions, which :func:`inspect.getmembers` would add without hints.

        """
        members = [member for module in modules() for member in vars(module).values()
                   if inspect.isfunction(member) and member.__module__ == module.__name__]
        members += [member.fget if isinstance(member, property) else member
                    for member in vars(lorem.LoremGenerator).values()
                    if inspect.isfunction(member) or isinstance(member, property)]
        names = {member.__qualname__ for member in members}
        self.assertLessEqual(set(PUBLIC[1:]) | {'_capitalise', '_count', '_word'}, names)
        self.assertLessEqual({'LoremGenerator.' + name for name in ('__init__', '_gen_pool', 'gen_word')}, names)
        for member in members:
            with self.subTest(member=member.__qualname__):
                hints = typing.get_type_hints(member)
                self.assertIn('return', hints)


class Marked(lorem.LoremGenerator):
    """A generator whose pool is one word, ``zz``, without end."""

    def _gen_pool(self, dupe: int = 1) -> Iterator[str]:
        while True:
            yield 'zz'


class TestTheFunctionsDrawThroughTheClass(unittest.TestCase):
    """Each public function's generator looks up ``lorem.iterators.LoremGenerator`` as it first draws, so patching
    that name changes what it draws (#220)."""

    #: Each public function's call, and what it gives with :class:`Marked` patched in.
    CALLS = {
        'word': (lambda: next(lorem.word()), 'zz'),
        'sentence': (lambda: next(lorem.sentence(comma=(0, 0), word_range=(2, 2))), 'Zz zz.'),
        'paragraph': (lambda: next(lorem.paragraph(comma=(0, 0), word_range=(1, 1), sentence_range=(2, 2))),
                      'Zz. Zz.'),
        'get_word': (lambda: lorem.get_word(3), 'zz zz zz'),
        'get_sentence': (lambda: lorem.get_sentence(comma=(1, 1), word_range=(1, 1)), 'Zz, zz.'),
        'get_paragraph': (lambda: lorem.get_paragraph(comma=(0, 0), word_range=(1, 1), sentence_range=(1, 1)),
                          'Zz.'),
    }

    def test_patching_the_class_changes_each_draw(self) -> None:
        self.assertEqual(set(self.CALLS), set(PUBLIC[1:]))
        for name, (call, marked) in self.CALLS.items():
            with self.subTest(name=name):
                self.assertNotEqual(call(), marked)
                with mock.patch.object(lorem.iterators, 'LoremGenerator', Marked):
                    self.assertEqual(call(), marked)
                self.assertNotEqual(call(), marked)

    def test_a_generator_made_before_the_patch_draws_through_it(self) -> None:
        """The name is looked up on the first draw, not on the call."""
        made = {'word': lorem.word(), 'sentence': lorem.sentence(comma=(0, 0), word_range=(2, 2)),
                'paragraph': lorem.paragraph(comma=(0, 0), word_range=(1, 1), sentence_range=(2, 2))}
        with mock.patch.object(lorem.iterators, 'LoremGenerator', Marked):
            for name, generator in made.items():
                with self.subTest(name=name):
                    self.assertEqual(next(generator), self.CALLS[name][1])


class TestNoSelfImport(unittest.TestCase):
    """No module of :mod:`lorem` imports the package itself, only its modules, so no import cycle runs through
    :file:`lorem/__init__.py` (#220)."""

    def test_no_module_imports_the_package(self) -> None:
        found = 0
        for module in modules()[1:]:
            imports = [node for node in ast.walk(ast.parse(inspect.getsource(module)))
                       if isinstance(node, (ast.Import, ast.ImportFrom))]
            for node in imports:
                with self.subTest(module=module.__name__, line=node.lineno):
                    if isinstance(node, ast.Import):
                        self.assertFalse([alias.name for alias in node.names
                                          if alias.name == 'lorem' or alias.name.startswith('lorem.')])
                    else:
                        self.assertEqual(node.level, 0, 'import a module by its absolute name')
                        self.assertNotEqual(node.module, 'lorem', 'import from a module, not the package')
                        found += (node.module or '').startswith('lorem.')
        self.assertTrue(found, 'no import of a module of lorem found, so this checks nothing')


class TestSource(unittest.TestCase):
    """Each public name's source is found where its ``__module__`` says, as :mod:`inspect` and pydoc look (#220)."""

    def test_getsource(self) -> None:
        for name in PUBLIC:
            with self.subTest(name=name):
                obj = getattr(lorem, name)
                keyword = 'class' if inspect.isclass(obj) else 'def'
                self.assertRegex(inspect.getsource(obj), r'^{} {}\b'.format(keyword, name))

    def test_the_class_is_defined_where_its_module_says(self) -> None:
        """A class's source, and Sphinx's source order for its members, is read from its ``__module__``'s file."""
        source = inspect.getsource(importlib.import_module(lorem.LoremGenerator.__module__))
        self.assertRegex(source, r'(?m)^class LoremGenerator\b')
        self.assertLess(source.index('    def gen_word('), source.index('    def gen_sentence('))
        self.assertLess(source.index('    def gen_sentence('), source.index('    def gen_paragraph('))


if __name__ == '__main__':
    unittest.main()
