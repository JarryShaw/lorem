# -*- coding: utf-8 -*-
"""What each :mod:`lorem` function makes of its arguments: count ranges, ``sep``, ``pool`` and bad input (#134)."""

#: Test tier (#172): lorem's argument handling, on every Python it supports.
__tier__ = 'ALL'

import inspect
import itertools
import random
import sys
import unittest
import warnings
from typing import Iterator
from unittest import mock

import lorem

#: Every :mod:`lorem` generator function, and every ``get_*`` function.
GENERATORS = (lorem.word, lorem.sentence, lorem.paragraph)
GETTERS = (lorem.get_word, lorem.get_sentence, lorem.get_paragraph)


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
    """``comma`` draws the most commas a sentence takes; each goes in with even odds, until one does not (#184)."""

    def test_comma(self) -> None:
        for choices, expected in (([True, True], 'Lorem, ipsum, lorem.'), ([True, False], 'Lorem, ipsum.'),
                                  ([False], 'Lorem.')):
            with self.subTest(choices=choices):
                with mock.patch('random.randint', side_effect=upper), \
                        mock.patch('random.choice', side_effect=choices) as choice, \
                        mock.patch('lorem.LoremGenerator._gen_pool', two_words):
                    self.assertEqual(lorem.get_sentence(comma=(2, 2), word_range=(1, 1)), expected)
                self.assertEqual(choice.call_args_list, [mock.call([True, False])] * len(choices))

    def test_docstrings(self) -> None:
        for func in (lorem.sentence, lorem.paragraph, lorem.get_sentence, lorem.get_paragraph,
                     lorem.LoremGenerator.gen_sentence, lorem.LoremGenerator.gen_paragraph):
            with self.subTest(func=func.__qualname__):
                doc = ' '.join(inspect.getdoc(func).split())
                self.assertIn('comma: Random range for the most commas a sentence takes.', doc)
                self.assertIn('then add each comma, and the clause after it, with even odds, ending the sentence at '
                              'the first it does not add.', doc)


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
        for func in GENERATORS:
            for pool in ([], (), ''):
                with self.subTest(func=func.__name__, pool=pool):
                    with self.assertRaisesRegex(ValueError, r'^pool must hold at least one word$'):
                        func(pool=pool)
        for func in GETTERS:
            with self.subTest(func=func.__name__):
                with self.assertRaisesRegex(ValueError, r'^pool must hold at least one word$'):
                    func(pool=[])
        with self.assertRaisesRegex(ValueError, r'^the word pool is empty$') as caught:  # unsized, once drawn from
            next(lorem.sentence(pool=iter(())))
        self.assertTrue(caught.exception.__suppress_context__)
        generator = lorem.LoremGenerator(pool=[])
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, r'^the word pool is empty$') as caught:
                generator.gen_word()
            self.assertTrue(caught.exception.__suppress_context__)

    def test_zero_draw(self) -> None:
        """A paragraph's ``word_range`` or ``sentence_range`` that draws zero, or one of them below zero.

        Each low bound is below one, so :func:`lorem.paragraph` warns on the call, and :func:`lorem.get_paragraph`
        raises before it would (#187).

        """
        message = r'^word_range drew {} and sentence_range drew {}, so the paragraphs have no words to draw from$'
        for ranges, drawn in ((((0, 0), (5, 5)), (0, 5)), (((4, 4), (0, 0)), (4, 0)), (((-1, -1), (2, 2)), (-1, 2))):
            kwargs = {'word_range': ranges[0], 'sentence_range': ranges[1]}
            with self.subTest(**kwargs):
                with self.assertWarns(DeprecationWarning):
                    paragraphs = lorem.paragraph(**kwargs)
                with self.assertRaisesRegex(ValueError, message.format(*drawn)):
                    next(paragraphs)
                with self.assertRaisesRegex(ValueError, message.format(*drawn)):
                    lorem.get_paragraph(**kwargs)

    def test_accepted_input_unchanged(self) -> None:
        """Input 1.3.0.post3 accepted gives what it gave there."""
        self.assertEqual(list(lorem.word(count=0)), [])
        self.assertEqual(list(lorem.word(count=-1, pool=[])), [])
        self.assertEqual(lorem.get_word(count=0), '')
        self.assertEqual(lorem.get_paragraph(count=(0, 0)), '')
        self.assertEqual(list(lorem.word(count=0, pool=[])), [])
        for func in GETTERS:
            with self.subTest(func=func.__name__):
                self.assertEqual(func(count=0, sep=b''), b'')
                self.assertEqual(func(count=0, pool=[]), '')  # a zero count reads no pool
        self.assertEqual(lorem.get_word(count=True, pool=['x']), 'x')
        # A low bound below one warns (#187), and draws as before.
        with self.assertWarns(DeprecationWarning):
            self.assertEqual(lorem.get_sentence(word_range=(0, 0), comma=(0, 0), pool=['x']), 'X.')
        # Two ranges below zero still fill the word pool, so the paragraph draws as before.
        with self.assertWarns(DeprecationWarning):
            self.assertEqual(lorem.get_paragraph(word_range=(-1, -1), sentence_range=(-1, -1), comma=(0, 0),
                                                 pool=['x']), 'X.')


if __name__ == '__main__':
    unittest.main()
