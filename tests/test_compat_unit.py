# -*- coding: utf-8 -*-
"""#226: :mod:`lorem._compat` resolves lorem's hints before 3.10, and leaves them as strings from 3.10.

* :class:`TestResolveAnnotations` -- each string hint of a module's functions, its classes' methods, static and
  class methods included, and its properties' getters becomes its :mod:`typing` equivalent before 3.10, each union's
  members in the order written and each name read from the module's globals before the builtins, and stays a string
  from 3.10, where :func:`typing.get_type_hints` evaluates it. A function another module defines is left alone.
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
from collections.abc import Iterator

import lorem
from lorem import _compat

# pylint: disable=no-member # a probe module's members are those its source defines, run by exec

#: Whether this Python evaluates ``int | None`` and ``list[str]``, so the port leaves each hint a string.
NATIVE = sys.version_info >= (3, 10)
#: A module annotated as lorem is, each hint covering a form the port evaluates.
SOURCE = '''\
from __future__ import annotations

import collections.abc
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from typing import Any


def function(a: int | None, b: list[str], c: tuple[int, ...], d: dict[str, Any],
             e: str | Callable[..., str] | None, f: collections.abc.Iterator[str],
             g: Callable[[int], str], h: None | int = None) -> Iterable[str]:
    return ()


def lookup(keys: Sequence[str], table: Mapping[str, int]) -> list[int]:
    return [table[key] for key in keys]


class Class:

    def method(self, value: set[int]) -> frozenset[int]:
        return frozenset(value)

    @property
    def prop(self) -> type[int]:
        return int
'''
#: A class holding a static and a class method, annotated as lorem's methods are.
METHODS = '''\
from __future__ import annotations


class Class:

    @staticmethod
    def static(value: int | None) -> list[str]:
        return []

    @classmethod
    def klass(cls, value: list[str]) -> int | None:
        return None
'''
#: A module whose global shadows a builtin its hints name.
SHADOWING = '''\
from __future__ import annotations

bytes = str


def function(a: bytes, b: list[bytes]):
    pass
'''


def probe(name: str = 'lorem_226_probe', source: str = SOURCE) -> types.ModuleType:
    """A fresh module ``name``, running ``source``."""
    module = types.ModuleType(name)
    exec(compile(source, f'<{name}>', 'exec', dont_inherit=True), vars(module))  # pylint: disable=exec-used
    return module


def hints(module: types.ModuleType) -> dict[str, dict[str, object]]:
    """The annotations of :data:`SOURCE`'s functions, method and property getter in ``module``."""
    return {'function': dict(module.function.__annotations__),
            'lookup': dict(module.lookup.__annotations__),
            'method': dict(module.Class.method.__annotations__),
            'prop': dict(module.Class.prop.fget.__annotations__)}


#: :data:`SOURCE`'s annotations, as written.
WRITTEN = {
    'function': {'a': 'int | None', 'b': 'list[str]', 'c': 'tuple[int, ...]', 'd': 'dict[str, Any]',
                 'e': 'str | Callable[..., str] | None', 'f': 'collections.abc.Iterator[str]',
                 'g': 'Callable[[int], str]', 'h': 'None | int', 'return': 'Iterable[str]'},
    'lookup': {'keys': 'Sequence[str]', 'table': 'Mapping[str, int]', 'return': 'list[int]'},
    'method': {'value': 'set[int]', 'return': 'frozenset[int]'},
    'prop': {'return': 'type[int]'},
}


def resolved() -> dict[str, dict[str, object]]:
    """:data:`SOURCE`'s annotations as the port evaluates them, into their :mod:`typing` equivalents, each union's
    members in the order written."""
    return {
        'function': {'a': typing.Optional[int], 'b': typing.List[str], 'c': typing.Tuple[int, ...],
                     'd': typing.Dict[str, typing.Any], 'e': typing.Union[str, typing.Callable[..., str], None],
                     'f': typing.Iterator[str], 'g': typing.Callable[[int], str], 'h': typing.Union[None, int],
                     'return': typing.Iterable[str]},
        'lookup': {'keys': typing.Sequence[str], 'table': typing.Mapping[str, int], 'return': typing.List[int]},
        'method': {'value': typing.Set[int], 'return': typing.FrozenSet[int]},
        'prop': {'return': typing.Type[int]},
    }


def modules() -> list[types.ModuleType]:
    """Each module of :mod:`lorem`, private ones included."""
    return [importlib.import_module(f'lorem.{info.name}') for info in pkgutil.iter_modules(lorem.__path__)]


def lorem_functions() -> list[types.FunctionType]:
    """The functions each module of :mod:`lorem` defines, and the methods of the classes it defines: a property as
    its getter, and a :class:`staticmethod` or :class:`classmethod` as its function."""
    found: list[types.FunctionType] = []
    for module in modules():
        for value in vars(module).values():
            if getattr(value, '__module__', None) != module.__name__:
                continue
            for member in vars(value).values() if isinstance(value, type) else (value,):
                if isinstance(member, property):
                    member = member.fget
                elif isinstance(member, (staticmethod, classmethod)):
                    member = member.__func__
                if isinstance(member, types.FunctionType):
                    found.append(member)
    return found


class TestResolveAnnotations(unittest.TestCase):
    """:func:`lorem._compat.resolve_annotations` on a module written as lorem's are."""

    def test_the_hints_resolve(self) -> None:
        module = probe()
        self.assertEqual(hints(module), WRITTEN)
        _compat.resolve_annotations(module)
        self.assertEqual(hints(module), WRITTEN if NATIVE else resolved())
        if not NATIVE:
            # NOTE: typing.Union's == ignores member order, which __args__ keeps.
            for key, expected in resolved().items():
                for name, hint in expected.items():
                    with self.subTest(function=key, hint=name):
                        self.assertEqual(getattr(hints(module)[key][name], '__args__'), getattr(hint, '__args__'))
        for function in (module.function, module.lookup, module.Class.method, module.Class.prop.fget):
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
        vars(module)['borrowed'] = other.function
        _compat.resolve_annotations(module)
        self.assertEqual(other.function.__annotations__, WRITTEN['function'])

    @unittest.skipIf(NATIVE, 'from 3.10, each hint stays a string')
    def test_a_name_no_namespace_holds_raises(self) -> None:
        module = probe(source='from __future__ import annotations\n\ndef function(a: Missing | None) -> None:\n'
                              '    pass\n')
        with self.assertRaises(NameError):
            _compat.resolve_annotations(module)

    def test_a_global_comes_before_a_builtin(self) -> None:
        """A hint reads a name from its module's globals before the builtins, as :func:`typing.get_type_hints`
        does."""
        module = probe('lorem_226_shadowing', SHADOWING)
        _compat.resolve_annotations(module)
        self.assertEqual(module.function.__annotations__,
                         {'a': 'bytes', 'b': 'list[bytes]'} if NATIVE else {'a': str, 'b': typing.List[str]})
        self.assertIs(typing.get_type_hints(module.function)['a'], str)

    def test_the_functions_are_those_the_module_defines(self) -> None:
        """Its functions, its classes' methods and its properties' getters, and nothing another module defines."""
        module = probe()
        vars(module)['borrowed'] = Iterator
        found = _compat._functions(module)  # pylint: disable=protected-access
        self.assertEqual(sorted(function.__qualname__ for function in found),
                         ['Class.method', 'Class.prop', 'function', 'lookup'])

    def test_a_static_and_a_class_method_resolve(self) -> None:
        """Each is unwrapped to its function, as a property is to its getter."""
        module = probe('lorem_226_methods', METHODS)
        found = _compat._functions(module)  # pylint: disable=protected-access
        self.assertEqual(sorted(function.__qualname__ for function in found), ['Class.klass', 'Class.static'])
        _compat.resolve_annotations(module)
        cases = ((module.Class.static, {'value': 'int | None', 'return': 'list[str]'},
                  {'value': typing.Optional[int], 'return': typing.List[str]}),
                 (module.Class.klass.__func__, {'value': 'list[str]', 'return': 'int | None'},
                  {'value': typing.List[str], 'return': typing.Optional[int]}))
        for function, written, typed in cases:
            with self.subTest(function=function.__qualname__):
                self.assertEqual(function.__annotations__, written if NATIVE else typed)
                evaluated = typing.get_type_hints(function)
                self.assertEqual(sorted(evaluated), ['return', 'value'])
                self.assertEqual([hint for hint in evaluated.values() if isinstance(hint, str)], [])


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
