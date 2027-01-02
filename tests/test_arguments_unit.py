# -*- coding: utf-8 -*-
"""What each :mod:`lorem` function makes of its arguments: count ranges, ``sep``, ``pool`` and bad input (#134)."""

from __future__ import annotations

#: Test tier (#172): lorem's argument handling, on every Python it supports.
__tier__ = 'ALL'

import collections
import functools
import inspect
import itertools
import random
import re
import sys
import unittest
import warnings
from typing import Callable, Iterator
from unittest import mock

import lorem

#: Every :mod:`lorem` generator function, and every ``get_*`` function.
GENERATORS = (lorem.word, lorem.sentence, lorem.paragraph)
GETTERS = (lorem.get_word, lorem.get_sentence, lorem.get_paragraph)

#: The least low bound of each range, and ranges with a low bound below it (#206, #237).
LEAST = {'comma': 0, 'word_range': 1, 'sentence_range': 1}
BELOW_LEAST = {'comma': ((-1, 0), (-2, -1), (-1, 2), [-1, 1], (-1, -2)),
               'word_range': ((0, 2), (-1, 3), [0, 1], (0, 0), (0, -1)),
               'sentence_range': ((0, 2), (-1, 3), [0, 1], (0, 0), (0, -1))}


def upper(a: int, b: int) -> int:
    """Mock :func:`random.randint`, but return the upper boundary."""
    return b


def two_words(self: lorem.LoremGenerator, dupe: int = 1) -> Iterator[str]:
    """Mock :meth:`lorem.LoremGenerator._gen_pool`, cycling through two words."""
    return itertools.cycle(['lorem', 'ipsum'])


class TestCountRange(unittest.TestCase):
    """A 2-element ``count`` gives the number :func:`random.randint` draws from it, not its lower boundary."""

    def test_count_range(self) -> None:
        with mock.patch('random.randint', side_effect=upper) as randint, \
                mock.patch('lorem.LoremGenerator._gen_pool', two_words):
            self.assertEqual(lorem.get_word(count=(2, 4)), 'lorem ipsum lorem ipsum')
            randint.assert_called_once_with(2, 4)
            self.assertEqual(lorem.get_sentence(count=(1, 2), comma=(0, 0), word_range=(1, 1)), 'Lorem. Ipsum.')
            self.assertEqual(lorem.get_paragraph(count=(1, 2), sep='/', comma=(0, 0), word_range=(1, 1),
                                                 sentence_range=(1, 1)), 'Lorem./Ipsum.')


class TestSeparator(unittest.TestCase):
    """``sep`` joins each item a ``get_*`` function returns."""

    def test_sep(self) -> None:
        with mock.patch('random.randint', side_effect=upper), \
                mock.patch('lorem.LoremGenerator._gen_pool', two_words):
            self.assertEqual(lorem.get_word(count=3, sep='-'), 'lorem-ipsum-lorem')
            self.assertEqual(lorem.get_sentence(count=2, sep='|', comma=(0, 0), word_range=(2, 2)),
                             'Lorem ipsum.|Lorem ipsum.')
            self.assertEqual(lorem.get_paragraph(count=2, sep='\n\n', comma=(0, 0), word_range=(1, 1),
                                                 sentence_range=(2, 2)), 'Lorem. Ipsum.\n\nLorem. Ipsum.')


class TestComma(unittest.TestCase):
    """``comma`` draws the number of commas a sentence takes, and each is placed, before a clause of its own (#206)."""

    def test_comma(self) -> None:
        for commas, expected in ((2, 'Lorem, ipsum, lorem.'), (1, 'Lorem, ipsum.'), (0, 'Lorem.')):
            with self.subTest(commas=commas):
                with mock.patch('random.randint', side_effect=upper), \
                        mock.patch('random.choice') as choice, \
                        mock.patch('lorem.LoremGenerator._gen_pool', two_words):
                    self.assertEqual(lorem.get_sentence(comma=(commas, commas), word_range=(1, 1)), expected)
                choice.assert_not_called()

    def test_every_comma_drawn_is_placed(self) -> None:
        """Seeded, so it is checked on what lorem draws, not on a mock: each comma has a clause of one word or more."""
        random.seed(0)
        sentences = list(itertools.islice(lorem.sentence(comma=(2, 2)), 400))
        self.assertEqual({text.count(',') for text in sentences}, {2})
        random.seed(0)
        sentences = list(itertools.islice(lorem.sentence(comma=(0, 3), word_range=(1, 1)), 200))
        self.assertEqual([text for text in sentences if not re.fullmatch(r'[A-Z][a-z]*(?:, [a-z]+){0,3}\.', text)],
                         [])
        self.assertEqual({text.count(',') for text in sentences}, {0, 1, 2, 3})

    def test_comma_from_zero(self) -> None:
        """A ``comma`` whose low bound is 0 still draws through every callable taking one (#237)."""
        random.seed(237)
        generator = lorem.LoremGenerator(pool=['x'])
        calls = (
            ('sentence', lambda **kwargs: next(lorem.sentence(pool=['x'], **kwargs))),
            ('paragraph', lambda **kwargs: next(lorem.paragraph(pool=['x'], sentence_range=(2, 2), **kwargs))),
            ('get_sentence', lambda **kwargs: lorem.get_sentence(count=2, pool=['x'], **kwargs)),
            ('get_paragraph', lambda **kwargs: lorem.get_paragraph(pool=['x'], sentence_range=(2, 2), **kwargs)),
            ('gen_sentence', generator.gen_sentence),
            ('gen_paragraph', functools.partial(generator.gen_paragraph, sentence_range=(2, 2))),
        )
        for name, call in calls:
            for comma, most in (((0, 0), 0), ((0, 2), 2), ([0, 1], 1)):
                with self.subTest(name=name, comma=comma):
                    texts = [call(comma=comma, word_range=(1, 1)) for _ in range(50)]
                    sentence = r'X(?:, x){{0,{}}}\.'.format(most)
                    self.assertEqual([text for text in texts
                                      if not re.fullmatch(r'{0}(?: {0})?'.format(sentence), text)], [])
                    self.assertEqual(max(text.count(',') for text in texts) > 0, most > 0)

    def test_docstrings(self) -> None:
        for func in (lorem.sentence, lorem.paragraph, lorem.get_sentence, lorem.get_paragraph,
                     lorem.LoremGenerator.gen_sentence, lorem.LoremGenerator.gen_paragraph):
            with self.subTest(func=func.__qualname__):
                doc = ' '.join(inspect.getdoc(func).split())
                self.assertIn('comma: Random range for the number of commas in a sentence.', doc)
                self.assertIn('and place that many commas, each before a clause of its own. Its low bound must be at '
                              'least 0.', doc)


class TestPool(unittest.TestCase):
    """Each module-level function draws from the ``pool`` it is given."""

    def test_pool(self) -> None:
        kwargs = {'comma': (0, 0), 'word_range': (2, 2)}
        self.assertEqual(list(itertools.islice(lorem.word(count=2, pool=['x']), 3)), ['x', 'x', 'x'])
        self.assertEqual(next(lorem.sentence(pool=('y',), **kwargs)), 'Y y.')
        self.assertEqual(next(lorem.paragraph(pool=('z',), sentence_range=(2, 2), **kwargs)), 'Z z. Z z.')
        self.assertEqual(lorem.get_word(count=2, pool=iter(['x'])), 'x x')
        self.assertEqual(lorem.get_sentence(pool=('y',), **kwargs), 'Y y.')
        self.assertEqual(lorem.get_paragraph(pool=('z',), sentence_range=(1, 1), **kwargs), 'Z z.')

    def test_pool_truth_value_unread(self) -> None:
        """A sized pool is checked by its length, never its truth value, which a NumPy array refuses."""
        class Words(tuple):
            def __bool__(self) -> bool:
                raise ValueError('the truth value of a pool is ambiguous')

        words = Words(('a', 'b'))
        self.assertEqual(len(lorem.get_word(count=2, pool=words).split()), 2)
        for text in (next(lorem.word(pool=words)), next(lorem.sentence(pool=words)), next(lorem.paragraph(pool=words)),
                     lorem.get_sentence(pool=words), lorem.get_paragraph(pool=words)):
            self.assertTrue(text)


class TestBadInput(unittest.TestCase):
    """Bad counts, empty pools and zero draws: :exc:`TypeError` for a type, :exc:`ValueError` for a value.

    A tuple ``count`` goes to :func:`random.randint` as it is, so it raises what that raises (#132, #134).

    """

    def test_generator_count_below_one(self) -> None:
        for func in GENERATORS[1:]:
            for count in (0, -1):
                with self.subTest(func=func.__name__, count=count):
                    with self.assertRaisesRegex(ValueError, r'^count must be at least 1, not -?\d$'):
                        func(count=count)

    def test_count_not_an_integer(self) -> None:
        """A generator takes ``None`` as well (#186); a ``get_*`` function returns one string, so it does not.

        The error names the count, and suppresses the :exc:`TypeError` of reading it as an integer.

        """
        for func in GENERATORS + GETTERS:
            for count in (1.5, '3', [1, 2]) + ((None,) if func in GETTERS else ()):
                with self.subTest(func=func.__name__, count=count):
                    with self.assertRaises(TypeError) as caught:
                        func(count=count)
                    self.assertEqual(str(caught.exception), 'count must be an integer, not {!r}'.format(count))
                    self.assertTrue(caught.exception.__suppress_context__)

    def test_getter_count_below_zero(self) -> None:
        for func in GETTERS:
            for count in (-1, (-3, -1)):
                with self.subTest(func=func.__name__, count=count):
                    with self.assertRaisesRegex(ValueError, r'^count must be at least 0, not -\d$'):
                        func(count=count)

    def test_getter_count_tuple(self) -> None:
        """A tuple's bounds go to :func:`random.randint` as given, so a tuple raises what that raises.

        A high bound below the low one raises :exc:`ValueError`, and an integral float draws before 3.12. A
        float bound warns from :mod:`random` on 3.10 and 3.11, which ``-W error`` would raise instead.

        """
        with warnings.catch_warnings():
            warnings.filterwarnings('ignore', category=DeprecationWarning, module='random')
            try:
                random.randint(1.5, 3)  # type: ignore[arg-type]  # nosec B311
            except (TypeError, ValueError) as error:
                float_bound = type(error)
            integral = sys.version_info >= (3, 12)
            for func in GETTERS:
                for count, error in (((), TypeError), ((1,), TypeError), ((1, 2, 3), TypeError), ((None, 3), TypeError),
                                     (('1', '3'), TypeError), ((1.5, 3), float_bound), ((3, 1), ValueError),
                                     ((0, -1), ValueError)) + ((((1.0, 3), TypeError),) if integral else ()):
                    with self.subTest(func=func.__name__, count=count):
                        with self.assertRaises(error):
                            func(count=count)
                if not integral:
                    with self.subTest(func=func.__name__, count=(1.0, 3)):
                        self.assertTrue(func(count=(1.0, 3)))

    def test_empty_pool(self) -> None:
        """A sized pool is refused on the call, an unsized one once drawn from, its :exc:`StopIteration` suppressed."""
        class Empty:
            """A pool with ``__len__`` and ``__iter__`` alone, which :class:`~collections.abc.Sized` matches."""

            def __len__(self) -> int:
                return 0

            def __iter__(self) -> Iterator[str]:
                return iter(())

        for func in GENERATORS + GETTERS:
            for pool in ([], (), set(), {}, range(0), frozenset(), collections.deque(), {}.keys(), Empty()):
                with self.subTest(func=func.__name__, pool=pool):
                    with self.assertRaisesRegex(ValueError, r'^pool must hold at least one word$'):
                        func(pool=pool)
        with self.assertRaisesRegex(ValueError, r'^the word pool is empty$') as caught:  # unsized, once drawn from
            next(lorem.sentence(pool=iter(())))
        self.assertTrue(caught.exception.__suppress_context__)
        generator = lorem.LoremGenerator(pool=[])
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, r'^the word pool is empty$') as caught:
                generator.gen_word()
            self.assertTrue(caught.exception.__suppress_context__)

    def test_range_below_one(self) -> None:
        """A ``comma`` whose low bound is below 0, or a ``word_range`` or ``sentence_range`` below 1, is refused on the
        call (#206, #237).

        Each callable taking one raises before it draws anything, a ``get_*`` function's tuple count included, or reads
        its pool, and checks its ranges in parameter order.

        """
        def gen(method: str, **ranges: tuple[int, int]) -> Callable[..., str]:
            """Call ``method`` of a fresh :class:`lorem.LoremGenerator` over ``pool``, ``ranges`` its defaults."""
            def call(pool: Iterator[str], **kwargs: tuple[int, int]) -> str:
                return getattr(lorem.LoremGenerator(pool=pool), method)(**{**ranges, **kwargs})
            return call

        sentence = ('comma', 'word_range')
        paragraph = sentence + ('sentence_range',)
        calls = (
            ('sentence', lorem.sentence, sentence),
            ('paragraph', lorem.paragraph, paragraph),
            ('get_sentence', lorem.get_sentence, sentence),
            ('get_sentence', functools.partial(lorem.get_sentence, count=0), sentence),
            ('get_sentence', functools.partial(lorem.get_sentence, count=(2, 3)), sentence),
            ('get_paragraph', lorem.get_paragraph, paragraph),
            ('get_paragraph', functools.partial(lorem.get_paragraph, count=0), paragraph),
            ('get_paragraph', functools.partial(lorem.get_paragraph, count=(2, 3)), paragraph),
            ('gen_sentence', gen('gen_sentence', comma=(0, 2), word_range=(4, 8)), sentence),
            ('gen_paragraph', gen('gen_paragraph', comma=(0, 2), word_range=(4, 8), sentence_range=(5, 10)),
             paragraph),
        )
        for name, func, params in calls:
            for param in params:
                for value in BELOW_LEAST[param]:
                    with self.subTest(name=name, param=param, value=value):
                        pool = iter(['lorem', 'ipsum'])
                        state = random.getstate()
                        with self.assertRaisesRegex(ValueError, r"^{}'s low bound must be at least {}, not {}$".format(
                                param, LEAST[param], value[0])):
                            func(pool=pool, **{param: value})
                        self.assertEqual(random.getstate(), state)
                        self.assertEqual(list(pool), ['lorem', 'ipsum'])  # unread
            for first, later in itertools.combinations(params, 2):
                with self.subTest(name=name, first=first, later=later):
                    with self.assertRaisesRegex(ValueError, r"^{}'s".format(first)):
                        func(pool=iter(()), **{param: BELOW_LEAST[param][0] for param in (first, later)})

    def test_a_bad_count_raises_before_a_range(self) -> None:
        """``count`` comes first in parameter order, so a bad one raises before a range whose low bound is too low."""
        for name, func, counts in (
                ('sentence', lorem.sentence, ((0, ValueError), ('3', TypeError))),
                ('paragraph', lorem.paragraph, ((0, ValueError), ('3', TypeError))),
                ('get_sentence', lorem.get_sentence, ((-1, ValueError), ('3', TypeError))),
                ('get_paragraph', lorem.get_paragraph, ((-1, ValueError), ('3', TypeError)))):
            for count, error in counts:
                for param in ('comma', 'word_range') + (('sentence_range',) if name.endswith('paragraph') else ()):
                    with self.subTest(name=name, count=count, param=param):
                        with self.assertRaisesRegex(error, r'^count must be '):
                            func(count=count, **{param: BELOW_LEAST[param][0]})

    def test_a_range_raises_before_a_getter_count(self) -> None:
        """A ``get_*`` function draws a tuple ``count`` after its other checks, so a range whose low bound is too low
        raises before a tuple that :func:`random.randint` refuses or that draws below zero (#237)."""
        for name, func in (('get_sentence', lorem.get_sentence), ('get_paragraph', lorem.get_paragraph)):
            for count in ((3, 1), (-3, -1)):
                for param in ('comma', 'word_range') + (('sentence_range',) if name == 'get_paragraph' else ()):
                    with self.subTest(name=name, count=count, param=param):
                        with self.assertRaisesRegex(ValueError, rf"^{param}'s low bound must be at least "):
                            func(count=count, **{param: BELOW_LEAST[param][0]})

    def test_a_str_pool_draws_no_count(self) -> None:
        """A ``get_*`` function refuses a :obj:`str` pool before it draws a tuple count, so it leaves
        :mod:`random`'s state alone (#207, #237)."""
        for func in GETTERS:
            with self.subTest(func=func.__name__):
                random.seed(1)
                state = random.getstate()
                with self.assertRaisesRegex(TypeError, r'^pool must be an iterable of words, not a str$'):
                    func(count=(2, 3), pool='ab')
                self.assertEqual(random.getstate(), state)

    def test_range_randint_draws_from(self) -> None:
        """A range that is no pair of integers, or a pair whose high bound is below its low one, goes to
        :func:`random.randint` as given, which raises on the draw, on :func:`next` for an iterator (#206).

        Such a pair raises that :exc:`ValueError`, not the low-bound refusal, even where its high bound is below the
        least low bound.

        """
        sentence = ('comma', 'word_range')
        paragraph = sentence + ('sentence_range',)
        calls = (
            ('sentence', lorem.sentence, sentence, True),
            ('paragraph', lorem.paragraph, paragraph, True),
            ('get_sentence', lorem.get_sentence, sentence, False),
            ('get_paragraph', lorem.get_paragraph, paragraph, False),
            ('gen_sentence', functools.partial(lorem.LoremGenerator().gen_sentence, comma=(0, 2), word_range=(4, 8)),
             sentence, False),
            ('gen_paragraph', functools.partial(lorem.LoremGenerator().gen_paragraph, comma=(0, 2), word_range=(4, 8),
                                                sentence_range=(5, 10)), paragraph, False),
        )
        inverted = ((3, 1), (3, 0), (3, -1))
        for name, func, params, lazy in calls:
            for param in params:
                for value in (None, ('a', 'b'), ('0', '2'), (0, 1, 2), [0]) + inverted:
                    with self.subTest(name=name, param=param, value=value):
                        draw = functools.partial(func, **{param: value})
                        if lazy:
                            draw = functools.partial(next, draw())
                        with self.assertRaises(ValueError if value in inverted else (TypeError, ValueError)) as caught:
                            draw()
                        self.assertNotIn('low bound', str(caught.exception))
                if lazy:
                    with self.subTest(name=name, param=param, value='iterator'):
                        bounds = iter((-1, 2))
                        func(**{param: bounds})
                        self.assertEqual(list(bounds), [-1, 2])  # unread

    def test_accepted_input_unchanged(self) -> None:
        """Input 1.3.0.post3 accepted gives what it gave there."""
        self.assertEqual(list(itertools.islice(lorem.word(count=0), 1)), [])
        self.assertEqual(list(itertools.islice(lorem.word(count=-1, pool=[]), 1)), [])
        self.assertEqual(lorem.get_word(count=0), '')
        self.assertEqual(lorem.get_paragraph(count=(0, 0)), '')
        self.assertEqual(list(itertools.islice(lorem.word(count=0, pool=[]), 1)), [])
        for func in GETTERS:
            with self.subTest(func=func.__name__):
                self.assertEqual(func(count=0, sep=b''), b'')
                self.assertEqual(func(count=0, pool=[]), '')  # a zero count reads no pool
        self.assertEqual(lorem.get_word(count=True, pool=['x']), 'x')

    def test_an_index_count(self) -> None:
        """A count with ``__index__`` alone counts as the :obj:`int` it gives."""
        class Index:
            def __init__(self, value: int) -> None:
                self.value = value

            def __index__(self) -> int:
                return self.value

        kwargs = {'comma': (0, 0), 'word_range': (1, 1), 'sentence_range': (1, 1)}
        self.assertEqual(list(itertools.islice(lorem.word(count=Index(2), pool=['x']), 3)), ['x'] * 3)
        self.assertEqual(list(itertools.islice(lorem.word(count=Index(0), pool=['x']), 1)), [])
        self.assertEqual(next(lorem.sentence(count=Index(1), comma=(0, 0), word_range=(1, 1), pool=['x'])), 'X.')
        self.assertEqual(next(lorem.paragraph(count=Index(1), pool=['x'], **kwargs)), 'X.')
        self.assertEqual(lorem.get_word(count=Index(2), pool=['x']), 'x x')
        self.assertEqual(lorem.get_sentence(count=Index(2), comma=(0, 0), word_range=(1, 1), pool=['x']), 'X. X.')
        self.assertEqual(lorem.get_paragraph(count=Index(2), sep='\n', pool=['x'], **kwargs), 'X.\nX.')
        for func in GETTERS:
            with self.subTest(func=func.__name__):
                self.assertEqual(func(count=Index(0), pool=[]), '')  # a zero count reads no pool


if __name__ == '__main__':
    unittest.main()
