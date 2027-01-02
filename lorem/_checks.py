"""Argument Checks
=====================

The argument checks of :mod:`lorem`.

"""
from __future__ import annotations

import operator
import random
from collections.abc import Iterable, Sequence, Sized
from typing import Any


def _count(count: Any, least: int | None = None) -> int:
    """Return ``count`` as an :obj:`int`: :exc:`TypeError` unless an integer, :exc:`ValueError` if below ``least``."""
    try:
        value = operator.index(count)
    except TypeError:
        raise TypeError(f'count must be an integer, not {count!r}') from None
    if least is not None and value < least:
        raise ValueError(f'count must be at least {least}, not {count!r}')
    return value


def _draw_count(count: Any) -> int:
    """Return a ``get_*`` function's count, drawn with :func:`random.randint` if a tuple, as :func:`_count`."""
    if isinstance(count, tuple):
        count = random.randint(*count)  # nosec: B311 # filler text, not security
    return _count(count, 0)


def _check_pool(pool: Iterable[str]) -> None:
    """Raise :exc:`ValueError` for a sized ``pool`` holding no words; an unsized one raises once drawn from."""
    # NOTE: not `not pool`, which calls a pool's __bool__ before its __len__.
    if isinstance(pool, Sized) and not len(pool):  # pylint: disable=use-implicit-booleaness-not-len
        raise ValueError('pool must hold at least one word')


def _refuse_str(pool: Iterable[str]) -> None:
    """Raise :exc:`TypeError` for a :obj:`str` ``pool``, whose letters would be drawn as words (:issue:`207`)."""
    if isinstance(pool, str):
        raise TypeError('pool must be an iterable of words, not a str')


def _check_range(name: str, value: Any, least: int = 1) -> None:
    """Raise :exc:`ValueError` for a pair of integers with a low bound below ``least``.

    Such a ``word_range`` could draw an empty clause, and such a ``comma`` a negative number of commas.
    Anything else goes to :func:`random.randint` as given, so a range that raises there raises on the draw, and
    an iterator is not consumed (:issue:`206`).

    """
    if not isinstance(value, Sequence):
        return
    try:
        low, _ = map(operator.index, value)
    except (TypeError, ValueError):
        return
    if low < least:
        raise ValueError(f"{name}'s low bound must be at least {least}, not {low!r}")
