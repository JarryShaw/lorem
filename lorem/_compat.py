"""Compatibility
===================

Ports of what :mod:`lorem` relies on from a Python newer than its floor, each behind a
:data:`sys.version_info` branch, so the code keeps the newer grammar.

.. list-table::
   :header-rows: 1

   * - Name
     - Below
     - Supplied By
     - On Newer Interpreters
   * - :func:`resolve_annotations`
     - Python 3.10
     - evaluates each string hint into its :mod:`typing` equivalent
     - a no-op

:func:`resolve_annotations` ports the evaluation of annotations. :mod:`lorem` writes its hints as
``int | None`` (:pep:`604`, 3.10) and ``list[str]`` (:pep:`585`, 3.9), which ``from __future__ import
annotations`` keeps as strings. Before 3.10, :func:`typing.get_type_hints` cannot evaluate them, so there
each string is evaluated here once, at import, into its :mod:`typing` equivalent.

"""
from __future__ import annotations

import sys
import types

__all__ = [
    # functions
    'resolve_annotations',
]


def _functions(module: types.ModuleType) -> list[types.FunctionType]:
    """The functions ``module`` defines, and those of each class it defines: a property as its getter, and a
    :class:`staticmethod` or :class:`classmethod` as its function."""
    found = []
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


# typing.get_type_hints evaluates PEP 585's generics from 3.9 and PEP 604's unions from 3.10, so the hints
# ``from __future__ import annotations`` keeps as strings all evaluate from 3.10 (#226).
if sys.version_info < (3, 10):  # pragma: no cover
    import builtins
    import collections.abc
    import typing
    from typing import Any

    #: Generics a Python before 3.9 cannot subscript, each by its :mod:`typing` alias.
    _GENERICS = {list: typing.List, tuple: typing.Tuple, dict: typing.Dict, set: typing.Set,
                 frozenset: typing.FrozenSet, type: typing.Type,
                 collections.abc.Callable: typing.Callable, collections.abc.Iterable: typing.Iterable,
                 collections.abc.Iterator: typing.Iterator, collections.abc.Sequence: typing.Sequence,
                 collections.abc.Mapping: typing.Mapping}

    class _Hint:
        """A value an annotation names, taking ``|`` as :data:`typing.Union` and ``[]`` as its alias's."""

        __slots__ = ('value',)

        def __init__(self, value: Any) -> None:
            self.value = value

        def __getattr__(self, name: str) -> _Hint:
            return _Hint(getattr(self.value, name))

        def __getitem__(self, args: Any) -> _Hint:
            return _Hint(_GENERICS.get(self.value, self.value)[_unwrap(args)])

        def __or__(self, other: Any) -> _Hint:
            return _Hint(typing.Union[self.value, _unwrap(other)])

        def __ror__(self, other: Any) -> _Hint:
            return _Hint(typing.Union[_unwrap(other), self.value])

    def _unwrap(value: Any) -> Any:
        """``value`` with each :class:`_Hint` in it replaced by what it holds."""
        if isinstance(value, _Hint):
            return value.value
        if isinstance(value, (tuple, list)):
            return type(value)(_unwrap(item) for item in value)
        return value

    def _evaluate(hint: str, namespace: dict[str, Any]) -> Any:
        """``hint`` evaluated with each name it reads, from ``namespace`` or the builtins, as a :class:`_Hint`."""
        code = compile(hint, '<annotation>', 'eval')
        # NOTE: co_names holds attribute names too; one naming no global or builtin is left out, as eval never
        # looks it up by name.
        names = {name: _Hint(namespace[name] if name in namespace else getattr(builtins, name))
                 for name in code.co_names if name in namespace or hasattr(builtins, name)}
        value = eval(code, {'__builtins__': {}}, names)  # nosec: B307 # pylint: disable=eval-used # lorem's own hint
        return _unwrap(value)

    def resolve_annotations(*modules: types.ModuleType) -> None:
        """Evaluate each string annotation of ``modules``' functions into its :mod:`typing` equivalent."""
        for module in modules:
            for function in _functions(module):
                annotations = function.__annotations__
                for name, hint in list(annotations.items()):
                    if isinstance(hint, str):
                        annotations[name] = _evaluate(hint, function.__globals__)
else:
    def resolve_annotations(*modules: types.ModuleType) -> None:
        """Leave each annotation of ``modules`` a string, which :func:`typing.get_type_hints` evaluates."""
        del modules
