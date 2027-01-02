"""Generator
===============

:mod:`lorem.generator` contains :class:`~lorem.generator.LoremGenerator`, which
draws the words, sentences and paragraphs of every function :mod:`lorem`
re-exports, and :data:`~lorem.generator._TEXT`, the word pool it draws from by
default. :mod:`lorem` re-exports the class.

.. versionadded:: 2.0.0

   :class:`~lorem.generator.LoremGenerator` and :data:`~lorem.generator._TEXT` move here from :mod:`lorem`
   (:issue:`220`).

"""
from __future__ import annotations

import random
from collections.abc import Callable, Iterable, Iterator
from typing import Any

from lorem._checks import _check_range, _check_words, _refuse_str
from lorem._pool import TEXT

__all__ = ['LoremGenerator']

#: The original lorem ipsum text pool.
#:
#: .. versionadded:: 1.0.0
_TEXT = TEXT


def _capitalise(text: str) -> str:
    """Return ``text``, its first letter capitalised and the rest as given: ``IPhone`` for ``iPhone`` (:issue:`207`)."""
    # NOTE: str.title, as str.capitalize upper-cases a first letter before 3.8, where it title-cases it.
    return text[:1].title() + text[1:]


class LoremGenerator:
    """Generate random words.

    Args:
        pool: List of words to be used as random word pool, none of them empty or whitespace only.
        dupe: How many copies of ``pool`` each pass over it draws, each pass a fresh shuffle.

    Raises:
        TypeError: If ``pool`` is a :obj:`str`.

    .. versionadded:: 1.2.0

    .. versionchanged:: 2.0.0

       Takes ``dupe`` as a keyword-only parameter, so passing it by position raises :exc:`TypeError`.

       Shuffles a fresh copy of the pool each pass, so seeded words change from the second pass even under one
       seed, and a :func:`random.seed` takes effect from the next pass, where it reshuffled the last pass in
       place, which a reseed changed but could not reset.

       Draws ``dupe`` copies of an iterator or generator ``pool`` on each pass, where it drew one, so such a
       pool's seeded output changes for a ``dupe`` above 1.

       Refuses a :obj:`str` ``pool`` with :exc:`TypeError`, where it drew the string's letters as words.

    .. versionremoved:: 2.0.0

       The ``pool`` property. The word pool is private, so :meth:`gen_word` no longer draws from a ``pool``
       a subclass defines.

    """

    def __init__(self, pool: Iterable[str] = _TEXT, *, dupe: int = 1) -> None:
        _refuse_str(pool)
        self._text = pool
        #: Whether ``pool`` is known to hold only words, so its read skips the scan: the default pool, or one a
        #: function checked on its call (:issue:`238`).
        self._checked = pool is _TEXT
        #: What a draw raises once the word pool holds nothing to draw: it is empty, or its read refused an entry.
        self._refusal = 'the word pool is empty'
        #: The word pool :meth:`gen_word` draws from, without end; private (:issue:`207`).
        self._pool = self._gen_pool(dupe)

    def _gen_pool(self, dupe: int = 1) -> Iterator[str]:
        """Generate word pool.

        Args:
            dupe: Duplication to generate the word pool.

        Returns:
            An infinite loop word pool.

        """
        words: list[str] = []
        # NOTE: read once and repeated, since one read uses up an iterator; range() refuses a non-integer
        # dupe, and one below 1 leaves the pool unread, as the loop did (#223).
        if range(dupe):
            words.extend(self._text)
            if not self._checked:
                try:
                    _check_words(words)
                except ValueError as error:
                    # NOTE: kept, as each later draw finds this generator ended and raises it again (#238).
                    self._refusal = str(error)
                    raise
            words *= dupe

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
            ValueError: If the word pool is empty or holds an empty or whitespace-only entry.

        .. versionchanged:: 1.4.0

           Raises :exc:`ValueError` for an empty word pool, not :exc:`StopIteration`.

        .. versionchanged:: 2.0.0

           Takes ``func``, ``args`` and ``kwargs`` as keyword-only parameters, so passing one by position raises
           :exc:`TypeError`.

           Raises :exc:`ValueError` for an empty or whitespace-only entry in the word pool, where it drew the entry
           as a word.

        """
        try:
            text = next(self._pool)
        except StopIteration:
            raise ValueError(self._refusal) from None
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
                clause of its own. Its low bound must be at least 0.
            word_range: Random range for number of words in each comma-separated clause of a sentence. The
                function will use :func:`random.randint` to choose a random integer as the number of words. Its
                low bound must be at least 1.

        Returns:
            Random sentence.

        Raises:
            ValueError: If ``comma``'s low bound is below 0, ``word_range``'s low bound is below 1, or the word
                pool is empty or holds an empty or whitespace-only entry, or ``comma``'s or ``word_range``'s high
                bound is below its low one, which :func:`random.randint` raises when the range is drawn. A range
                that is not a pair of integers goes to :func:`random.randint` as given, so before 3.12 an integral
                float low bound raises no :exc:`ValueError` however low, as in ``comma=(-1.0, 2)`` or
                ``word_range=(0.0, 3)``, and such a ``word_range`` can leave a clause empty.

        .. versionchanged:: 1.4.0

           Raises :exc:`ValueError` for an empty word pool, not :exc:`StopIteration`.

        .. versionchanged:: 2.0.0

           Takes ``comma`` and ``word_range`` as keyword-only parameters, so passing one by position raises
           :exc:`TypeError`.

           Places exactly the number of commas ``comma`` draws, where each went in with even odds until one
           did not, and raises :exc:`ValueError` for a ``comma`` of two integers whose low bound is below 0, where a
           draw below 0 placed none, and for a ``word_range`` of two integers whose low bound is below 1, where it
           warned.

           Capitalises only the first letter of a sentence, so ``iPhone`` starts one as ``IPhone``, where
           :meth:`str.capitalize` gave ``Iphone``. The first word's :meth:`gen_word` call passes ``func`` as a
           function, where it passed ``'capitalize'``.

           Raises :exc:`ValueError` for an empty or whitespace-only entry in the word pool, where it drew the entry
           as a word.

        """
        _check_range('comma', comma, 0)
        _check_range('word_range', word_range)
        text = self.gen_word(func=_capitalise)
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
                clause of its own. Its low bound must be at least 0.
            word_range: Random range for number of words in each comma-separated clause of a sentence. The
                function will use :func:`random.randint` to choose a random integer as the number of words. Its
                low bound must be at least 1.
            sentence_range: Random range for number of sentences in each paragraph. The function will use
                :func:`random.randint` to choose a random integer as the number of sentences. Its low bound
                must be at least 1.

        Returns:
            Random paragraph.

        Raises:
            ValueError: If ``comma``'s low bound is below 0, ``word_range``'s or ``sentence_range``'s low bound
                is below 1, or the word pool is empty or holds an empty or whitespace-only entry, or ``comma``'s,
                ``word_range``'s or ``sentence_range``'s high bound is below its low one, which
                :func:`random.randint` raises when the range is drawn. A range that is not a pair of integers goes
                to :func:`random.randint` as given, so before 3.12 an integral float low bound raises no
                :exc:`ValueError` however low, as in ``comma=(-1.0, 2)``, ``word_range=(0.0, 3)`` or
                ``sentence_range=(0.0, 3)``, and such a ``word_range`` can leave a clause empty.

        .. versionchanged:: 1.4.0

           Raises :exc:`ValueError` for an empty word pool, not :exc:`StopIteration`.

        .. versionchanged:: 2.0.0

           Takes ``comma``, ``word_range`` and ``sentence_range`` as keyword-only parameters, so passing one by
           position raises :exc:`TypeError`.

           Places exactly the number of commas ``comma`` draws, where each went in with even odds until one
           did not, and raises :exc:`ValueError` for a ``comma`` of two integers whose low bound is below 0, where a
           draw below 0 placed none, and for a ``word_range`` or ``sentence_range`` of two integers whose low bound
           is below 1, where it warned.

           Capitalises only the first letter of a sentence, so ``iPhone`` starts one as ``IPhone``, where
           :meth:`str.capitalize` gave ``Iphone``.

           Raises :exc:`ValueError` for an empty or whitespace-only entry in the word pool, where it drew the entry
           as a word.

        """
        _check_range('comma', comma, 0)
        _check_range('word_range', word_range)
        _check_range('sentence_range', sentence_range)
        text = self.gen_sentence(comma=comma, word_range=word_range)
        for _ in range(random.randint(*sentence_range) - 1):  # nosec: B311 # filler text, not security
            text += ' ' + self.gen_sentence(comma=comma, word_range=word_range)
        return text
