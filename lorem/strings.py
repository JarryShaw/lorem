"""Strings
=============

:mod:`lorem.strings` contains the functions returning random text as one string:
:func:`~lorem.strings.get_word`, :func:`~lorem.strings.get_sentence` and :func:`~lorem.strings.get_paragraph`,
which :mod:`lorem` re-exports.

.. versionadded:: 2.0.0

   :func:`~lorem.strings.get_word`, :func:`~lorem.strings.get_sentence` and :func:`~lorem.strings.get_paragraph`
   move here from :mod:`lorem` (:issue:`220`).

"""
from __future__ import annotations

import itertools
import os
from collections.abc import Callable, Iterable
from typing import Any

from lorem._checks import _check_range, _count, _draw_count, _refuse_str
from lorem._pool import TEXT as _TEXT
from lorem.iterators import _paragraph, _sentence, _word

__all__ = ['get_word', 'get_sentence', 'get_paragraph']


# pylint: disable-next=dangerous-default-value
def get_word(count: int | tuple[int, int] = 1, *,
             sep: str = ' ',
             func: str | Callable[..., str] | None = None,
             args: tuple[Any, ...] = (), kwargs: dict[str, Any] = {},
             pool: Iterable[str] = _TEXT) -> str:
    """Return random words.

    .. code-block:: python

        >>> random.seed(0)
        >>> get_word(count=3)
        'sed mollit aliquip'
        >>> get_word(count=3, func='capitalize')
        'Occaecat Magna Sed'
        >>> get_word(count=3, func=lambda s: s.upper())
        'IPSUM MOLLIT COMMODO'

    Args:
        count: Number of random words. To generate random number of words, supply a 2-element
            tuple of :obj:`int`, the function will use :func:`random.randint` to choose a
            random integer as the number of random words.
        sep: Separator between each word.
        func: Filter function. It can be a function name of :obj:`str`, or a customised
            function that takes the original :obj:`str` and returns the modified :obj:`str`.
        args: Additional positional arguments for ``func``.
        kwargs: Additional keyword arguments for ``func``.
        pool: List of words to be used as random word pool, none of them empty or whitespace only.

    Returns:
        Random words.

    Raises:
        TypeError: If ``count`` is neither an integer nor a 2-element tuple, or ``pool`` is a :obj:`str`. A
            tuple's bounds go to :func:`random.randint` as given, so one that is not an integer raises its
            :exc:`TypeError` or :exc:`ValueError` by Python version; before 3.12, an integral float such as
            ``2.0`` draws.
        ValueError: If ``count`` is, or draws, a number below zero, or one above zero and ``pool`` holds
            no words or an empty or whitespace-only entry, or ``count`` is a tuple whose high bound is below its
            low one.

    .. versionadded:: 1.0.0

    .. versionchanged:: 1.1.0

       A ``func`` naming no :class:`str` method raises :exc:`AttributeError`, where it
       raised :exc:`TypeError`.

    .. versionchanged:: 1.2.0

       Takes ``pool``, as its first parameter.

    .. versionchanged:: 1.3.0

       Takes ``pool`` as its last parameter.

    .. versionchanged:: 1.4.0

       Raises :exc:`TypeError` for any ``count`` that is not an integer or a tuple, where a float,
       string or list raised :exc:`ValueError` from :func:`itertools.islice`, and :exc:`ValueError`
       for an empty ``pool``, not :exc:`RuntimeError`.

    .. versionchanged:: 2.0.0

       Takes ``sep``, ``func``, ``args``, ``kwargs`` and ``pool`` as keyword-only parameters, so passing one by
       position raises :exc:`TypeError`.

       Draws a shuffled copy of ``pool`` each pass, where it shuffled ``count`` copies together, or reshuffled
       one copy of an iterator or generator ``pool`` in place, so such a pool's seeded words change from the
       second pass.

       Refuses a :obj:`str` ``pool`` with :exc:`TypeError`, where it drew the string's letters as words.

       Refuses an empty or whitespace-only ``pool`` entry with :exc:`ValueError`, where it drew the entry as a
       word.

    """
    if not isinstance(count, tuple):
        count = _count(count, 0)
    _refuse_str(pool)
    # NOTE: count is drawn after the other checks, so a refused range or str pool leaves random's state alone (#237).
    count = _draw_count(count)
    text = sep.join(itertools.islice(_word(count, func, args, kwargs, pool, immediate=True), count))
    return text


def get_sentence(count: int | tuple[int, int] = 1, *,
                 sep: str = ' ',
                 comma: tuple[int, int] = (0, 2),
                 word_range: tuple[int, int] = (4, 8),
                 pool: Iterable[str] = _TEXT) -> str:
    """Return random sentences.

    .. code-block:: python

        >>> random.seed(0)
        >>> print(get_sentence())
        Sed mollit aliquip velit ipsum.

    Args:
        count: Number of random sentences. To generate random number of sentences, supply a
            2-element tuple of :obj:`int`, the function will use :func:`random.randint` to
            choose a random integer as the number of random sentences.
        sep: Separator between each sentence.
        comma: Random range for the number of commas in a sentence. The function will use
            :func:`random.randint` to choose that number, and place that many commas, each before a
            clause of its own. Its low bound must be at least 0.
        word_range: Random range for number of words in each comma-separated clause of a sentence. The
            function will use :func:`random.randint` to choose a random integer as the number of words. Its
            low bound must be at least 1.
        pool: List of words to be used as random word pool, none of them empty or whitespace only.

    Returns:
        Random sentences.

    Raises:
        TypeError: If ``count`` is neither an integer nor a 2-element tuple, or ``pool`` is a :obj:`str`. A
            tuple's bounds go to :func:`random.randint` as given, so one that is not an integer raises its
            :exc:`TypeError` or :exc:`ValueError` by Python version; before 3.12, an integral float such as
            ``2.0`` draws.
        ValueError: If ``count`` is, or draws, a number below zero, or one above zero and ``pool`` holds
            no words or an empty or whitespace-only entry, or ``count`` is a tuple whose high bound is below its
            low one, or ``comma``'s low bound is below 0, or ``word_range``'s low bound is below 1, or
            ``comma``'s or ``word_range``'s high bound is below its low one, which :func:`random.randint` raises
            when the range is drawn. A range that is not a pair of integers goes to :func:`random.randint` as
            given, so before 3.12 an integral float low bound raises no :exc:`ValueError` however low, as in
            ``comma=(-1.0, 2)`` or ``word_range=(0.0, 3)``, and such a ``word_range`` can leave a clause empty.

    .. versionadded:: 1.0.0

    .. versionchanged:: 1.2.0

       Takes ``pool``, as its first parameter. Draws its words from ``count`` copies of
       ``pool``, where it drew them from ``count`` times as many copies as a ``word_range``
       draw, so a sentence with the defaults no longer repeats a word.

    .. versionchanged:: 1.3.0

       Takes ``pool`` as a keyword-only parameter, after the others.

    .. versionchanged:: 1.4.0

       Raises :exc:`TypeError` for any ``count`` that is not an integer or a tuple, where a float,
       string or list raised :exc:`ValueError` from :func:`itertools.islice`, and :exc:`ValueError`
       for an empty ``pool``, not :exc:`RuntimeError`.

    .. versionchanged:: 2.0.0

       Takes ``sep``, ``comma`` and ``word_range`` as keyword-only parameters, so passing one by position raises
       :exc:`TypeError`.

       Draws a shuffled copy of ``pool`` each pass, where it shuffled ``count`` copies together, or reshuffled
       one copy of an iterator or generator ``pool`` in place, so such a pool's seeded words change from the
       second pass. Places exactly the number of commas ``comma`` draws, where each went in with even odds until
       one did not, and raises :exc:`ValueError` for a ``comma`` of two integers whose low bound is below 0, where a
       draw below 0 placed none, and for a ``word_range`` of two integers whose low bound is below 1, where it
       warned.

       Refuses a :obj:`str` ``pool`` with :exc:`TypeError`, where it drew the string's letters as words.

       Refuses an empty or whitespace-only ``pool`` entry with :exc:`ValueError`, where it drew the entry as a
       word.

       Capitalises only the first letter of a sentence, so ``iPhone`` starts one as ``IPhone``, where
       :meth:`str.capitalize` gave ``Iphone``.

    """
    if not isinstance(count, tuple):
        count = _count(count, 0)
    _check_range('comma', comma, 0)
    _check_range('word_range', word_range)
    _refuse_str(pool)
    # NOTE: count is drawn after the other checks, so a refused range or str pool leaves random's state alone (#237).
    count = _draw_count(count)
    if count:
        text = sep.join(itertools.islice(_sentence(comma, word_range, pool, immediate=True), count))
    else:
        text = sep.join(())
    return text


def get_paragraph(count: int | tuple[int, int] = 1, *,
                  sep: str = os.linesep,
                  comma: tuple[int, int] = (0, 2),
                  word_range: tuple[int, int] = (4, 8),
                  sentence_range: tuple[int, int] = (5, 10),
                  pool: Iterable[str] = _TEXT) -> str:
    r"""Return random paragraphs.

    .. code-block:: python

        >>> random.seed(0)
        >>> print(get_paragraph())
        Sed mollit aliquip velit ipsum. Ullamco excepteur anim cillum nostrud proident exercitation. Est
        fugiat occaecat cupidatat, tempor ad veniam adipiscing non minim do dolor. Duis voluptate elit
        laboris consequat officia culpa. Labore reprehenderit enim amet nisi quis, consectetur lorem irure
        ut magna aute, nulla ea commodo sit. Deserunt laborum esse id eiusmod qui eu in, incididunt dolore
        aliqua ex sunt pariatur et sint. Esse est ipsum fugiat. Reprehenderit cillum nulla adipiscing nisi,
        ad eiusmod mollit irure incididunt, proident minim aliquip consequat. Ullamco nostrud qui in do
        tempor ex voluptate, officia enim sit aute excepteur pariatur duis eu, sed non consectetur commodo
        sint amet id dolore.

    Args:
        count: Number of random paragraphs. To generate random number of paragraphs, supply a
            2-element tuple of :obj:`int`, the function will use :func:`random.randint` to choose
            a random integer as the number of random paragraphs.
        sep: Separator between each paragraph. The default value is OS-dependent as :data:`os.linesep`
            (``\r\n`` on Windows, ``\n`` on POSIX).
        comma: Random range for the number of commas in a sentence. The function will use
            :func:`random.randint` to choose that number, and place that many commas, each before a
            clause of its own. Its low bound must be at least 0.
        word_range: Random range for number of words in each comma-separated clause of a sentence. The
            function will use :func:`random.randint` to choose a random integer as the number of words. Its
            low bound must be at least 1.
        sentence_range: Random range for number of sentences in each paragraph. The function will use
            :func:`random.randint` to choose a random integer as the number of sentences. Its low bound
            must be at least 1.
        pool: List of words to be used as random word pool, none of them empty or whitespace only.

    Returns:
        Random paragraphs.

    Raises:
        TypeError: If ``count`` is neither an integer nor a 2-element tuple, or ``pool`` is a :obj:`str`. A
            tuple's bounds go to :func:`random.randint` as given, so one that is not an integer raises its
            :exc:`TypeError` or :exc:`ValueError` by Python version; before 3.12, an integral float such as
            ``2.0`` draws.
        ValueError: If ``count`` is, or draws, a number below zero, or one above zero and ``pool`` holds
            no words or an empty or whitespace-only entry, or ``count`` is a tuple whose high bound is below its
            low one, or ``comma``'s low bound is below 0, or ``word_range``'s or ``sentence_range``'s low bound
            is below 1, or ``comma``'s, ``word_range``'s or ``sentence_range``'s high bound is below its low one,
            which :func:`random.randint` raises when the range is drawn. A range that is not a pair of integers
            goes to :func:`random.randint` as given, so before 3.12 an integral float low bound raises no
            :exc:`ValueError` however low, as in ``comma=(-1.0, 2)``, ``word_range=(0.0, 3)`` or
            ``sentence_range=(0.0, 3)``, and such a ``word_range`` can leave a clause empty.

    .. versionadded:: 1.0.0

    .. versionchanged:: 1.2.0

       Takes ``pool``, as its first parameter.

    .. versionchanged:: 1.3.0

       Takes ``pool`` as a keyword-only parameter, after the others.

    .. versionchanged:: 1.4.0

       Raises :exc:`TypeError` for any ``count`` that is not an integer or a tuple, where a float,
       string or list raised :exc:`ValueError` from :func:`itertools.islice`, and :exc:`ValueError`
       for an empty ``pool``, not :exc:`RuntimeError`. A ``word_range`` or ``sentence_range`` that draws
       a number that leaves no words (zero, or one negative) raises :exc:`ValueError`, not
       :exc:`RuntimeError`.

    .. versionchanged:: 2.0.0

       Takes ``sep``, ``comma``, ``word_range`` and ``sentence_range`` as keyword-only parameters, so passing
       one by position raises :exc:`TypeError`.

       Draws a shuffled copy of ``pool`` each pass, where it first drew a size and shuffled that many copies
       together, or reshuffled an iterator or generator ``pool`` in place, so seeded words change from the
       start. Places exactly the number of commas ``comma`` draws, where each went in with even odds until one
       did not, and raises :exc:`ValueError` for a ``comma`` of two integers whose low bound is below 0, where a
       draw below 0 placed none, and for a ``word_range`` or ``sentence_range`` of two integers whose low bound is
       below 1, where it warned.

       Refuses a :obj:`str` ``pool`` with :exc:`TypeError`, where it drew the string's letters as words.

       Refuses an empty or whitespace-only ``pool`` entry with :exc:`ValueError`, where it drew the entry as a
       word.

       Capitalises only the first letter of a sentence, so ``iPhone`` starts one as ``IPhone``, where
       :meth:`str.capitalize` gave ``Iphone``.

    """
    if not isinstance(count, tuple):
        count = _count(count, 0)
    _check_range('comma', comma, 0)
    _check_range('word_range', word_range)
    _check_range('sentence_range', sentence_range)
    _refuse_str(pool)
    # NOTE: count is drawn after the other checks, so a refused range or str pool leaves random's state alone (#237).
    count = _draw_count(count)
    if count:
        text = sep.join(itertools.islice(_paragraph(comma, word_range, sentence_range, pool, immediate=True), count))
    else:
        text = sep.join(())
    return text
