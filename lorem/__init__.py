# -*- coding: utf-8 -*-
"""lorem ipsum generator

In publishing and graphic design, lorem ipsum is a placeholder text commonly
used to demonstrate the visual form of a document or a typeface without
relying on meaningful content.

The :mod:`lorem` module provides a generic access to generating the lorem ipsum
text from its very original text::

    Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod
    tempor incididunt ut labore et dolore magna aliqua. Ut enim ad minim
    veniam, quis nostrud exercitation ullamco laboris nisi ut aliquip ex ea
    commodo consequat. Duis aute irure dolor in reprehenderit in voluptate velit
    esse cillum dolore eu fugiat nulla pariatur. Excepteur sint occaecat
    cupidatat non proident, sunt in culpa qui officia deserunt mollit anim id
    est laborum.

Usage of the :mod:`lorem` module is rather simple. Depending on your needs, the
:mod:`lorem` module provides generation of *words*, *sentences*, and
*paragraphs*.

Get Random Words
----------------

The :mod:`lorem` module provides two different ways for getting random words.

1. :func:`word` -- iterate over random words indefinitely

   .. code-block:: python

      word(count=1, func=None, args=(), kwargs={}, *, pool=_TEXT) -> Iterator[str]

2. :func:`get_word` -- return random words

   .. code-block:: python

      get_word(count=1, sep=' ', func=None, args=(), kwargs={}, pool=_TEXT) -> str

Get Random Sentences
--------------------

The :mod:`lorem` module provides two different ways for getting random sentences.

1. :func:`sentence` -- iterate over random sentences indefinitely

   .. code-block:: python

      sentence(count=1, comma=(0, 2), word_range=(4, 8), *, pool=_TEXT) -> Iterator[str]

2. :func:`get_sentence` -- return random sentences

   .. code-block:: python

      get_sentence(count=1, sep=' ', comma=(0, 2), word_range=(4, 8), *, pool=_TEXT) -> str

Get Random Paragraphs
---------------------

The :mod:`lorem` module provides two different ways for getting random paragraphs.

1. :func:`paragraph` -- iterate over random paragraphs indefinitely

   .. code-block:: python

      paragraph(count=1, comma=(0, 2), word_range=(4, 8), sentence_range=(5, 10), *,
                pool=_TEXT) -> Iterator[str]

2. :func:`get_paragraph` -- return random paragraphs

   .. code-block:: python

      get_paragraph(count=1, sep=os.linesep, comma=(0, 2), word_range=(4, 8), sentence_range=(5, 10), *,
                    pool=_TEXT) -> str

"""
import functools
import inspect
import itertools
import operator
import os
import random
import warnings
from collections.abc import Sized
from typing import (Any, Callable, Dict, Iterable, Iterator, List, Optional, Tuple, TypeVar, Union,
                    cast)

__all__ = [
    'LoremGenerator',
    'word', 'sentence', 'paragraph',
    'get_word', 'get_sentence', 'get_paragraph',
]

# version string
__version__ = '1.3.0.post3'

#: The original lorem ipsum text pool.
_TEXT = ('ad', 'adipiscing', 'aliqua', 'aliquip', 'amet', 'anim', 'aute', 'cillum', 'commodo',
         'consectetur', 'consequat', 'culpa', 'cupidatat', 'deserunt', 'do', 'dolor', 'dolore',
         'duis', 'ea', 'eiusmod', 'elit', 'enim', 'esse', 'est', 'et', 'eu', 'ex', 'excepteur',
         'exercitation', 'fugiat', 'id', 'in', 'incididunt', 'ipsum', 'irure', 'labore', 'laboris',
         'laborum', 'lorem', 'magna', 'minim', 'mollit', 'nisi', 'non', 'nostrud', 'nulla',
         'occaecat', 'officia', 'pariatur', 'proident', 'qui', 'quis', 'reprehenderit', 'sed',
         'sint', 'sit', 'sunt', 'tempor', 'ullamco', 'ut', 'velit', 'veniam', 'voluptate')

#: A function or method :func:`_deprecate_positional` wraps.
_F = TypeVar('_F', bound=Callable[..., Any])


def _random_cycle(iterable: Iterable[Any]) -> Iterator[Any]:
    """Randomly cycle the given iterable.

    Args:
        iterable: Iterable to be cycled.

    Returns:
        Randomly cycled iterable.

    """
    pool = []  # type: List[Any]
    for item in iterable:
        yield item
        pool.append(item)
    random.shuffle(pool)

    while True:
        # NOTE: not `yield from`, which hands send() to the list iterator, which has none.
        for item in pool:  # pylint: disable=use-yield-from
            yield item
        random.shuffle(pool)


def _count(count: Any, least: Optional[int] = None) -> int:
    """Return ``count`` as an :obj:`int`: :exc:`TypeError` unless an integer, :exc:`ValueError` if below ``least``."""
    try:
        value = operator.index(count)
    except TypeError:
        raise TypeError('count must be an integer, not {!r}'.format(count)) from None
    if least is not None and value < least:
        raise ValueError('count must be at least {}, not {!r}'.format(least, count))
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


def _deprecate_positional(keep: int = 1) -> Callable[[_F], _F]:
    """Warn with :exc:`DeprecationWarning` when a call passes a parameter after the first ``keep`` by position.

    ``keep`` counts ``self`` and the primary input. The wrapper keeps the function's signature, for
    :func:`inspect.signature` through ``__wrapped__`` and for a type checker through ``_F``, so the deprecation is
    runtime-only (:issue:`179`). The warning is attributed to the caller, so it names the line to change, and only
    a call that binds warns, so one raising :exc:`TypeError` raises it alone, even under ``-W error``.

    """
    def decorate(func: _F) -> _F:
        signature = inspect.signature(func)
        params = list(signature.parameters)
        name = '{}.{}()'.format(func.__module__, func.__qualname__.replace('.__init__', ''))

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            names = params[keep:len(args)]
            if names:
                try:
                    signature.bind(*args, **kwargs)
                except TypeError:
                    pass  # func raises it, unwarned
                else:
                    warnings.warn('passing {} to {} by position is deprecated; lorem 1.5.0 makes {} keyword-only'
                                  .format(', '.join(map(repr, names)), name, 'it' if len(names) == 1 else 'them'),
                                  DeprecationWarning, stacklevel=2)
            return func(*args, **kwargs)
        return cast(_F, wrapper)
    return decorate


class LoremGenerator:
    """Generate random words.

    Args:
        pool: List of words to be used as random word pool.
        dupe: Duplication to generate the word pool.

    .. versionadded:: 1.2.0

    .. deprecated:: 1.4.0

       Passing ``dupe`` by position emits a :exc:`DeprecationWarning`; 1.5.0 makes it keyword-only.

    """

    @property
    def pool(self) -> Iterator[str]:
        """Return the current random word pool."""
        return self._pool

    @_deprecate_positional(keep=2)
    def __init__(self, pool: Iterable[str] = _TEXT, dupe: int = 1) -> None:
        self._text = pool
        self._pool = self._gen_pool(dupe)

    def _gen_pool(self, dupe: int = 1) -> Iterator[str]:
        """Generate word pool.

        Args:
            dupe: Duplication to generate the word pool.

        Returns:
            An infinite loop word pool.

        """
        pool = []  # type: List[str]
        for _ in range(dupe):
            pool.extend(self._text)
        random.shuffle(pool)

        while pool:  # pragma: no cover
            # NOTE: not `yield from`, which hands send() to the list iterator, which has none.
            for text in pool:  # pylint: disable=use-yield-from
                yield text
            random.shuffle(pool)

    @_deprecate_positional()
    def gen_word(self,  # pylint: disable=dangerous-default-value
                 func: Optional[Union[str, Callable[..., str]]] = None,
                 args: Tuple[Any, ...] = (), kwargs: Dict[str, Any] = {}) -> str:
        """Generate random word.

        Args:
            func: Filter function. It can be an attribute name of :obj:`str`, or a customised
                function that takes the original :obj:`str` and returns the modified :obj:`str`.
            args:  Additional positional arguments for ``func``.
            kwargs: Additional keyword arguments for ``func``.

        Returns:
            Random word.

        Raises:
            ValueError: If the word pool is empty.

        .. versionchanged:: 1.4.0

           Raises :exc:`ValueError` for an empty word pool, not :exc:`StopIteration`.

        .. deprecated:: 1.4.0

           Passing ``func``, ``args`` or ``kwargs`` by position emits a :exc:`DeprecationWarning`; 1.5.0
           makes them keyword-only.

        """
        try:
            text = next(self.pool)
        except StopIteration:
            raise ValueError('the word pool is empty') from None
        if func is not None:
            if isinstance(func, str):
                text = getattr(text, func)(*args, **kwargs)
            else:
                text = func(text, *args, **kwargs)
        return text

    @_deprecate_positional()
    def gen_sentence(self, comma: Tuple[int, int],
                     word_range: Tuple[int, int]) -> str:
        """Generate random sentence.

        Args:
            comma: Random range for the most commas a sentence takes. The function will use
                :func:`random.randint` to choose that number, then add each comma, and the clause after it,
                with even odds, ending the sentence at the first it does not add.
            word_range: Random range for number of words in each comma-separated clause of a sentence. The
                function will use :func:`random.randint` to choose a random integer as the number of words.

        Returns:
            Random sentence.

        Raises:
            ValueError: If the word pool is empty.

        .. versionchanged:: 1.4.0

           Raises :exc:`ValueError` for an empty word pool, not :exc:`StopIteration`.

        .. deprecated:: 1.4.0

           Passing ``comma`` or ``word_range`` by position emits a :exc:`DeprecationWarning`; 1.5.0 makes
           them keyword-only.

        """
        text = self.gen_word(func='capitalize')
        for _ in range(random.randint(*word_range) - 1):  # nosec: B311 # filler text, not security
            text += ' ' + self.gen_word()

        for _ in range(random.randint(*comma)):  # nosec: B311 # filler text, not security
            include_comma = random.choice([True, False])  # nosec: B311 # filler text, not security
            if include_comma:
                text += ','
                for _ in range(random.randint(*word_range)):  # nosec: B311 # filler text, not security
                    text += ' ' + self.gen_word()
                continue
            break
        return text + '.'

    @_deprecate_positional()
    def gen_paragraph(self, comma: Tuple[int, int],
                      word_range: Tuple[int, int],
                      sentence_range: Tuple[int, int]) -> str:
        """Generate random paragraph.

        Args:
            comma: Random range for the most commas a sentence takes. The function will use
                :func:`random.randint` to choose that number, then add each comma, and the clause after it,
                with even odds, ending the sentence at the first it does not add.
            word_range: Random range for number of words in each comma-separated clause of a sentence. The
                function will use :func:`random.randint` to choose a random integer as the number of words.
            sentence_range: Random range for number of sentences in each paragraph. The function
                will use :func:`random.randint` to choose a random integer as the number of sentences.

        Returns:
            Random paragraph.

        Raises:
            ValueError: If the word pool is empty.

        .. versionchanged:: 1.4.0

           Raises :exc:`ValueError` for an empty word pool, not :exc:`StopIteration`.

        .. deprecated:: 1.4.0

           Passing ``comma``, ``word_range`` or ``sentence_range`` by position emits a
           :exc:`DeprecationWarning`; 1.5.0 makes them keyword-only.

        """
        text = self.gen_sentence(comma=comma, word_range=word_range)
        for _ in range(random.randint(*sentence_range) - 1):  # nosec: B311 # filler text, not security
            text += ' ' + self.gen_sentence(comma=comma, word_range=word_range)
        return text


@_deprecate_positional()
# pylint: disable-next=dangerous-default-value
def word(count: int = 1, func: Optional[Union[str, Callable[..., str]]] = None,
         args: Tuple[Any, ...] = (), kwargs: Dict[str, Any] = {}, *,
         pool: Iterable[str] = _TEXT) -> Iterator[str]:
    """Iterate over ``count`` random words, repeating them in order indefinitely.

    .. code-block:: python

        >>> random.seed(0)
        >>> list(itertools.islice(word(count=3), 6))
        ['minim', 'quis', 'id', 'minim', 'quis', 'id']
        >>> list(itertools.islice(word(count=3, func='capitalize'), 3))
        ['Nisi', 'Nulla', 'Nisi']
        >>> list(itertools.islice(word(count=3, func=lambda s: s.upper()), 3))
        ['TEMPOR', 'CUPIDATAT', 'NULLA']

    Args:
        count: Number of random words generated before they repeat.
        func: Filter function. It can be an attribute name of :obj:`str`, or a customised
            function that takes the original :obj:`str` and returns the modified :obj:`str`.
        args: Additional positional arguments for ``func``.
        kwargs: Additional keyword arguments for ``func``.
        pool: List of words to be used as random word pool.

    Returns:
        Indefinite random words generator.

    Raises:
        TypeError: If ``count`` is not an integer.
        ValueError: If ``count`` is above zero and ``pool`` holds no words.

    .. versionchanged:: 1.1.0

       Yields without end, repeating its ``count`` words in order, where it stopped
       after them. A ``func`` naming no :class:`str` method raises
       :exc:`AttributeError`, where it raised :exc:`TypeError`.

    .. versionchanged:: 1.2.0

       Takes ``pool``, as its first parameter.

    .. versionchanged:: 1.3.0

       Takes ``pool`` as a keyword-only parameter, after the others.

    .. versionchanged:: 1.4.0

       Raises on the call for either (on iteration for an empty unsized ``pool``), where iterating
       raised :exc:`TypeError` or :exc:`RuntimeError`.

    .. deprecated:: 1.4.0

       Passing ``func``, ``args`` or ``kwargs`` by position emits a :exc:`DeprecationWarning`; 1.5.0 makes
       them keyword-only.

    """
    count = _count(count)
    if count > 0:
        _check_pool(pool)

    def generate() -> Iterator[str]:
        lorem = LoremGenerator(pool=pool, dupe=count)
        yield from itertools.cycle(lorem.gen_word(func=func,
                                                  args=args,
                                                  kwargs=kwargs) for _ in range(count))
    return generate()


@_deprecate_positional()
def sentence(count: int = 1, comma: Tuple[int, int] = (0, 2),
             word_range: Tuple[int, int] = (4, 8), *,
             pool: Iterable[str] = _TEXT) -> Iterator[str]:
    """Iterate over ``count`` random sentences, repeating them in random order indefinitely.

    .. code-block:: python

        >>> random.seed(0)
        >>> list(itertools.islice(sentence(), 1))
        ['Sed mollit aliquip velit ipsum.']

    Args:
        count: Number of random sentences generated before they repeat.
        comma: Random range for the most commas a sentence takes. The function will use
            :func:`random.randint` to choose that number, then add each comma, and the clause after it,
            with even odds, ending the sentence at the first it does not add.
        word_range: Random range for number of words in each comma-separated clause of a sentence. The
            function will use :func:`random.randint` to choose a random integer as the number of words.
        pool: List of words to be used as random word pool.

    Returns:
        Indefinite random sentence generator.

    Raises:
        TypeError: If ``count`` is not an integer.
        ValueError: If ``count`` is below one, or ``pool`` holds no words.

    .. versionchanged:: 1.1.0

       Yields without end, repeating its ``count`` sentences in order, where it
       stopped after them.

    .. versionchanged:: 1.2.0

       Takes ``pool``, as its first parameter, and shuffles its ``count`` sentences
       again on each pass after the first.

    .. versionchanged:: 1.3.0

       Takes ``pool`` as a keyword-only parameter, after the others.

    .. versionchanged:: 1.4.0

       Raises on the call for either (on iteration for an empty unsized ``pool``), where iterating
       hung or raised :exc:`TypeError` or :exc:`RuntimeError`.

    .. deprecated:: 1.4.0

       Passing ``comma`` or ``word_range`` by position emits a :exc:`DeprecationWarning`; 1.5.0 makes them
       keyword-only.

    """
    count = _count(count, 1)
    _check_pool(pool)

    def generate() -> Iterator[str]:
        lorem = LoremGenerator(pool=pool, dupe=count)
        yield from _random_cycle(lorem.gen_sentence(comma=comma,
                                                    word_range=word_range) for _ in range(count))
    return generate()


@_deprecate_positional()
def paragraph(count: int = 1, comma: Tuple[int, int] = (0, 2),
              word_range: Tuple[int, int] = (4, 8),
              sentence_range: Tuple[int, int] = (5, 10), *,
              pool: Iterable[str] = _TEXT) -> Iterator[str]:
    """Iterate over ``count`` random paragraphs, repeating them in random order indefinitely.

    .. code-block:: python

        >>> random.seed(0)
        >>> print(next(paragraph()))
        Laborum velit enim fugiat velit magna. Sit nulla aute irure nulla in. Reprehenderit veniam labore
        ullamco elit incididunt duis. Ut ad minim eu labore deserunt reprehenderit enim, culpa ad
        ipsum et voluptate excepteur do cillum. Lorem qui sit id nostrud in dolor, ex labore labore
        cillum. Aute ex quis esse laborum. Irure cillum irure ea, tempor ad consequat mollit enim
        laboris excepteur. Nostrud esse sit quis sunt sunt, est duis aliquip ut fugiat aliquip.

    Args:
        count: Number of random paragraphs generated before they repeat.
        comma: Random range for the most commas a sentence takes. The function will use
            :func:`random.randint` to choose that number, then add each comma, and the clause after it,
            with even odds, ending the sentence at the first it does not add.
        word_range: Random range for number of words in each comma-separated clause of a sentence. The
            function will use :func:`random.randint` to choose a random integer as the number of words.
        sentence_range: Random range for number of sentences in each paragraph. The function
            will use :func:`random.randint` to choose a random integer as the number of sentences.
        pool: List of words to be used as random word pool.

    Returns:
        Indefinite random paragraph generator.

    Raises:
        TypeError: If ``count`` is not an integer.
        ValueError: If ``count`` is below one, or ``pool`` holds no words; on iteration, if
            ``word_range`` or ``sentence_range`` draws a number that leaves no words (zero, or one
            negative).

    .. versionchanged:: 1.1.0

       Yields without end, repeating its ``count`` paragraphs in order, where it
       stopped after them.

    .. versionchanged:: 1.2.0

       Takes ``pool``, as its first parameter, and shuffles its ``count`` paragraphs
       again on each pass after the first.

    .. versionchanged:: 1.3.0

       Takes ``pool`` as a keyword-only parameter, after the others.

    .. versionchanged:: 1.4.0

       Raises on the call for either (on iteration for an empty unsized ``pool``), where iterating
       hung or raised :exc:`TypeError` or :exc:`RuntimeError`. A ``word_range`` or ``sentence_range``
       that draws a number that leaves no words (zero, or one negative) raises :exc:`ValueError`, not
       :exc:`RuntimeError`.

    .. deprecated:: 1.4.0

       Passing ``comma``, ``word_range`` or ``sentence_range`` by position emits a
       :exc:`DeprecationWarning`; 1.5.0 makes them keyword-only.

    """
    count = _count(count, 1)
    _check_pool(pool)

    def generate() -> Iterator[str]:
        words = random.randint(*word_range)  # nosec: B311 # filler text, not security
        sentences = random.randint(*sentence_range)  # nosec: B311 # filler text, not security
        if count * words * sentences <= 0:
            raise ValueError('word_range drew {} and sentence_range drew {}, so the paragraphs have no words '
                             'to draw from'.format(words, sentences))
        lorem = LoremGenerator(pool=pool, dupe=count * words * sentences)
        yield from _random_cycle(lorem.gen_paragraph(comma=comma,
                                                     word_range=word_range,
                                                     sentence_range=sentence_range) for _ in range(count))
    return generate()


@_deprecate_positional()
# pylint: disable-next=dangerous-default-value
def get_word(count: Union[int, Tuple[int, int]] = 1,
             sep: str = ' ',
             func: Optional[Union[str, Callable[..., str]]] = None,
             args: Tuple[Any, ...] = (), kwargs: Dict[str, Any] = {},
             pool: Iterable[str] = _TEXT) -> str:
    """Return random words.

    .. code-block:: python

        >>> random.seed(0)
        >>> get_word(count=3)
        'minim quis id'
        >>> get_word(count=3, func='capitalize')
        'Nisi Nulla Nisi'
        >>> get_word(count=3, func=lambda s: s.upper())
        'TEMPOR CUPIDATAT NULLA'

    Args:
        count: Number of random words. To generate random number of words, supply a 2-element
            tuple of :obj:`int`, the function will use :func:`random.randint` to choose a
            random integer as the number of random words.
        sep: Separator between each word.
        func: Filter function. It can be a function name of :obj:`str`, or a customised
            function that takes the original :obj:`str` and returns the modified :obj:`str`.
        args: Additional positional arguments for ``func``.
        kwargs: Additional keyword arguments for ``func``.
        pool: List of words to be used as random word pool.

    Returns:
        Random words.

    Raises:
        TypeError: If ``count`` is neither an integer nor a 2-element tuple. A bound that is not an
            integer raises as :func:`random.randint` does, which varies by Python version.
        ValueError: If ``count`` is, or draws, a number below zero, or ``pool`` holds no words.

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

    .. deprecated:: 1.4.0

       Passing ``sep``, ``func``, ``args``, ``kwargs`` or ``pool`` by position emits a
       :exc:`DeprecationWarning`; 1.5.0 makes them keyword-only.

    """
    count = _draw_count(count)
    return sep.join(itertools.islice(word(count=count, func=func, args=args, kwargs=kwargs, pool=pool), count))


@_deprecate_positional()
def get_sentence(count: Union[int, Tuple[int, int]] = 1,
                 sep: str = ' ',
                 comma: Tuple[int, int] = (0, 2),
                 word_range: Tuple[int, int] = (4, 8), *,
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
        comma: Random range for the most commas a sentence takes. The function will use
            :func:`random.randint` to choose that number, then add each comma, and the clause after it,
            with even odds, ending the sentence at the first it does not add.
        word_range: Random range for number of words in each comma-separated clause of a sentence. The
            function will use :func:`random.randint` to choose a random integer as the number of words.
        pool: List of words to be used as random word pool.

    Returns:
        Random sentences.

    Raises:
        TypeError: If ``count`` is neither an integer nor a 2-element tuple. A bound that is not an
            integer raises as :func:`random.randint` does, which varies by Python version.
        ValueError: If ``count`` is, or draws, a number below zero, or ``pool`` holds no words.

    .. versionchanged:: 1.2.0

       Takes ``pool``, as its first parameter.

    .. versionchanged:: 1.3.0

       Takes ``pool`` as a keyword-only parameter, after the others.

    .. versionchanged:: 1.4.0

       Raises :exc:`TypeError` for any ``count`` that is not an integer or a tuple, where a float,
       string or list raised :exc:`ValueError` from :func:`itertools.islice`, and :exc:`ValueError`
       for an empty ``pool``, not :exc:`RuntimeError`.

    .. deprecated:: 1.4.0

       Passing ``sep``, ``comma`` or ``word_range`` by position emits a :exc:`DeprecationWarning`; 1.5.0
       makes them keyword-only.

    """
    count = _draw_count(count)
    if not count:
        return sep.join(())
    return sep.join(itertools.islice(sentence(count=count, comma=comma, word_range=word_range, pool=pool), count))


@_deprecate_positional()
def get_paragraph(count: Union[int, Tuple[int, int]] = 1,
                  sep: str = os.linesep,
                  comma: Tuple[int, int] = (0, 2),
                  word_range: Tuple[int, int] = (4, 8),
                  sentence_range: Tuple[int, int] = (5, 10), *,
                  pool: Iterable[str] = _TEXT) -> str:
    r"""Return random paragraphs.

    .. code-block:: python

        >>> random.seed(0)
        >>> print(get_paragraph())
        Laborum velit enim fugiat velit magna. Sit nulla aute irure nulla in. Reprehenderit veniam labore
        ullamco elit incididunt duis. Ut ad minim eu labore deserunt reprehenderit enim, culpa ad
        ipsum et voluptate excepteur do cillum. Lorem qui sit id nostrud in dolor, ex labore labore
        cillum. Aute ex quis esse laborum. Irure cillum irure ea, tempor ad consequat mollit enim
        laboris excepteur. Nostrud esse sit quis sunt sunt, est duis aliquip ut fugiat aliquip.

    Args:
        count: Number of random paragraphs. To generate random number of paragraphs, supply a
            2-element tuple of :obj:`int`, the function will use :func:`random.randint` to choose
            a random integer as the number of random paragraphs.
        sep: Separator between each paragraph. The default value is OS-dependent as :data:`os.linesep`
            (``\r\n`` on Windows, ``\n`` on POSIX).
        comma: Random range for the most commas a sentence takes. The function will use
            :func:`random.randint` to choose that number, then add each comma, and the clause after it,
            with even odds, ending the sentence at the first it does not add.
        word_range: Random range for number of words in each comma-separated clause of a sentence. The
            function will use :func:`random.randint` to choose a random integer as the number of words.
        sentence_range: Random range for number of sentences in each paragraph. The function will use
            :func:`random.randint` to choose a random integer as the number of sentences.
        pool: List of words to be used as random word pool.

    Returns:
        Random paragraphs.

    Raises:
        TypeError: If ``count`` is neither an integer nor a 2-element tuple. A bound that is not an
            integer raises as :func:`random.randint` does, which varies by Python version.
        ValueError: If ``count`` is, or draws, a number below zero, or ``pool`` holds no words, or
            ``word_range`` or ``sentence_range`` draws a number that leaves no words (zero, or one
            negative).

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

    .. deprecated:: 1.4.0

       Passing ``sep``, ``comma``, ``word_range`` or ``sentence_range`` by position emits a
       :exc:`DeprecationWarning`; 1.5.0 makes them keyword-only.

    """
    count = _draw_count(count)
    if not count:
        return sep.join(())
    return sep.join(itertools.islice(paragraph(count=count, comma=comma, word_range=word_range,
                                               sentence_range=sentence_range, pool=pool), count))
