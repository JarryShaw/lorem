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

      word(count=None, *, func=None, args=(), kwargs={}, pool=_TEXT) -> Iterator[str]

2. :func:`get_word` -- return random words

   .. code-block:: python

      get_word(count=1, *, sep=' ', func=None, args=(), kwargs={}, pool=_TEXT) -> str

Get Random Sentences
--------------------

The :mod:`lorem` module provides two different ways for getting random sentences.

1. :func:`sentence` -- iterate over random sentences indefinitely

   .. code-block:: python

      sentence(count=None, *, comma=(0, 2), word_range=(4, 8), pool=_TEXT) -> Iterator[str]

2. :func:`get_sentence` -- return random sentences

   .. code-block:: python

      get_sentence(count=1, *, sep=' ', comma=(0, 2), word_range=(4, 8), pool=_TEXT) -> str

Get Random Paragraphs
---------------------

The :mod:`lorem` module provides two different ways for getting random paragraphs.

1. :func:`paragraph` -- iterate over random paragraphs indefinitely

   .. code-block:: python

      paragraph(count=None, *, comma=(0, 2), word_range=(4, 8), sentence_range=(5, 10),
                pool=_TEXT) -> Iterator[str]

2. :func:`get_paragraph` -- return random paragraphs

   .. code-block:: python

      get_paragraph(count=1, *, sep=os.linesep, comma=(0, 2), word_range=(4, 8), sentence_range=(5, 10),
                    pool=_TEXT) -> str

"""
import inspect
import itertools
import operator
import os
import random
import warnings
from collections.abc import Callable, Iterable, Iterator, Sequence, Sized
from typing import Any

__all__ = [
    'LoremGenerator',
    'word', 'sentence', 'paragraph',
    'get_word', 'get_sentence', 'get_paragraph',
]

# version string
__version__ = '1.4.0'

#: The original lorem ipsum text pool.
_TEXT = ('ad', 'adipiscing', 'aliqua', 'aliquip', 'amet', 'anim', 'aute', 'cillum', 'commodo',
         'consectetur', 'consequat', 'culpa', 'cupidatat', 'deserunt', 'do', 'dolor', 'dolore',
         'duis', 'ea', 'eiusmod', 'elit', 'enim', 'esse', 'est', 'et', 'eu', 'ex', 'excepteur',
         'exercitation', 'fugiat', 'id', 'in', 'incididunt', 'ipsum', 'irure', 'labore', 'laboris',
         'laborum', 'lorem', 'magna', 'minim', 'mollit', 'nisi', 'non', 'nostrud', 'nulla',
         'occaecat', 'officia', 'pariatur', 'proident', 'qui', 'quis', 'reprehenderit', 'sed',
         'sint', 'sit', 'sunt', 'tempor', 'ullamco', 'ut', 'velit', 'veniam', 'voluptate')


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


def _letters(pool: Iterable[str]) -> Iterable[str]:
    """Return ``pool``, as a tuple of its letters if a :obj:`str`, which draws the same words and warns nothing."""
    return tuple(pool) if isinstance(pool, str) else pool


def _check_range(name: str, value: Any) -> None:
    """Raise :exc:`ValueError` for a pair of integers with a low bound below one, which could draw an empty clause.

    Anything else goes to :func:`random.randint` as given, so a range that raises there raises on the draw, and an
    iterator is not consumed (:issue:`206`).

    """
    if not isinstance(value, Sequence):
        return
    try:
        low, _ = map(operator.index, value)
    except (TypeError, ValueError):
        return
    if low < 1:
        raise ValueError(f"{name}'s low bound must be at least 1, not {low!r}")


def _warn(message: str) -> None:
    """Emit ``message`` as a :exc:`DeprecationWarning`, attributed to the first frame outside :mod:`lorem`.

    A sentence warns as it is drawn, on a ``next()`` that may pass through several of lorem's generators, so the
    warning skips every frame of this module to name the line to change (:issue:`187`).

    """
    level = 1
    frame = inspect.currentframe()
    while frame is not None and frame.f_globals is globals():
        frame = frame.f_back
        level += 1
    warnings.warn(message, DeprecationWarning, stacklevel=level)


def _changes(name: str, pool: Any = None) -> list[str]:
    """The warning for each of 2.0.0's smaller changes a call to ``name`` passes (:issue:`187`), in parameter order."""
    messages: list[str] = []
    if isinstance(pool, str):
        messages.append(f'passing a str as pool to lorem.{name}() is deprecated, since it draws its letters as '
                        'words; lorem 2.0.0 refuses it')
    return messages


def _warn_changes(name: str, pool: Any = None) -> None:
    """Warn for each of 2.0.0's smaller changes a call to ``name`` passes, as :func:`_changes` lists them."""
    for message in _changes(name, pool):
        _warn(message)


def _warn_capital(first: str | None, text: str) -> None:
    """Warn where ``text``, a sentence's first word, is ``first`` capitalised, and 2.0.0 would differ.

    ``first`` is the word :meth:`LoremGenerator.gen_word` drew, or :obj:`None` where an override drew none, and
    a word an override changed is left alone, since what 2.0.0 gives for it is unknown.

    """
    if first is not None and text == first.capitalize():
        kept = first[:1].capitalize() + first[1:]
        if text != kept:
            _warn(f'capitalising {first!r} to start a sentence gives {text!r}, which is deprecated; lorem 2.0.0 '
                  f'capitalises only its first letter, giving {kept!r}')


class LoremGenerator:
    """Generate random words.

    Args:
        pool: List of words to be used as random word pool.
        dupe: How many copies of ``pool`` each pass over it draws, each pass a fresh shuffle.

    .. versionadded:: 1.2.0

    .. deprecated:: 1.4.0

       A :obj:`str` ``pool`` emits a :exc:`DeprecationWarning`, since its letters are drawn as words;
       2.0.0 refuses it.

    .. versionchanged:: 2.0.0

       Takes ``dupe`` as a keyword-only parameter, so passing it by position raises :exc:`TypeError`.

       Shuffles a fresh copy of the pool for each pass, so a :func:`random.seed` takes effect from the next
       pass, where it shuffled one copy in place, which a reseed never reached.

    """

    @property
    def pool(self) -> Iterator[str]:
        """Return the current random word pool.

        .. deprecated:: 1.4.0

           Reading it emits a :exc:`DeprecationWarning`; 2.0.0 makes it private.

        """
        _warn('reading lorem.LoremGenerator.pool is deprecated; lorem 2.0.0 makes it private')
        return self._pool

    def __init__(self, pool: Iterable[str] = _TEXT, *, dupe: int = 1) -> None:
        self._text = pool
        self._pool = self._gen_pool(dupe)
        #: The word :meth:`gen_word` drew last, before ``func``, which :meth:`gen_sentence` reads (:issue:`187`).
        self._drawn: str | None = None
        _warn_changes('LoremGenerator', pool)

    def _gen_pool(self, dupe: int = 1) -> Iterator[str]:
        """Generate word pool.

        Args:
            dupe: Duplication to generate the word pool.

        Returns:
            An infinite loop word pool.

        """
        words: list[str] = []
        for _ in range(dupe):
            words.extend(self._text)

        while words:
            # NOTE: a fresh copy each pass, so a held generator follows a random.seed() from its next pass (#205).
            pool = words.copy()
            random.shuffle(pool)
            # NOTE: not `yield from`, which hands send() to the list iterator, which has none.
            for text in pool:  # pylint: disable=use-yield-from
                yield text

    def gen_word(self, *,  # pylint: disable=dangerous-default-value
                 func: str | Callable[..., str] | None = None,
                 args: tuple[Any, ...] = (), kwargs: dict[str, Any] = {}) -> str:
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

        .. versionchanged:: 2.0.0

           Takes ``func``, ``args`` and ``kwargs`` as keyword-only parameters, so passing one by position raises
           :exc:`TypeError`.

        """
        # NOTE: an overridden or patched `pool` is read, as before; this one's own is read past its warning.
        pool = self._pool if type(self).pool is _POOL else self.pool
        try:
            text = next(pool)
        except StopIteration:
            raise ValueError('the word pool is empty') from None
        self._drawn = text
        if func is not None:
            if isinstance(func, str):
                text = getattr(text, func)(*args, **kwargs)
            else:
                text = func(text, *args, **kwargs)
        return text

    def gen_sentence(self, *, comma: tuple[int, int],
                     word_range: tuple[int, int]) -> str:
        """Generate random sentence.

        Args:
            comma: Random range for the number of commas in a sentence. The function will use
                :func:`random.randint` to choose that number, and place that many commas, each before a
                clause of its own.
            word_range: Random range for number of words in each comma-separated clause of a sentence. The
                function will use :func:`random.randint` to choose a random integer as the number of words. Its
                low bound must be at least 1.

        Returns:
            Random sentence.

        Raises:
            ValueError: If ``word_range``'s low bound is below 1, or the word pool is empty.

        .. versionchanged:: 1.4.0

           Raises :exc:`ValueError` for an empty word pool, not :exc:`StopIteration`.

        .. deprecated:: 1.4.0

           A sentence whose first word has a capital after its first letter emits a
           :exc:`DeprecationWarning`, since :meth:`str.capitalize` lowercases the rest (``iPhone`` starts it
           as ``Iphone``); 2.0.0 capitalises only the first letter.

        .. versionchanged:: 2.0.0

           Takes ``comma`` and ``word_range`` as keyword-only parameters, so passing one by position raises
           :exc:`TypeError`.

           Places exactly the number of commas ``comma`` draws, where each went in with even odds until one
           did not, and raises :exc:`ValueError` for a ``word_range`` whose low bound is below 1, where it
           warned.

        """
        _check_range('word_range', word_range)
        self._drawn = None
        text = self.gen_word(func='capitalize')
        _warn_capital(self._drawn, text)
        for _ in range(random.randint(*word_range) - 1):  # nosec: B311 # filler text, not security
            text += ' ' + self.gen_word()

        for _ in range(random.randint(*comma)):  # nosec: B311 # filler text, not security
            text += ','
            for _ in range(random.randint(*word_range)):  # nosec: B311 # filler text, not security
                text += ' ' + self.gen_word()
        return text + '.'

    def gen_paragraph(self, *, comma: tuple[int, int],
                      word_range: tuple[int, int],
                      sentence_range: tuple[int, int]) -> str:
        """Generate random paragraph.

        Args:
            comma: Random range for the number of commas in a sentence. The function will use
                :func:`random.randint` to choose that number, and place that many commas, each before a
                clause of its own.
            word_range: Random range for number of words in each comma-separated clause of a sentence. The
                function will use :func:`random.randint` to choose a random integer as the number of words. Its
                low bound must be at least 1.
            sentence_range: Random range for number of sentences in each paragraph. The function will use
                :func:`random.randint` to choose a random integer as the number of sentences. Its low bound
                must be at least 1.

        Returns:
            Random paragraph.

        Raises:
            ValueError: If ``word_range``'s or ``sentence_range``'s low bound is below 1, or the word pool is
                empty.

        .. versionchanged:: 1.4.0

           Raises :exc:`ValueError` for an empty word pool, not :exc:`StopIteration`.

        .. deprecated:: 1.4.0

           A sentence whose first word has a capital after its first letter emits a
           :exc:`DeprecationWarning`, since :meth:`str.capitalize` lowercases the rest (``iPhone`` starts it
           as ``Iphone``); 2.0.0 capitalises only the first letter.

        .. versionchanged:: 2.0.0

           Takes ``comma``, ``word_range`` and ``sentence_range`` as keyword-only parameters, so passing one by
           position raises :exc:`TypeError`.

           Places exactly the number of commas ``comma`` draws, where each went in with even odds until one
           did not, and raises :exc:`ValueError` for a ``word_range`` or ``sentence_range`` whose low bound is
           below 1, where it warned.

        """
        _check_range('word_range', word_range)
        _check_range('sentence_range', sentence_range)
        text = self.gen_sentence(comma=comma, word_range=word_range)
        for _ in range(random.randint(*sentence_range) - 1):  # nosec: B311 # filler text, not security
            text += ' ' + self.gen_sentence(comma=comma, word_range=word_range)
        return text


#: :class:`LoremGenerator`'s own ``pool`` property, which :meth:`LoremGenerator.gen_word` reads past.
_POOL = vars(LoremGenerator)['pool']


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
        pool: List of words to be used as random word pool.

    Returns:
        Indefinite random words generator.

    Raises:
        TypeError: If ``count`` is neither an integer nor :obj:`None`.
        ValueError: If ``count`` is above zero or :obj:`None`, and ``pool`` holds no words.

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

       Takes ``count=None``, to draw a fresh word on every :func:`next`.

    .. deprecated:: 1.4.0

       A :obj:`str` ``pool`` emits a :exc:`DeprecationWarning`, since its letters are drawn as words;
       2.0.0 refuses it.

    .. versionchanged:: 2.0.0

       Takes ``func``, ``args`` and ``kwargs`` as keyword-only parameters, so passing one by position raises
       :exc:`TypeError`.

       Draws a fresh word on every :func:`next`, a shuffled pass over ``pool`` at a time, and ``count``
       defaults to :obj:`None`, where an integer ``count`` repeated its words.

    """
    if count is not None:
        count = _count(count)
    words = _word(count, func, args, kwargs, pool)
    _warn_changes('word', pool)
    return words


def _word(count: int | None, func: str | Callable[..., str] | None, args: tuple[Any, ...],
          kwargs: dict[str, Any], pool: Iterable[str]) -> Iterator[str]:
    """Return :func:`word`'s generator for a checked ``count``, raising for an empty ``pool`` but never warning."""
    if count is None or count > 0:
        _check_pool(pool)
    pool = _letters(pool)

    def generate() -> Iterator[str]:
        if count is not None and count <= 0:
            return
        lorem = LoremGenerator(pool=pool)
        while True:
            yield lorem.gen_word(func=func, args=args, kwargs=kwargs)
    return generate()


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
            clause of its own.
        word_range: Random range for number of words in each comma-separated clause of a sentence. The
            function will use :func:`random.randint` to choose a random integer as the number of words. Its
            low bound must be at least 1.
        pool: List of words to be used as random word pool.

    Returns:
        Indefinite random sentence generator.

    Raises:
        TypeError: If ``count`` is neither an integer nor :obj:`None`.
        ValueError: If ``count`` is below one, ``word_range``'s low bound is below 1, or ``pool`` holds no words.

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

       Takes ``count=None``, to draw a fresh sentence on every :func:`next`.

    .. deprecated:: 1.4.0

       A :obj:`str` ``pool`` emits a :exc:`DeprecationWarning`, since its letters are drawn as words;
       2.0.0 refuses it.

       A sentence whose first word has a capital after its first letter emits a
       :exc:`DeprecationWarning`, since :meth:`str.capitalize` lowercases the rest (``iPhone`` starts it
       as ``Iphone``); 2.0.0 capitalises only the first letter.

    .. versionchanged:: 2.0.0

       Takes ``comma`` and ``word_range`` as keyword-only parameters, so passing one by position raises
       :exc:`TypeError`.

       Draws a fresh sentence on every :func:`next`, and ``count`` defaults to :obj:`None`, where an integer
       ``count`` repeated its sentences. Places exactly the number of commas ``comma`` draws, where each went
       in with even odds until one did not, and raises :exc:`ValueError` for a ``word_range`` whose low bound
       is below 1, where it warned.

    """
    if count is not None:
        count = _count(count, 1)
    _check_range('word_range', word_range)
    sentences = _sentence(comma, word_range, pool)
    _warn_changes('sentence', pool)
    return sentences


def _sentence(comma: tuple[int, int], word_range: tuple[int, int], pool: Iterable[str]) -> Iterator[str]:
    """As :func:`_word`, for :func:`sentence`; :meth:`LoremGenerator.gen_sentence` warns for a capital it lowers."""
    _check_pool(pool)
    pool = _letters(pool)

    def generate() -> Iterator[str]:
        lorem = LoremGenerator(pool=pool)
        while True:
            yield lorem.gen_sentence(comma=comma, word_range=word_range)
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
            clause of its own.
        word_range: Random range for number of words in each comma-separated clause of a sentence. The
            function will use :func:`random.randint` to choose a random integer as the number of words. Its
            low bound must be at least 1.
        sentence_range: Random range for number of sentences in each paragraph. The function will use
            :func:`random.randint` to choose a random integer as the number of sentences. Its low bound
            must be at least 1.
        pool: List of words to be used as random word pool.

    Returns:
        Indefinite random paragraph generator.

    Raises:
        TypeError: If ``count`` is neither an integer nor :obj:`None`.
        ValueError: If ``count`` is below one, ``word_range``'s or ``sentence_range``'s low bound is below 1,
            or ``pool`` holds no words.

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

       Takes ``count=None``, to draw a fresh paragraph on every :func:`next`.

    .. deprecated:: 1.4.0

       A :obj:`str` ``pool`` emits a :exc:`DeprecationWarning`, since its letters are drawn as words;
       2.0.0 refuses it.

       A sentence whose first word has a capital after its first letter emits a
       :exc:`DeprecationWarning`, since :meth:`str.capitalize` lowercases the rest (``iPhone`` starts it
       as ``Iphone``); 2.0.0 capitalises only the first letter.

    .. versionchanged:: 2.0.0

       Takes ``comma``, ``word_range`` and ``sentence_range`` as keyword-only parameters, so passing one by
       position raises :exc:`TypeError`.

       Draws a fresh paragraph on every :func:`next`, and ``count`` defaults to :obj:`None`, where an integer
       ``count`` repeated its paragraphs. Places exactly the number of commas ``comma`` draws, where each went
       in with even odds until one did not, and raises :exc:`ValueError` for a ``word_range`` or
       ``sentence_range`` whose low bound is below 1, where it warned.

    """
    if count is not None:
        count = _count(count, 1)
    _check_range('word_range', word_range)
    _check_range('sentence_range', sentence_range)
    paragraphs = _paragraph(comma, word_range, sentence_range, pool)
    _warn_changes('paragraph', pool)
    return paragraphs


def _paragraph(comma: tuple[int, int], word_range: tuple[int, int], sentence_range: tuple[int, int],
               pool: Iterable[str]) -> Iterator[str]:
    """As :func:`_word`, for :func:`paragraph`; :meth:`LoremGenerator.gen_sentence` warns for a capital it lowers."""
    _check_pool(pool)
    pool = _letters(pool)

    def generate() -> Iterator[str]:
        lorem = LoremGenerator(pool=pool)
        while True:
            yield lorem.gen_paragraph(comma=comma, word_range=word_range, sentence_range=sentence_range)
    return generate()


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
        pool: List of words to be used as random word pool.

    Returns:
        Random words.

    Raises:
        TypeError: If ``count`` is neither an integer nor a 2-element tuple. A tuple's bounds go to
            :func:`random.randint` as given, so one that is not an integer raises its :exc:`TypeError` or
            :exc:`ValueError` by Python version; before 3.12, an integral float such as ``2.0`` draws.
        ValueError: If ``count`` is, or draws, a number below zero, or one above zero and ``pool`` holds
            no words, or ``count`` is a tuple whose high bound is below its low one.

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

       A :obj:`str` ``pool`` emits a :exc:`DeprecationWarning`, since its letters are drawn as words;
       2.0.0 refuses it.

    .. versionchanged:: 2.0.0

       Takes ``sep``, ``func``, ``args``, ``kwargs`` and ``pool`` as keyword-only parameters, so passing one by
       position raises :exc:`TypeError`.

       Draws a shuffled pass over ``pool`` at a time, where it shuffled ``count`` copies of it together.

    """
    count = _draw_count(count)
    text = sep.join(itertools.islice(_word(count, func, args, kwargs, pool), count))
    _warn_changes('get_word', pool)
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
            clause of its own.
        word_range: Random range for number of words in each comma-separated clause of a sentence. The
            function will use :func:`random.randint` to choose a random integer as the number of words. Its
            low bound must be at least 1.
        pool: List of words to be used as random word pool.

    Returns:
        Random sentences.

    Raises:
        TypeError: If ``count`` is neither an integer nor a 2-element tuple. A tuple's bounds go to
            :func:`random.randint` as given, so one that is not an integer raises its :exc:`TypeError` or
            :exc:`ValueError` by Python version; before 3.12, an integral float such as ``2.0`` draws.
        ValueError: If ``count`` is, or draws, a number below zero, or one above zero and ``pool`` holds
            no words, or ``count`` is a tuple whose high bound is below its low one, or ``word_range``'s low
            bound is below 1.

    .. versionchanged:: 1.2.0

       Takes ``pool``, as its first parameter.

    .. versionchanged:: 1.3.0

       Takes ``pool`` as a keyword-only parameter, after the others.

    .. versionchanged:: 1.4.0

       Raises :exc:`TypeError` for any ``count`` that is not an integer or a tuple, where a float,
       string or list raised :exc:`ValueError` from :func:`itertools.islice`, and :exc:`ValueError`
       for an empty ``pool``, not :exc:`RuntimeError`.

    .. deprecated:: 1.4.0

       A :obj:`str` ``pool`` emits a :exc:`DeprecationWarning`, since its letters are drawn as words;
       2.0.0 refuses it.

       A sentence whose first word has a capital after its first letter emits a
       :exc:`DeprecationWarning`, since :meth:`str.capitalize` lowercases the rest (``iPhone`` starts it
       as ``Iphone``); 2.0.0 capitalises only the first letter.

    .. versionchanged:: 2.0.0

       Takes ``sep``, ``comma`` and ``word_range`` as keyword-only parameters, so passing one by position raises
       :exc:`TypeError`.

       Draws a shuffled pass over ``pool`` at a time, where it shuffled ``count`` copies of it together. Places
       exactly the number of commas ``comma`` draws, where each went in with even odds until one did not, and
       raises :exc:`ValueError` for a ``word_range`` whose low bound is below 1, where it warned.

    """
    count = _draw_count(count)
    _check_range('word_range', word_range)
    if count:
        text = sep.join(itertools.islice(_sentence(comma, word_range, pool), count))
    else:
        text = sep.join(())
    _warn_changes('get_sentence', pool)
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
            clause of its own.
        word_range: Random range for number of words in each comma-separated clause of a sentence. The
            function will use :func:`random.randint` to choose a random integer as the number of words. Its
            low bound must be at least 1.
        sentence_range: Random range for number of sentences in each paragraph. The function will use
            :func:`random.randint` to choose a random integer as the number of sentences. Its low bound
            must be at least 1.
        pool: List of words to be used as random word pool.

    Returns:
        Random paragraphs.

    Raises:
        TypeError: If ``count`` is neither an integer nor a 2-element tuple. A tuple's bounds go to
            :func:`random.randint` as given, so one that is not an integer raises its :exc:`TypeError` or
            :exc:`ValueError` by Python version; before 3.12, an integral float such as ``2.0`` draws.
        ValueError: If ``count`` is, or draws, a number below zero, or one above zero and ``pool`` holds
            no words, or ``count`` is a tuple whose high bound is below its low one, or ``word_range``'s or
            ``sentence_range``'s low bound is below 1.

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

       A :obj:`str` ``pool`` emits a :exc:`DeprecationWarning`, since its letters are drawn as words;
       2.0.0 refuses it.

       A sentence whose first word has a capital after its first letter emits a
       :exc:`DeprecationWarning`, since :meth:`str.capitalize` lowercases the rest (``iPhone`` starts it
       as ``Iphone``); 2.0.0 capitalises only the first letter.

    .. versionchanged:: 2.0.0

       Takes ``sep``, ``comma``, ``word_range`` and ``sentence_range`` as keyword-only parameters, so passing
       one by position raises :exc:`TypeError`.

       Draws a shuffled pass over ``pool`` at a time, where it first drew a size and shuffled that many copies
       of it together. Places exactly the number of commas ``comma`` draws, where each went in with even odds
       until one did not, and raises :exc:`ValueError` for a ``word_range`` or ``sentence_range`` whose low
       bound is below 1, where it warned.

    """
    count = _draw_count(count)
    _check_range('word_range', word_range)
    _check_range('sentence_range', sentence_range)
    if count:
        text = sep.join(itertools.islice(_paragraph(comma, word_range, sentence_range, pool), count))
    else:
        text = sep.join(())
    _warn_changes('get_paragraph', pool)
    return text
