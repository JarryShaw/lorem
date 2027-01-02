"""Argument Checks
=====================

The argument checks of :mod:`lorem`.

"""
from __future__ import annotations

import operator
import random
from collections.abc import Iterable, Mapping, Sequence, Set, Sized, ValuesView
from typing import Any

from lorem._pool import TEXT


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


def _check_pool(pool: Iterable[str]) -> bool:
    """Raise :exc:`ValueError` for a sized ``pool`` holding no words, or a container holding a blank entry.

    A sequence, set, mapping or mapping view can be read again, so it is scanned here. Any other pool, which may
    be read only once, is refused once drawn from, so only a draw reads it (:issue:`206`).

    Returns:
        Whether every entry is known to be a word, so the first draw need not scan the pool again.

    """
    # NOTE: not `not pool`, which calls a pool's __bool__ before its __len__.
    if isinstance(pool, Sized) and not len(pool):  # pylint: disable=use-implicit-booleaness-not-len
        raise ValueError('pool must hold at least one word')
    # NOTE: the default pool holds only words, so it is not rescanned on every call.
    if pool is TEXT:
        return True
    if isinstance(pool, (Sequence, Set, Mapping, ValuesView)):
        _check_words(pool)
        return True
    return False


def _check_words(words: Iterable[str]) -> None:
    """Raise :exc:`ValueError` for a blank entry of ``words``, empty or whitespace only (:issue:`238`).

    An entry that is not a :obj:`str` is left as given, for ``func`` to make a word of. ``words`` is read a second
    time where an entry is not a word, so it is a container or a list.

    """
    try:
        if all(map(str.strip, words)):  # NOTE: every entry a str holding a word, the common case, read at C speed.
            return
    except TypeError:  # NOTE: an entry that is not a str, which the loop below leaves as given.
        pass
    for word in words:
        if isinstance(word, str) and not word.strip():
            raise ValueError(f'pool must hold only words, not {word!r}')


def _refuse_str(pool: Iterable[str]) -> None:
    """Raise :exc:`TypeError` for a :obj:`str` ``pool``, whose letters would be drawn as words (:issue:`207`)."""
    if isinstance(pool, str):
        raise TypeError('pool must be an iterable of words, not a str')


def _check_range(name: str, value: Any, least: int = 1) -> None:
    """Raise :exc:`ValueError` for a pair of integers with a low bound below ``least``.

    Such a ``word_range`` could draw an empty clause, and a ``comma`` a negative count (:issue:`237`). Anything else
    goes to :func:`random.randint` as given, so a range that raises there raises on the draw, and an iterator is not
    consumed (:issue:`206`).

    """
    if not isinstance(value, Sequence):
        return
    try:
        low, _ = map(operator.index, value)
    except (TypeError, ValueError):
        return
    if low < least:
        raise ValueError(f"{name}'s low bound must be at least {least}, not {low!r}")
