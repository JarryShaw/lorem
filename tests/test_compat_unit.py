# -*- coding: utf-8 -*-
"""#226: :mod:`lorem._compat` resolves lorem's hints before 3.10, and leaves them as strings from 3.10.

* :class:`TestResolveAnnotations` -- each string hint of a module's functions, its classes' methods and its
  properties' getters becomes its :mod:`typing` equivalent before 3.10, and stays a string from 3.10, where
  :func:`typing.get_type_hints` evaluates it. A function another module defines is left alone.
* :class:`TestThePackage` -- :file:`lorem/__init__.py` resolves each annotated module of :mod:`lorem`, so no hint of
  lorem's is a string before 3.10, and every one is from 3.10, as ``from __future__ import annotations`` keeps it.

"""

from __future__ import annotations

#: Test tier (#172): the port runs below 3.10 alone, so every leg, the KTLO ones included, must run it.
__tier__ = 'ALL'

import ast
import importlib
import os
import pkgutil
import sys
import types
import typing
import unittest
from collections.abc import Callable, Iterator

import lorem
from lorem import _compat

#: Whether this Python evaluates ``int | None`` and ``list[str]``, so the port leaves each hint a string.
NATIVE = sys.version_info >= (3, 10)
#: A module annotated as lorem is, each hint covering a form the port evaluates.
SOURCE = '''\
from __future__ import annotations

import collections.abc
from collections.abc import Callable, Iterable, Iterator
from typing import Any


def function(a: int | None, b: list[str], c: tuple[int, ...], d: dict[str, Any],
             e: str | Callable[..., str] | None, f: collections.abc.Iterator[str],
             g: Callable[[int], str], h: None | int = None) -> Iterable[str]:
    return ()


class Class:

    def method(self, value: set[int]) -> frozenset[int]:
        return frozenset(value)

    @property
    def prop(self) -> type[int]:
        return int
'''


def probe(name: str = 'lorem_226_probe', source: str = SOURCE) -> types.ModuleType:
    """A fresh module ``name``, running ``source``."""
    module = types.ModuleType(name)
    exec(compile(source, f'<{name}>', 'exec', dont_inherit=True), vars(module))
    return module


def hints(module: types.ModuleType) -> dict[str, dict[str, object]]:
    """The annotations of :data:`SOURCE`'s function, method and property getter in ``module``."""
    return {'function': dict(module.function.__annotations__),
            'method': dict(module.Class.method.__annotations__),
            'prop': dict(module.Class.prop.fget.__annotations__)}


#: :data:`SOURCE`'s annotations, as written.
WRITTEN = {
    'function': {'a': 'int | None', 'b': 'list[str]', 'c': 'tuple[int, ...]', 'd': 'dict[str, Any]',
                 'e': 'str | Callable[..., str] | None', 'f': 'collections.abc.Iterator[str]',
                 'g': 'Callable[[int], str]', 'h': 'None | int', 'return': 'Iterable[str]'},
    'method': {'value': 'set[int]', 'return': 'frozenset[int]'},
    'prop': {'return': 'type[int]'},
}


def resolved() -> dict[str, dict[str, object]]:
    """:data:`SOURCE`'s annotations as the port evaluates them, into their :mod:`typing` equivalents."""
    return {
        'function': {'a': typing.Optional[int], 'b': typing.List[str], 'c': typing.Tuple[int, ...],
                     'd': typing.Dict[str, typing.Any], 'e': typing.Union[str, typing.Callable[..., str], None],
                     'f': typing.Iterator[str], 'g': typing.Callable[[int], str], 'h': typing.Optional[int],
                     'return': typing.Iterable[str]},
        'method': {'value': typing.Set[int], 'return': typing.FrozenSet[int]},
        'prop': {'return': typing.Type[int]},
    }


def modules() -> list[types.ModuleType]:
    """Each module of :mod:`lorem`, private ones included."""
    return [importlib.import_module(f'lorem.{info.name}') for info in pkgutil.iter_modules(lorem.__path__)]


def lorem_functions() -> list[Callable[..., object]]:
    """The functions each module of :mod:`lorem` defines, and the methods of the classes it defines."""
    found = []
    for module in modules():
        for value in vars(module).values():
            if getattr(value, '__module__', None) != module.__name__:
                continue
            members = vars(value).values() if isinstance(value, type) else (value,)
            found += [member for member in members if isinstance(member, types.FunctionType)]
    return found


class TestResolveAnnotations(unittest.TestCase):
    """:func:`lorem._compat.resolve_annotations` on a module written as lorem's are."""

    def test_the_hints_resolve(self) -> None:
        module = probe()
        self.assertEqual(hints(module), WRITTEN)
        _compat.resolve_annotations(module)
        self.assertEqual(hints(module), WRITTEN if NATIVE else resolved())
        for function in (module.function, module.Class.method, module.Class.prop.fget):
            with self.subTest(function=function.__qualname__):
                self.assertEqual(sorted(typing.get_type_hints(function)), sorted(function.__annotations__))

    def test_again_changes_nothing(self) -> None:
        module = probe()
        _compat.resolve_annotations(module)
        once = hints(module)
        _compat.resolve_annotations(module)
        self.assertEqual(hints(module), once)

    def test_a_function_another_module_defines_is_left_alone(self) -> None:
        """A function is resolved with its own module, whose globals its hints read."""
        module, other = probe(), probe('lorem_226_other')
        module.borrowed = other.function
        _compat.resolve_annotations(module)
        self.assertEqual(other.function.__annotations__, WRITTEN['function'])

    @unittest.skipIf(NATIVE, 'from 3.10, each hint stays a string')
    def test_a_name_no_namespace_holds_raises(self) -> None:
        module = probe(source='from __future__ import annotations\n\ndef function(a: Missing | None) -> None:\n'
                              '    pass\n')
        with self.assertRaises(NameError):
            _compat.resolve_annotations(module)

    def test_the_functions_are_those_the_module_defines(self) -> None:
        """Its functions, its classes' methods and its properties' getters, and nothing another module defines."""
        module = probe()
        module.borrowed = Iterator
        found = _compat._functions(module)  # pylint: disable=protected-access
        self.assertEqual(sorted(function.__qualname__ for function in found),
                         ['Class.method', 'Class.prop', 'function'])


class TestThePackage(unittest.TestCase):
    """:file:`lorem/__init__.py` resolves every annotated module of :mod:`lorem`."""

    def test_no_hint_is_a_string_before_3_10_and_each_is_from_it(self) -> None:
        functions = lorem_functions()
        self.assertTrue(functions)
        for function in functions:
            with self.subTest(function=f'{function.__module__}.{function.__qualname__}'):
                self.assertTrue(function.__annotations__, 'every function of lorem is annotated')
                self.assertEqual({isinstance(hint, str) for hint in function.__annotations__.values()}, {NATIVE})

    def test_the_call_names_each_annotated_module(self) -> None:
        """The modules :file:`lorem/__init__.py` passes are those of :file:`lorem/` holding an annotation, as their
        source reads."""
        root = os.path.dirname(lorem.__file__)
        with open(lorem.__file__, encoding='utf-8') as file:
            tree = ast.parse(file.read())
        calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Attribute) and node.func.attr == 'resolve_annotations']
        self.assertEqual(len(calls), 1)
        passed = sorted(arg.id for arg in calls[0].args if isinstance(arg, ast.Name))
        self.assertEqual(len(passed), len(calls[0].args), 'pass each module by its name')
        annotated = []
        for name in sorted(os.listdir(root)):
            if name.endswith('.py') and name != '__init__.py':
                with open(os.path.join(root, name), encoding='utf-8') as file:
                    nodes = list(ast.walk(ast.parse(file.read())))
                if any((isinstance(node, ast.arg) and node.annotation is not None)
                       or (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.returns is not None)
                       for node in nodes):
                    annotated.append(name[:-3])
        self.assertEqual(passed, annotated)


if __name__ == '__main__':
    unittest.main()
