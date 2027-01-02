"""Iterators
===============

:mod:`lorem.iterators` contains the functions yielding random text without end:
:func:`~lorem.iterators.word`, :func:`~lorem.iterators.sentence` and :func:`~lorem.iterators.paragraph`, which
:mod:`lorem` re-exports.

.. versionadded:: 2.0.0

   :func:`~lorem.iterators.word`, :func:`~lorem.iterators.sentence` and :func:`~lorem.iterators.paragraph` move
   here from :mod:`lorem` (:issue:`220`).

"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from typing import Any

from lorem._checks import _check_pool, _check_range, _count, _refuse_str
from lorem._pool import TEXT as _TEXT
from lorem.generator import LoremGenerator

__all__ = ['word', 'sentence', 'paragraph']


# pylint: disable-next=dangerous-default-value
def word(count: int | None = None, *, func: str | Callable[..., str] | None = None,
         args: tuple[Any, ...] = (), kwargs: dict[str, Any] = {},
         pool: Iterable[str] = _TEXT) -> Iterator[str]:
    """Iterate over random words indefinitely, drawing a fresh one on every :func:`next`.

    .. code-block:: python

        >>> random.seed(0)
        >>> list(itertools.islice(word(), 6))
        ['sed', 'mollit', 'aliquip', 'velit', 'ipsum', 'ullamco']
        >>> list(itertools.islice(word(func='capitalize'), 3))
        ['Occaecat', 'Magna', 'Sed']
        >>> list(itertools.islice(word(func=lambda s: s.upper()), 3))
        ['IPSUM', 'MOLLIT', 'COMMODO']

    Args:
        count: :obj:`None`, or an integer, which draws the same; zero or below yields nothing.
        func: Filter function. It can be an attribute name of :obj:`str`, or a customised
            function that takes the original :obj:`str` and returns the modified :obj:`str`.
        args: Additional positional arguments for ``func``.
        kwargs: Additional keyword arguments for ``func``.
        pool: List of words to be used as random word pool, none of them empty or whitespace only.

    Returns:
        Indefinite random words generator.

    Raises:
        TypeError: If ``count`` is neither an integer nor :obj:`None`, or ``pool`` is a :obj:`str`.
        ValueError: If ``count`` is above zero or :obj:`None`, and ``pool`` holds no words or an empty or
            whitespace-only entry.

    .. versionadded:: 1.0.0

    .. versionchanged:: 1.1.0

       Yields without end, repeating its ``count`` words in order, where it stopped
       after them. A ``func`` naming no :class:`str` method raises
       :exc:`AttributeError`, where it raised :exc:`TypeError`.

    .. versionchanged:: 1.2.0

       Takes ``pool``, as its first parameter.

    .. versionchanged:: 1.3.0

       Takes ``pool`` as a keyword-only parameter, after the others.

    .. versionchanged:: 1.4.0

       Raises on the call for a ``count`` other than :obj:`None` or an integer, or for an empty ``pool`` unless
       ``count`` is zero or less (on iteration for an empty unsized one), where iterating raised
       :exc:`TypeError` or :exc:`RuntimeError`.

       Takes ``count=None``, to draw a fresh word on every :func:`next`.

    .. versionchanged:: 2.0.0

       Takes ``func``, ``args`` and ``kwargs`` as keyword-only parameters, so passing one by position raises
       :exc:`TypeError`.

       Draws a fresh word on every :func:`next`, from a fresh shuffled copy of ``pool`` each pass, so
       ``count=None``'s seeded words change from the second pass even under one seed, and ``count`` defaults to
       :obj:`None`, where an integer ``count`` repeated its words.

       Refuses a :obj:`str` ``pool`` with :exc:`TypeError`, where it drew the string's letters as words.

       Refuses an empty or whitespace-only ``pool`` entry with :exc:`ValueError`, on the call for a sequence,
       set, mapping or mapping view (on iteration for any other iterable), where it drew the entry as a word.

    """
    if count is not None:
        count = _count(count)
    _refuse_str(pool)
    words = _word(count, func, args, kwargs, pool)
    return words


def _word(count: int | None, func: str | Callable[..., str] | None, args: tuple[Any, ...],
          kwargs: dict[str, Any], pool: Iterable[str], *, immediate: bool = False) -> Iterator[str]:
    """Return :func:`word`'s generator for a checked ``count``, raising for an empty ``pool`` or a blank entry.

    Its first draw skips the scan the call made only where ``immediate``, the caller drawing at once: a first
    :func:`next` may come after the pool has changed (:issue:`238`).

    """
    checked = False
    if count is None or count > 0:
        checked = _check_pool(pool)

    def generate() -> Iterator[str]:
        if count is not None and count <= 0:
            return
        generator = _generator(pool, checked and immediate)
        while True:
            yield generator.gen_word(func=func, args=args, kwargs=kwargs)
    return generate()


def _generator(pool: Iterable[str], checked: bool) -> LoremGenerator:
    """Return a :class:`~lorem.generator.LoremGenerator` of ``pool``, skipping its scan where ``checked``.

    Its name is looked up here, as each function first draws, so patching ``lorem.iterators.LoremGenerator`` reaches
    every function (:issue:`220`, :issue:`238`).

    """
    generator = LoremGenerator(pool=pool)
    if checked:  # NOTE: not assigned otherwise, so the default pool is never scanned.
        generator._checked = True  # pylint: disable=protected-access
    return generator


def sentence(count: int | None = None, *, comma: tuple[int, int] = (0, 2),
             word_range: tuple[int, int] = (4, 8),
             pool: Iterable[str] = _TEXT) -> Iterator[str]:
    """Iterate over random sentences indefinitely, drawing a fresh one on every :func:`next`.

    .. code-block:: python

        >>> random.seed(0)
        >>> list(itertools.islice(sentence(), 1))
        ['Sed mollit aliquip velit ipsum.']

    Args:
        count: :obj:`None`, or an integer of one or more, which draws the same.
        comma: Random range for the number of commas in a sentence. The function will use
            :func:`random.randint` to choose that number, and place that many commas, each before a
            clause of its own. Its low bound must be at least 0.
        word_range: Random range for number of words in each comma-separated clause of a sentence. The
            function will use :func:`random.randint` to choose a random integer as the number of words. Its
            low bound must be at least 1.
        pool: List of words to be used as random word pool, none of them empty or whitespace only.

    Returns:
        Indefinite random sentence generator.

    Raises:
        TypeError: If ``count`` is neither an integer nor :obj:`None`, or ``pool`` is a :obj:`str`.
        ValueError: If ``count`` is below one, ``comma``'s low bound is below 0, ``word_range``'s low bound is
            below 1, or ``pool`` holds no words or an empty or whitespace-only entry, or ``comma``'s or
            ``word_range``'s high bound is below its low one, which :func:`random.randint` raises when the range is
            drawn, on :func:`next`. A range that is not a pair of integers goes to :func:`random.randint` as given,
            so before 3.12 an integral float low bound raises no :exc:`ValueError` however low, as in
            ``comma=(-1.0, 2)`` or ``word_range=(0.0, 3)``, and such a ``word_range`` can leave a clause empty.

    .. versionadded:: 1.0.0

    .. versionchanged:: 1.1.0

       Yields without end, repeating its ``count`` sentences in order, where it
       stopped after them.

    .. versionchanged:: 1.2.0

       Takes ``pool``, as its first parameter, and shuffles its ``count`` sentences
       again on each pass after the first. Draws its words from ``count`` copies of
       ``pool``, where it drew them from ``count`` times as many copies as a
       ``word_range`` draw, so a sentence with the defaults no longer repeats a word.

    .. versionchanged:: 1.3.0

       Takes ``pool`` as a keyword-only parameter, after the others.

    .. versionchanged:: 1.4.0

       Raises on the call for a ``count`` other than :obj:`None` or an integer of one or more, or an empty
       ``pool`` (on iteration for an empty unsized one), where iterating hung or raised :exc:`TypeError` or
       :exc:`RuntimeError`.

       Takes ``count=None``, to draw a fresh sentence on every :func:`next`.

    .. versionchanged:: 2.0.0

       Takes ``comma`` and ``word_range`` as keyword-only parameters, so passing one by position raises
       :exc:`TypeError`.

       Draws a fresh sentence on every :func:`next`, from a fresh shuffled copy of ``pool`` each pass, so
       ``count=None``'s seeded words change from the second pass even under one seed, and ``count`` defaults to
       :obj:`None`, where an integer ``count`` repeated its sentences. Places exactly the number of commas
       ``comma`` draws, where each went in with even odds until one did not, and raises :exc:`ValueError` for a
       ``comma`` of two integers whose low bound is below 0, where a draw below 0 placed none, and for a
       ``word_range`` of two integers whose low bound is below 1, where it warned.

       Refuses a :obj:`str` ``pool`` with :exc:`TypeError`, where it drew the string's letters as words.

       Refuses an empty or whitespace-only ``pool`` entry with :exc:`ValueError`, on the call for a sequence,
       set, mapping or mapping view (on iteration for any other iterable), where it drew the entry as a word.

       Capitalises only the first letter of a sentence, so ``iPhone`` starts one as ``IPhone``, where
       :meth:`str.capitalize` gave ``Iphone``.

    """
    if count is not None:
        count = _count(count, 1)
    _check_range('comma', comma, 0)
    _check_range('word_range', word_range)
    _refuse_str(pool)
    sentences = _sentence(comma, word_range, pool)
    return sentences


def _sentence(comma: tuple[int, int], word_range: tuple[int, int], pool: Iterable[str], *,
              immediate: bool = False) -> Iterator[str]:
    """As :func:`_word`, for :func:`sentence`."""
    checked = _check_pool(pool)

    def generate() -> Iterator[str]:
        generator = _generator(pool, checked and immediate)
        while True:
            yield generator.gen_sentence(comma=comma, word_range=word_range)
    return generate()


def paragraph(count: int | None = None, *, comma: tuple[int, int] = (0, 2),
              word_range: tuple[int, int] = (4, 8),
              sentence_range: tuple[int, int] = (5, 10),
              pool: Iterable[str] = _TEXT) -> Iterator[str]:
    """Iterate over random paragraphs indefinitely, drawing a fresh one on every :func:`next`.

    .. code-block:: python

        >>> random.seed(0)
        >>> print(next(paragraph()))
        Sed mollit aliquip velit ipsum. Ullamco excepteur anim cillum nostrud proident exercitation. Est
        fugiat occaecat cupidatat, tempor ad veniam adipiscing non minim do dolor. Duis voluptate elit
        laboris consequat officia culpa. Labore reprehenderit enim amet nisi quis, consectetur lorem irure
        ut magna aute, nulla ea commodo sit. Deserunt laborum esse id eiusmod qui eu in, incididunt dolore
        aliqua ex sunt pariatur et sint. Esse est ipsum fugiat. Reprehenderit cillum nulla adipiscing nisi,
        ad eiusmod mollit irure incididunt, proident minim aliquip consequat. Ullamco nostrud qui in do
        tempor ex voluptate, officia enim sit aute excepteur pariatur duis eu, sed non consectetur commodo
        sint amet id dolore.

    Args:
        count: :obj:`None`, or an integer of one or more, which draws the same.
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
        Indefinite random paragraph generator.

    Raises:
        TypeError: If ``count`` is neither an integer nor :obj:`None`, or ``pool`` is a :obj:`str`.
        ValueError: If ``count`` is below one, ``comma``'s low bound is below 0, ``word_range``'s or
            ``sentence_range``'s low bound is below 1, or ``pool`` holds no words or an empty or whitespace-only
            entry, or ``comma``'s, ``word_range``'s or ``sentence_range``'s high bound is below its low one, which
            :func:`random.randint` raises when the range is drawn, on :func:`next`. A range that is not a pair of
            integers goes to :func:`random.randint` as given, so before 3.12 an integral float low bound raises no
            :exc:`ValueError` however low, as in ``comma=(-1.0, 2)``, ``word_range=(0.0, 3)`` or
            ``sentence_range=(0.0, 3)``, and such a ``word_range`` can leave a clause empty.

    .. versionadded:: 1.0.0

    .. versionchanged:: 1.1.0

       Yields without end, repeating its ``count`` paragraphs in order, where it
       stopped after them.

    .. versionchanged:: 1.2.0

       Takes ``pool``, as its first parameter, and shuffles its ``count`` paragraphs
       again on each pass after the first.

    .. versionchanged:: 1.3.0

       Takes ``pool`` as a keyword-only parameter, after the others.

    .. versionchanged:: 1.4.0

       Raises on the call for a ``count`` other than :obj:`None` or an integer of one or more, or an empty
       ``pool`` (on iteration for an empty unsized one), where iterating hung or raised :exc:`TypeError` or
       :exc:`RuntimeError`. A ``word_range`` or ``sentence_range`` that draws a number that leaves no words
       (zero, or one negative) raises :exc:`ValueError`, not :exc:`RuntimeError`.

       Takes ``count=None``, to draw a fresh paragraph on every :func:`next`.

    .. versionchanged:: 2.0.0

       Takes ``comma``, ``word_range`` and ``sentence_range`` as keyword-only parameters, so passing one by
       position raises :exc:`TypeError`.

       Draws a fresh paragraph on every :func:`next`, from a fresh shuffled copy of ``pool`` each pass, so
       ``count=None``'s seeded words change from the second pass even under one seed, and ``count`` defaults to
       :obj:`None`, where an integer ``count`` repeated its paragraphs. Places exactly the number of commas
       ``comma`` draws, where each went in with even odds until one did not, and raises :exc:`ValueError` for a
       ``comma`` of two integers whose low bound is below 0, where a draw below 0 placed none, and for a
       ``word_range`` or ``sentence_range`` of two integers whose low bound is below 1, where it warned.

       Refuses a :obj:`str` ``pool`` with :exc:`TypeError`, where it drew the string's letters as words.

       Refuses an empty or whitespace-only ``pool`` entry with :exc:`ValueError`, on the call for a sequence,
       set, mapping or mapping view (on iteration for any other iterable), where it drew the entry as a word.

       Capitalises only the first letter of a sentence, so ``iPhone`` starts one as ``IPhone``, where
       :meth:`str.capitalize` gave ``Iphone``.

    """
    if count is not None:
        count = _count(count, 1)
    _check_range('comma', comma, 0)
    _check_range('word_range', word_range)
    _check_range('sentence_range', sentence_range)
    _refuse_str(pool)
    paragraphs = _paragraph(comma, word_range, sentence_range, pool)
    return paragraphs


def _paragraph(comma: tuple[int, int], word_range: tuple[int, int], sentence_range: tuple[int, int],
               pool: Iterable[str], *, immediate: bool = False) -> Iterator[str]:
    """As :func:`_word`, for :func:`paragraph`."""
    checked = _check_pool(pool)

    def generate() -> Iterator[str]:
        generator = _generator(pool, checked and immediate)
        while True:
            yield generator.gen_paragraph(comma=comma, word_range=word_range, sentence_range=sentence_range)
    return generate()
