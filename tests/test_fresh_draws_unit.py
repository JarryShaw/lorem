# -*- coding: utf-8 -*-
"""``count=None`` makes each generator draw fresh text on every ``next()`` (#185, #186).

An integer ``count`` keeps what it gave, under :func:`random.seed` as well, which :mod:`tests.test_seeded_unit`
holds, and a ``get_*`` function returns one string, so it refuses ``None``. Seeded output is a 1.x contract
(#132), so :data:`GOLDEN` holds what ``count=None`` (#186) gives under each seed.

"""

#: Test tier (#172): lorem's count=None draws, on every Python it supports.
__tier__ = 'ALL'

import inspect
import itertools
import random
import re
import unittest
import warnings
from typing import Any, Callable, Dict, List
from unittest import mock

import lorem

#: Every :mod:`lorem` generator function, and every ``get_*`` function.
GENERATORS = (lorem.word, lorem.sentence, lorem.paragraph)
GETTERS = (lorem.get_word, lorem.get_sentence, lorem.get_paragraph)

#: A three-word pool, and the ranges that draw two words a sentence and two sentences a paragraph, with no comma.
POOL = ['a', 'b', 'c']
SHAPE = {'comma': (0, 0), 'word_range': (2, 2)}

#: A ``count=None`` call of each generator.
SEEDED = {
    'word': lambda: draw(lorem.word, 5, count=None),
    'sentence': lambda: draw(lorem.sentence, 3, count=None, word_range=(2, 4)),
    'paragraph': lambda: draw(lorem.paragraph, 2, count=None, word_range=(1, 2), sentence_range=(1, 2)),
}  # type: Dict[str, Callable[[], List[str]]]

#: What each of :data:`SEEDED` gives, and the next ``random.getrandbits(32)``, by seed.
GOLDEN = {
    0: {
        'word': (['sed', 'mollit', 'aliquip', 'velit', 'ipsum'], 1024847607),
        'sentence': (['Sed mollit.', 'Aliquip velit ipsum ullamco, excepteur anim.', 'Cillum nostrud proident.'],
                     468399889),
        'paragraph': (['Sed. Mollit.', 'Aliquip velit.'], 1294704107),
    },
    1: {
        'word': (['eu', 'voluptate', 'labore', 'consectetur', 'aliqua'], 3846467028),
        'sentence': (['Eu voluptate labore consectetur.', 'Aliqua anim esse incididunt, ex nostrud tempor.',
                      'Eiusmod fugiat aliquip consequat.'], 2529745433),
        'paragraph': (['Eu voluptate, labore consectetur. Aliqua anim, esse incididunt, ex nostrud.',
                       'Tempor eiusmod, fugiat aliquip.'], 1885325846),
    },
}


def draw(generator: Callable[..., Any], number: int, **kwargs: Any) -> List[Any]:
    """The first ``number`` items ``generator(**kwargs)`` yields."""
    return list(itertools.islice(generator(**kwargs), number))


def keep_order(items: List[Any]) -> None:
    """Mock :func:`random.shuffle`, leaving the pool in the order it is given."""


class TestFreshDraws(unittest.TestCase):
    """With ``count=None``, each ``next()`` draws one item, where an integer ``count`` repeats its items."""

    def test_distinct(self) -> None:
        for func in GENERATORS:
            with self.subTest(func=func.__name__):
                random.seed(0)
                self.assertGreater(len(set(draw(func, 20, count=None))), 1)
                random.seed(0)
                self.assertEqual(len(set(draw(func, 20, count=1))), 1)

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
            self.assertEqual(draw(lorem.word, 7, count=None, pool=POOL), ['a', 'b', 'c', 'a', 'b', 'c', 'a'])
            self.assertEqual(draw(lorem.word, 4, count=None, func='upper', pool=POOL), ['A', 'B', 'C', 'A'])
            self.assertEqual(draw(lorem.sentence, 4, count=None, pool=POOL, **SHAPE),
                             ['A b.', 'C a.', 'B c.', 'A b.'])
            self.assertEqual(draw(lorem.paragraph, 3, count=None, pool=POOL, sentence_range=(2, 2), **SHAPE),
                             ['A b. C a.', 'B c. A b.', 'C a. B c.'])
            # An integer count draws its items once, then repeats them.
            self.assertEqual(draw(lorem.word, 4, count=1, pool=POOL), ['a', 'a', 'a', 'a'])
            self.assertEqual(draw(lorem.sentence, 3, count=1, pool=POOL, **SHAPE), ['A b.', 'A b.', 'A b.'])

    def test_a_pass_draws_each_word_once(self) -> None:
        """``count`` does not duplicate the pool, so each pass over it draws every word once."""
        for seed in range(20):
            with self.subTest(seed=seed):
                random.seed(seed)
                words = draw(lorem.word, 6, count=None, pool=['a', 'b'])
                sentences = draw(lorem.sentence, 4, count=None, pool=['a', 'b'], comma=(0, 0), word_range=(1, 1))
                self.assertEqual([sorted(words[index:index + 2]) for index in (0, 2, 4)], [['a', 'b']] * 3)
                self.assertEqual([sorted(sentences[index:index + 2]) for index in (0, 2)], [['A.', 'B.']] * 2)
                paragraphs = draw(lorem.paragraph, 2, count=None, pool=['a', 'b'], comma=(0, 0), word_range=(1, 1),
                                  sentence_range=(2, 2))
                self.assertEqual([sorted(text.split()) for text in paragraphs], [['A.', 'B.']] * 2)

    def test_lazy(self) -> None:
        """The call draws nothing, as with an integer ``count``; the first ``next()`` does."""
        for func in GENERATORS:
            with self.subTest(func=func.__name__):
                random.seed(0)
                state = random.getstate()
                items = func(count=None)
                self.assertEqual(random.getstate(), state)
                next(items)
                self.assertNotEqual(random.getstate(), state)

    def test_any_range_that_draws(self) -> None:
        """No word pool is duplicated by ``count``, so ranges that would leave an integer count no words draw."""
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', DeprecationWarning)  # the low bounds (#187)
            paragraphs = lorem.paragraph(count=None, comma=(0, 0), word_range=(0, 0), sentence_range=(0, 0),
                                         pool=POOL)
        self.assertRegex(next(paragraphs), r'^[ABC]\.$')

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
    """Each generator's docstring says what ``count=None`` does, and since which version."""

    def test_docstrings(self) -> None:
        for func in GENERATORS:
            with self.subTest(func=func.__name__):
                doc = inspect.getdoc(func)
                self.assertRegex(' '.join(doc.split()), r'count: Number of random (\w+)s generated before they '
                                                        r'repeat, or :obj:`None` to draw a fresh \1 on every '
                                                        r':func:`next`\.')
                note = re.search(r'^\.\. versionchanged:: 1\.4\.0\n(.*?)^\.\. ', doc, re.M | re.S)
                self.assertIsNotNone(note)
                self.assertIn('Takes ``count=None``, to draw a fresh', note.group(1))


if __name__ == '__main__':
    unittest.main()
