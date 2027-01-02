# -*- coding: utf-8 -*-
# pylint: disable=protected-access, unused-argument
"""Each :mod:`lorem` function, with :mod:`random` and the word pool mocked."""

from __future__ import annotations

#: Test tier (#172): each lorem function, on every Python it supports.
__tier__ = 'ALL'

import itertools
import unittest
from typing import Callable, Iterator, List, Optional, TypeVar
from unittest import mock

import lorem

# Type variable.
_T = TypeVar('_T')


def islice(iterable: 'Iterator[_T]', stop: 'int') -> 'List[_T]':
    """Wrapper function for :func:`itertools.islice`."""
    return list(itertools.islice(iterable, stop))


def randint(a: 'int', b: 'int') -> 'int':
    """Mock :func:`random.randint`, but return the lower boundary."""
    return a


def pool(self: 'lorem.LoremGenerator', dupe: 'int' = 1) -> 'Iterator[str]':
    """Mock :func:`lorem.LoremGenerator._gen_pool`, but return a minimised pool."""
    yield from itertools.cycle(['lorem', 'ipsum'])


class TestLorem(unittest.TestCase):
    """Unittest case for :mod:`lorem` module."""

    # Mock :func:`random.randint`
    mock_randint = mock.patch('random.randint', randint)

    # Mock :meth:`lorem.generator.LoremGenerator._gen_pool`.
    mock_pool = mock.patch('lorem.LoremGenerator._gen_pool', pool)

    def test_lorem_init(self) -> 'None':
        """Test :meth:`lorem.generator.LoremGenerator.__init__`: each pass holds ``dupe`` copies of any pool (#223)."""
        words = ['lorem', 'ipsum']
        shuffled = []  # type: List[List[str]]

        def record(x: 'List[str]', random: 'Optional[Callable[[], float]]' = None) -> 'None':
            """Mock :func:`random.shuffle`, recording the list and leaving it as given."""
            shuffled.append(list(x))

        for kind, make in (('list', list), ('iterator', iter)):
            for dupe in (2, 3):  # above 2 too, so a cap at two copies fails
                with self.subTest(pool=kind, dupe=dupe):
                    shuffled.clear()
                    with mock.patch('random.shuffle', record):
                        inst = lorem.LoremGenerator(pool=make(words), dupe=dupe)
                        list_pool = islice(inst._pool, 4 * dupe + 2)  # into a third pass
                    self.assertEqual(list_pool, words * (2 * dupe + 1))
                    self.assertEqual(shuffled, [words * dupe] * 3)

        # The pool is read on the first draw, not on construction.
        unread = iter(words)
        lorem.LoremGenerator(pool=unread, dupe=2)
        self.assertEqual(list(unread), words)

    def test_dupe_before_pool(self) -> 'None':
        """``dupe`` is checked before the pool is read: below 1 draws nothing, a float is refused (#223)."""
        for dupe in (0, -1):
            with self.subTest(dupe=dupe):
                unread = iter(['lorem', 'ipsum'])
                with self.assertRaisesRegex(ValueError, '^the word pool is empty$'):
                    lorem.LoremGenerator(pool=unread, dupe=dupe).gen_word()
                self.assertEqual(next(unread), 'lorem')

        unread = iter(['lorem', 'ipsum'])
        with self.assertRaisesRegex(TypeError, "^'float' object cannot be interpreted as an integer$"):
            lorem.LoremGenerator(pool=unread, dupe=2.0).gen_word()  # type: ignore[arg-type]
        self.assertEqual(next(unread), 'lorem')

    def test_gen_pool(self) -> 'None':
        """Test :func:`lorem.LoremGenerator._gen_pool`: each pass shuffles a fresh copy of the pool (#205)."""
        shuffled = []  # type: List[List[str]]

        def reverse(x: 'List[str]', random: 'Optional[Callable[[], float]]' = None) -> 'None':
            """Mock :func:`random.shuffle`, recording the list and reversing it."""
            shuffled.append(list(x))
            x.reverse()

        with mock.patch('random.shuffle', reverse):
            drawn = islice(lorem.LoremGenerator(pool=iter(['a', 'b', 'c']))._pool, 7)
        self.assertEqual(drawn, ['c', 'b', 'a', 'c', 'b', 'a', 'c'])
        self.assertEqual(shuffled, [['a', 'b', 'c']] * 3)

    def test_gen_word(self) -> 'None':
        """Test :func:`lorem.LoremGenerator.gen_word`."""
        iter_pool = ['lorem', 'ipsum']
        with self.mock_pool:
            inst = lorem.LoremGenerator(pool=iter_pool)

        word = inst.gen_word(func=None)
        self.assertEqual(word, 'lorem')

        word = inst.gen_word(func='capitalize')
        self.assertEqual(word, 'Ipsum')

        word = inst.gen_word(func=lambda s: s.upper())
        self.assertEqual(word, 'LOREM')

        word = inst.gen_word(func='replace', args=('i', 'I'))
        self.assertEqual(word, 'Ipsum')

        word = inst.gen_word(func=lambda s, end='': s + end, kwargs={'end': '!'})
        self.assertEqual(word, 'lorem!')

    def test_func_takes_args_and_kwargs(self) -> 'None':
        """``func`` gets ``args`` and ``kwargs``, as a :class:`str` method or a callable, on every path to it."""
        pool = ['a{x}']
        cases = (
            ('replace', ('a', 'A'), {}, 'A{x}'),
            ('format', (), {'x': '!'}, 'a!'),
            (lambda s, end='': s + end, ('!',), {}, 'a{x}!'),
            (lambda s, end='': s + end, (), {'end': '!'}, 'a{x}!'),
        )
        for func, args, kwargs, expected in cases:
            with self.subTest(func=func, args=args, kwargs=kwargs):
                options = {'func': func, 'args': args, 'kwargs': kwargs}
                self.assertEqual(lorem.LoremGenerator(pool=pool).gen_word(**options), expected)
                self.assertEqual(islice(lorem.word(count=2, pool=pool, **options), 3), [expected] * 3)
                self.assertEqual(islice(lorem.word(count=None, pool=pool, **options), 3), [expected] * 3)
                self.assertEqual(lorem.get_word(count=2, pool=pool, **options), ' '.join([expected] * 2))

    def test_gen_sentence(self) -> 'None':
        """Test :func:`lorem.LoremGenerator.gen_sentence`."""
        iter_pool = ['lorem', 'ipsum']
        with self.mock_pool:
            inst = lorem.LoremGenerator(pool=iter_pool)

        with self.mock_randint:
            sentence = inst.gen_sentence(comma=(0, 2), word_range=(1, 2))
        self.assertEqual(sentence, 'Lorem.')

        with self.mock_randint:
            sentence = inst.gen_sentence(comma=(1, 2), word_range=(1, 2))
        self.assertEqual(sentence, 'Ipsum, lorem.')

        # Every comma drawn is placed, each before a clause of its own (#206).
        with self.mock_randint:
            sentence = inst.gen_sentence(comma=(2, 3), word_range=(2, 4))
        self.assertEqual(sentence, 'Ipsum lorem, ipsum lorem, ipsum lorem.')

    def test_gen_paragraph(self) -> 'None':
        """Test :func:`lorem.LoremGenerator.gen_paragraph`."""
        iter_pool = ['lorem', 'ipsum']
        with self.mock_pool:
            inst = lorem.LoremGenerator(pool=iter_pool)

        with self.mock_randint:
            paragraph = inst.gen_paragraph(comma=(0, 2), word_range=(1, 2), sentence_range=(2, 3))
        self.assertEqual(paragraph, 'Lorem. Ipsum.')

        with self.mock_randint:
            paragraph = inst.gen_paragraph(comma=(1, 2), word_range=(1, 2), sentence_range=(2, 3))
        self.assertEqual(paragraph, 'Lorem, ipsum. Lorem, ipsum.')

        with self.mock_randint:
            paragraph = inst.gen_paragraph(comma=(1, 2), word_range=(2, 4), sentence_range=(3, 4))
        self.assertEqual(paragraph, 'Lorem ipsum, lorem ipsum. Lorem ipsum, lorem ipsum. Lorem ipsum, lorem ipsum.')

    def test_word(self) -> 'None':
        """Test :func:`lorem.word`."""
        with self.mock_pool:
            iter_word = lorem.word(count=3)
            list_word = islice(iter_word, 3)
        self.assertEqual(list_word, ['lorem', 'ipsum', 'lorem'])

        with self.mock_pool:
            iter_word = lorem.word(count=3, func='capitalize')
            list_word = islice(iter_word, 3)
        self.assertEqual(list_word, ['Lorem', 'Ipsum', 'Lorem'])

        with self.mock_pool:
            iter_word = lorem.word(count=3, func=lambda s: s.upper())
            list_word = islice(iter_word, 3)
        self.assertEqual(list_word, ['LOREM', 'IPSUM', 'LOREM'])

    def test_sentence(self) -> 'None':
        """Test :func:`lorem.sentence`."""
        with self.mock_pool:
            with self.mock_randint:
                iter_sentence = lorem.sentence()
                list_sentence = islice(iter_sentence, 1)
        self.assertEqual(list_sentence, ['Lorem ipsum lorem ipsum.'])

    def test_paragraph(self) -> 'None':
        """Test :func:`lorem.paragraph`."""
        with self.mock_pool:
            with self.mock_randint:
                iter_paragraph = lorem.paragraph()
                list_paragraph = islice(iter_paragraph, 1)
        self.assertEqual(list_paragraph, ['Lorem ipsum lorem ipsum. Lorem ipsum lorem ipsum. '
                                          'Lorem ipsum lorem ipsum. Lorem ipsum lorem ipsum. '
                                          'Lorem ipsum lorem ipsum.'])

    def test_get_word(self) -> 'None':
        """Test :func:`lorem.get_word`."""
        with self.mock_pool:
            with self.mock_randint:
                word = lorem.get_word(count=3)
        self.assertEqual(word, 'lorem ipsum lorem')

        with self.mock_pool:
            with self.mock_randint:
                word = lorem.get_word(count=(3, 5))
        self.assertEqual(word, 'lorem ipsum lorem')

        with self.mock_pool:
            with self.mock_randint:
                word = lorem.get_word(count=3, func='capitalize')
        self.assertEqual(word, 'Lorem Ipsum Lorem')

        with self.mock_pool:
            with self.mock_randint:
                word = lorem.get_word(count=3, func=lambda s: s.upper())
        self.assertEqual(word, 'LOREM IPSUM LOREM')

    def test_get_sentence(self) -> 'None':
        """Test :func:`lorem.get_sentence`."""
        with self.mock_pool:
            with self.mock_randint:
                sentence = lorem.get_sentence(count=1)
        self.assertEqual(sentence, 'Lorem ipsum lorem ipsum.')

        with self.mock_pool:
            with self.mock_randint:
                sentence = lorem.get_sentence(count=(1, 3))
        self.assertEqual(sentence, 'Lorem ipsum lorem ipsum.')

    def test_get_paragraph(self) -> 'None':
        """Test :func:`lorem.get_paragraph`."""
        with self.mock_pool:
            with self.mock_randint:
                paragraph = lorem.get_paragraph(count=1)
        self.assertEqual(paragraph, 'Lorem ipsum lorem ipsum. Lorem ipsum lorem ipsum. '
                                    'Lorem ipsum lorem ipsum. Lorem ipsum lorem ipsum. '
                                    'Lorem ipsum lorem ipsum.')

        with self.mock_pool:
            with self.mock_randint:
                paragraph = lorem.get_paragraph(count=(1, 3))
        self.assertEqual(paragraph, 'Lorem ipsum lorem ipsum. Lorem ipsum lorem ipsum. '
                                    'Lorem ipsum lorem ipsum. Lorem ipsum lorem ipsum. '
                                    'Lorem ipsum lorem ipsum.')


if __name__ == '__main__':
    unittest.main()
