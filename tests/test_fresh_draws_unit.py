# -*- coding: utf-8 -*-
"""Each generator draws fresh text on every ``next()``, whatever its ``count`` (#185, #186, #205).

``count`` defaults to :obj:`None`, an integer draws the same, and a ``get_*`` function returns one string, so it
refuses ``None``. Words come a shuffled pass over a fresh copy of the pool at a time, so a :func:`random.seed`
reaches a generator someone holds from its next pass. :data:`GOLDEN` holds what each gives under each seed, which
is a 2.x contract on the same Python (#185).

"""

from __future__ import annotations

#: Test tier (#172): lorem's fresh draws, on every Python it supports.
__tier__ = 'ALL'

import inspect
import itertools
import random
import re
import unittest
from typing import Any, Callable, Dict, List
from unittest import mock

import lorem
import lorem.generator

#: Every :mod:`lorem` generator function, and every ``get_*`` function.
GENERATORS = (lorem.word, lorem.sentence, lorem.paragraph)
GETTERS = (lorem.get_word, lorem.get_sentence, lorem.get_paragraph)

#: A three-word pool, and the ranges that draw two words a sentence and two sentences a paragraph, with no comma.
POOL = ['a', 'b', 'c']
SHAPE = {'comma': (0, 0), 'word_range': (2, 2)}

#: A default call of each generator.
SEEDED = {
    'word': lambda: draw(lorem.word, 5),
    'sentence': lambda: draw(lorem.sentence, 3, word_range=(2, 4)),
    'paragraph': lambda: draw(lorem.paragraph, 2, word_range=(1, 2), sentence_range=(1, 2)),
}  # type: Dict[str, Callable[[], List[str]]]

#: What each of :data:`SEEDED` gives, and the next ``random.getrandbits(32)``, by seed.
GOLDEN = {
    0: {
        'word': (['sed', 'mollit', 'aliquip', 'velit', 'ipsum'], 1024847607),
        'sentence': (['Sed mollit.', 'Aliquip velit ipsum ullamco, excepteur anim.',
                      'Cillum nostrud, proident exercitation est fugiat.'], 4286255502),
        'paragraph': (['Sed. Mollit.', 'Aliquip velit, ipsum ullamco, excepteur. Anim cillum, nostrud, proident '
                       'exercitation.'], 3498108526),
    },
    1: {
        'word': (['eu', 'voluptate', 'labore', 'consectetur', 'aliqua'], 3846467028),
        'sentence': (['Eu voluptate labore consectetur, aliqua anim esse incididunt, ex nostrud tempor.',
                      'Eiusmod fugiat aliquip consequat, ea culpa, non magna dolor.',
                      'Nisi sit sunt, occaecat est sed, veniam enim cupidatat minim.'], 1689440956),
        'paragraph': (['Eu voluptate, labore, consectetur aliqua. Anim esse, incididunt ex, nostrud.',
                       'Tempor eiusmod. Fugiat aliquip, consequat, ea culpa.'], 2357072719),
    },
}


def draw(generator: Callable[..., Any], number: int, **kwargs: Any) -> List[Any]:
    """The first ``number`` items ``generator(**kwargs)`` yields."""
    return list(itertools.islice(generator(**kwargs), number))


def keep_order(items: List[Any]) -> None:
    """Mock :func:`random.shuffle`, leaving the pool in the order it is given."""


class TestFreshDraws(unittest.TestCase):
    """Each ``next()`` draws one item, with ``count`` left out, :obj:`None` or an integer."""

    def test_distinct(self) -> None:
        for func in GENERATORS:
            for count in (None, 1, 3):
                with self.subTest(func=func.__name__, count=count):
                    random.seed(0)
                    self.assertEqual(len(set(draw(func, 20, count=count))), 20)

    def test_an_integer_count_draws_as_none(self) -> None:
        """An integer ``count`` neither repeats nor copies the pool, so it draws what :obj:`None` draws."""
        for func in GENERATORS:
            for count in (1, 2, 7):
                with self.subTest(func=func.__name__, count=count):
                    random.seed(0)
                    expected = (draw(func, 10), random.getrandbits(32))
                    random.seed(0)
                    self.assertEqual((draw(func, 10, count=count), random.getrandbits(32)), expected)

    def test_seeded(self) -> None:
        for seed, calls in GOLDEN.items():
            self.assertEqual(set(calls), set(SEEDED))
            for name, expected in calls.items():
                with self.subTest(seed=seed, call=name):
                    random.seed(seed)
                    self.assertEqual((SEEDED[name](), random.getrandbits(32)), expected)

    def test_each_next_draws_the_next_words(self) -> None:
        """The pool, in the order :func:`random.shuffle` leaves it, a pass at a time."""
        with mock.patch('random.shuffle', keep_order):
            for count in (None, 1):
                with self.subTest(count=count):
                    self.assertEqual(draw(lorem.word, 7, count=count, pool=POOL),
                                     ['a', 'b', 'c', 'a', 'b', 'c', 'a'])
                    self.assertEqual(draw(lorem.word, 4, count=count, func='upper', pool=POOL),
                                     ['A', 'B', 'C', 'A'])
                    self.assertEqual(draw(lorem.sentence, 4, count=count, pool=POOL, **SHAPE),
                                     ['A b.', 'C a.', 'B c.', 'A b.'])
                    self.assertEqual(draw(lorem.paragraph, 3, count=count, pool=POOL, sentence_range=(2, 2),
                                          **SHAPE), ['A b. C a.', 'B c. A b.', 'C a. B c.'])

    def test_a_pass_draws_each_word_once(self) -> None:
        """``count`` does not duplicate the pool, so each pass over it draws every word once."""
        for seed in range(20):
            with self.subTest(seed=seed):
                random.seed(seed)
                words = draw(lorem.word, 6, count=3, pool=['a', 'b'])
                sentences = draw(lorem.sentence, 4, pool=['a', 'b'], comma=(0, 0), word_range=(1, 1))
                self.assertEqual([sorted(words[index:index + 2]) for index in (0, 2, 4)], [['a', 'b']] * 3)
                self.assertEqual([sorted(sentences[index:index + 2]) for index in (0, 2)], [['A.', 'B.']] * 2)
                paragraphs = draw(lorem.paragraph, 2, pool=['a', 'b'], comma=(0, 0), word_range=(1, 1),
                                  sentence_range=(2, 2))
                self.assertEqual([sorted(text.split()) for text in paragraphs], [['A.', 'B.']] * 2)
                self.assertEqual(sorted(lorem.get_word(count=2, pool=['a', 'b']).split()), ['a', 'b'])

    def test_a_pool_smaller_than_a_sentence(self) -> None:
        """A sentence or paragraph longer than its pool draws it pass after pass."""
        random.seed(0)
        text = next(lorem.sentence(comma=(0, 0), word_range=(7, 7), pool=POOL))
        words = text[:-1].lower().split()
        self.assertEqual([sorted(words[index:index + 3]) for index in (0, 3)], [POOL] * 2)
        self.assertIn(words[6], POOL)
        self.assertEqual(lorem.get_paragraph(comma=(1, 1), word_range=(2, 2), sentence_range=(2, 2), pool=['x']),
                         'X x, x x. X x, x x.')

    def test_a_held_generator_follows_a_reseed(self) -> None:
        """Each pass shuffles a fresh copy of the pool, so after a :func:`random.seed`, the next pass is the seed's."""
        for seed in range(5):
            with self.subTest(seed=seed):
                random.seed(100)
                words = lorem.word()
                draw(lambda: words, len(lorem.generator._TEXT))  # one whole pass
                random.seed(seed)
                held = draw(lambda: words, 10)
                random.seed(seed)
                self.assertEqual(held, draw(lorem.word, 10))

    def test_lazy(self) -> None:
        """The call draws nothing; the first ``next()`` does."""
        for func in GENERATORS:
            for count in (None, 1):
                with self.subTest(func=func.__name__, count=count):
                    random.seed(0)
                    state = random.getstate()
                    items = func(count=count)
                    self.assertEqual(random.getstate(), state)
                    next(items)
                    self.assertNotEqual(random.getstate(), state)

    def test_empty_pool(self) -> None:
        for func in GENERATORS:
            with self.subTest(func=func.__name__):
                with self.assertRaisesRegex(ValueError, r'^pool must hold at least one word$'):
                    func(count=None, pool=[])
                items = func(count=None, pool=iter(()))
                with self.assertRaisesRegex(ValueError, r'^the word pool is empty$'):  # unsized, once drawn from
                    next(items)

    def test_getters_refuse_none(self) -> None:
        for func in GETTERS:
            with self.subTest(func=func.__name__):
                with self.assertRaisesRegex(TypeError, r'^count must be an integer, not None$'):
                    func(count=None)


class TestDocs(unittest.TestCase):
    """Each generator's docstring says what ``count`` does, and since which version."""

    def test_docstrings(self) -> None:
        for func in GENERATORS:
            with self.subTest(func=func.__name__):
                doc = inspect.getdoc(func)
                self.assertRegex(doc.splitlines()[0], r'^Iterate over random (\w+)s indefinitely, drawing a fresh one '
                                                      r'on every :func:`next`\.$')
                self.assertRegex(' '.join(doc.split()), r'count: :obj:`None`, or an integer(?: of one or more)?, '
                                                        r'which draws the same[.;]')
                note = re.search(r'^\.\. versionchanged:: 1\.4\.0\n(.*?)^\.\. ', doc, re.M | re.S)
                self.assertIsNotNone(note)
                self.assertIn('Takes ``count=None``, to draw a fresh', note.group(1))
                note = re.search(r'^\.\. versionchanged:: 2\.0\.0\n(.*)', doc, re.M | re.S)
                self.assertIsNotNone(note)
                self.assertRegex(' '.join(note.group(1).split()), r'Draws a fresh \w+ on every :func:`next`, .*'
                                                                  r'``count`` defaults to :obj:`None`, where an '
                                                                  r'integer ``count`` repeated its \w+s\.')


if __name__ == '__main__':
    unittest.main()
