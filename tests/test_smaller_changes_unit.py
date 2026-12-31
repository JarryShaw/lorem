# -*- coding: utf-8 -*-
"""2.0.0's smaller changes each warn first, and nothing else changes (#185, #187).

A :obj:`str` ``pool``, reading :attr:`lorem.LoremGenerator.pool`, and a sentence whose first word
:meth:`str.capitalize` changes past its first letter each emit a :exc:`DeprecationWarning` naming what 2.0.0 does,
attributed to the caller. Output is unchanged, a call hitting none of them warns nothing, and one that raises raises
alone.

"""

#: Test tier (#172): the warnings' attribution walks the interpreter's frames, which differ by version.
__tier__ = 'ALL'

import inspect
import itertools
import os
import random
import unittest
import warnings
from typing import Any, Callable, Dict, List, Tuple
from unittest import mock

import lorem

islice = itertools.islice


def make_words(**kwargs: Any) -> List[str]:
    """Build a :class:`lorem.LoremGenerator` and draw four words."""
    generator = lorem.LoremGenerator(**kwargs)
    return [generator.gen_word() for _ in range(4)]


def gen_sentence(**kwargs: Any) -> str:
    """Call :meth:`lorem.LoremGenerator.gen_sentence`, with the default ranges unless given."""
    return lorem.LoremGenerator().gen_sentence(**dict({'comma': (0, 2), 'word_range': (4, 8)}, **kwargs))


def gen_paragraph(**kwargs: Any) -> str:
    """Call :meth:`lorem.LoremGenerator.gen_paragraph`, with the default ranges unless given."""
    ranges = {'comma': (0, 2), 'word_range': (4, 8), 'sentence_range': (5, 10)}
    return lorem.LoremGenerator().gen_paragraph(**dict(ranges, **kwargs))


#: A call of each callable taking ``pool``, by the name its warning gives it.
POOLED = {
    'LoremGenerator': make_words,
    'word': lambda **kwargs: list(islice(lorem.word(count=3, **kwargs), 4)),
    'sentence': lambda **kwargs: list(islice(lorem.sentence(count=2, **kwargs), 3)),
    'paragraph': lambda **kwargs: next(lorem.paragraph(**kwargs)),
    'get_word': lambda **kwargs: lorem.get_word(count=4, **kwargs),
    'get_sentence': lambda **kwargs: lorem.get_sentence(count=2, **kwargs),
    'get_paragraph': lambda **kwargs: lorem.get_paragraph(count=2, **kwargs),
}  # type: Dict[str, Callable[..., Any]]

#: What reading :attr:`lorem.LoremGenerator.pool` warns.
PROPERTY_MESSAGE = 'reading lorem.LoremGenerator.pool is deprecated; lorem 2.0.0 makes it private'


def pool_message(name: str) -> str:
    return ('passing a str as pool to lorem.{}() is deprecated, since it draws its letters as words; '
            'lorem 2.0.0 refuses it'.format(name))


def capital_message(word: str, today: str, kept: str) -> str:
    return ('capitalising {!r} to start a sentence gives {!r}, which is deprecated; lorem 2.0.0 capitalises only '
            'its first letter, giving {!r}'.format(word, today, kept))


def keep_order(items: List[Any]) -> None:
    """Mock :func:`random.shuffle`, leaving the pool in the order it is given."""


class Recording(unittest.TestCase):
    """Record the :exc:`DeprecationWarning` a call emits, and check each names this file."""

    def record(self, call: Callable[[], Any]) -> Tuple[Any, List[str]]:
        """What ``call()`` gives, and the message of each warning it emits, every one attributed to this file."""
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            result = call()
        for warning in caught:
            self.assertIs(warning.category, DeprecationWarning)
            self.assertTrue(os.path.samefile(warning.filename, __file__), warning.filename)
        return result, [str(warning.message) for warning in caught]


class TestStrPool(Recording):
    """A :obj:`str` pool draws its letters as before, and warns once, wherever a pool is taken."""

    def test_warns(self) -> None:
        for name, call in POOLED.items():
            with self.subTest(name=name):
                _, messages = self.record(lambda: call(pool='spam'))
                self.assertEqual(messages, [pool_message(name)])

    def test_draws_as_before(self) -> None:
        for name, call in POOLED.items():
            for seed in (0, 1):
                with self.subTest(name=name, seed=seed):
                    random.seed(seed)
                    letters, _ = self.record(lambda: call(pool='spam'))
                    after = random.getrandbits(32)
                    random.seed(seed)
                    self.assertEqual(letters, call(pool=('s', 'p', 'a', 'm')))
                    self.assertEqual(after, random.getrandbits(32))


class TestPoolProperty(Recording):
    """Reading :attr:`lorem.LoremGenerator.pool` warns, and gives the pool as before; lorem reads it never."""

    def test_warns(self) -> None:
        generator = lorem.LoremGenerator(pool=('a',))
        pool, messages = self.record(lambda: generator.pool)
        self.assertEqual(messages, [PROPERTY_MESSAGE])
        self.assertEqual(list(islice(pool, 3)), ['a', 'a', 'a'])
        self.assertEqual(generator.gen_word(), 'a')


class TestCapital(Recording):
    """A sentence's first word warns when :meth:`str.capitalize` changes it past its first letter, as it draws."""

    def test_warns(self) -> None:
        shape = {'comma': (0, 0), 'word_range': (1, 1)}
        for word, today, kept in (('iPhone', 'Iphone', 'IPhone'), ('LOREM', 'Lorem', 'LOREM')):
            message = capital_message(word, today, kept)
            for name, call, drawn in (
                    ('get_sentence', lambda: lorem.get_sentence(count=2, pool=[word], **shape), 2),
                    ('get_paragraph', lambda: lorem.get_paragraph(sentence_range=(3, 3), pool=[word], **shape), 3),
                    ('sentence', lambda: list(islice(lorem.sentence(count=None, pool=[word], **shape), 4)), 4),
                    ('paragraph', lambda: next(lorem.paragraph(sentence_range=(2, 2), pool=[word], **shape)), 2),
                    ('gen_sentence', lambda: lorem.LoremGenerator(pool=[word]).gen_sentence(**shape), 1),
                    ('gen_paragraph', lambda: lorem.LoremGenerator(pool=[word]).gen_paragraph(
                        sentence_range=(2, 2), **shape), 2)):
                with self.subTest(word=word, name=name):
                    text, messages = self.record(call)
                    self.assertEqual(messages, [message] * drawn)
                    self.assertIn(today + '.', text)

    def test_unchanged_past_the_first_letter_warns_nothing(self) -> None:
        """Including a first letter :meth:`str.capitalize` makes title case, and a word that is not first."""
        for word in ('lorem', 'Lorem', 'x', 'X', chr(0x1C6) + 'ungla', 'ip-sum'):
            with self.subTest(word=word):
                with warnings.catch_warnings():
                    warnings.simplefilter('error')
                    self.assertEqual(lorem.get_sentence(comma=(0, 0), word_range=(1, 1), pool=[word]),
                                     word.capitalize() + '.')
        with mock.patch('random.shuffle', keep_order):
            generator = lorem.LoremGenerator(pool=['lorem', 'iPhone', 'iPhone'])
            first, messages = self.record(lambda: generator.gen_sentence(comma=(0, 0), word_range=(2, 2)))
            self.assertEqual((first, messages), ('Lorem iPhone.', []))
            second, messages = self.record(lambda: generator.gen_sentence(comma=(0, 0), word_range=(1, 1)))
            self.assertEqual((second, messages), ('Iphone.', [capital_message('iPhone', 'Iphone', 'IPhone')]))

    def test_attributed_to_next(self) -> None:
        """Through every generator between, the warning names the line calling ``next()``."""
        paragraphs = lorem.paragraph(count=None, comma=(0, 0), word_range=(1, 1), sentence_range=(1, 1),
                                     pool=['iPhone'])
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            line = inspect.currentframe().f_lineno + 1
            next(paragraphs)
        self.assertEqual([warning.lineno for warning in caught], [line])
        self.assertTrue(os.path.samefile(caught[0].filename, __file__))


class Bang(lorem.LoremGenerator):
    """Each sentence ends in ``!``."""

    def gen_sentence(self, *, comma: Tuple[int, int], word_range: Tuple[int, int]) -> str:
        return super().gen_sentence(comma=comma, word_range=word_range)[:-1] + '!'


class Upper(lorem.LoremGenerator):
    """Each word in capitals."""

    def gen_word(self, *, func: Any = None, args: Tuple[Any, ...] = (), kwargs: Any = None) -> str:
        return super().gen_word(func=func, args=args, kwargs=kwargs or {}).upper()


class Mine(lorem.LoremGenerator):
    """A pool of its own."""

    @property
    def pool(self) -> Any:
        return itertools.repeat('mine')


class Spy(lorem.LoremGenerator):
    """A pool read through the deprecated property."""

    @property
    def pool(self) -> Any:
        return super().pool


class Fixed(lorem.LoremGenerator):
    """A sentence's first word of its own, which draws nothing."""

    def gen_word(self, *, func: Any = None, args: Tuple[Any, ...] = (), kwargs: Any = None) -> str:
        if func == 'capitalize':
            return 'Iphone'
        return super().gen_word(func=func, args=args, kwargs=kwargs or {})


class TestDispatch(Recording):
    """lorem draws through the public methods, so an override or a patch is used."""

    shape = {'comma': (0, 0), 'word_range': (1, 1)}

    def test_an_overridden_sentence(self) -> None:
        self.assertEqual(Bang(pool=['a']).gen_paragraph(sentence_range=(2, 2), **self.shape), 'A! A!')

    def test_an_overridden_word(self) -> None:
        """Its first word is drawn capitalised, then changed, so the capital it lowers is not lorem's to warn for."""
        self.assertEqual(Upper(pool=['ab']).gen_sentence(comma=(0, 0), word_range=(2, 2)), 'AB AB.')
        self.assertEqual(self.record(lambda: Upper(pool=['iPhone']).gen_sentence(**self.shape)), ('IPHONE.', []))
        # One that draws no first word is read as such, not as the word drawn last.
        generator = Fixed(pool=['iPhone'])
        self.assertEqual(self.record(lambda: [generator.gen_sentence(comma=(0, 0), word_range=(2, 2))
                                              for _ in range(2)]), (['Iphone iPhone.'] * 2, []))

    def test_an_overridden_pool(self) -> None:
        self.assertEqual(self.record(lambda: Mine().gen_sentence(comma=(0, 0), word_range=(2, 2))),
                         ('Mine mine.', []))
        # One that reads the deprecated property warns, once a word, attributed to it.
        text, messages = self.record(lambda: Spy(pool=['a']).gen_sentence(comma=(0, 0), word_range=(2, 2)))
        self.assertEqual((text, messages), ('A a.', [PROPERTY_MESSAGE] * 2))

    def test_a_patch(self) -> None:
        patches = (
            ('gen_word', 'w', lambda: lorem.get_word(count=2), 'w w'),
            ('gen_word', 'w', lambda: next(lorem.word(count=None)), 'w'),
            ('gen_sentence', 'S.', lambda: lorem.get_sentence(count=2), 'S. S.'),
            ('gen_sentence', 'S.', lambda: next(lorem.sentence(count=None)), 'S.'),
            ('gen_sentence', 'S.', lambda: lorem.LoremGenerator().gen_paragraph(sentence_range=(2, 2), **self.shape),
             'S. S.'),
            ('gen_paragraph', 'P.', lambda: lorem.get_paragraph(count=2, sep='/'), 'P./P.'),
            ('gen_paragraph', 'P.', lambda: next(lorem.paragraph(count=None)), 'P.'))
        for method, value, call, expected in patches:
            with self.subTest(method=method, expected=expected):
                with mock.patch.object(lorem.LoremGenerator, method, autospec=True, return_value=value):
                    self.assertEqual(call(), expected)
        with mock.patch.object(lorem.LoremGenerator, 'pool', new_callable=mock.PropertyMock,
                               return_value=iter(['p', 'q'])):
            self.assertEqual(lorem.get_word(count=2), 'p q')


class TestNothingElse(unittest.TestCase):
    """A call hitting none of the changes warns nothing, and one that raises raises alone, under ``-W error``."""

    def test_warns_nothing(self) -> None:
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            for count in (2, None):
                list(islice(lorem.word(count=count, pool=['iphone', 'Lorem']), 5))
                list(islice(lorem.sentence(count=count, word_range=(1, 3)), 5))
                list(islice(lorem.paragraph(count=count, sentence_range=(1, 2)), 3))
            lorem.get_word(count=3, pool=iter(['x']))
            lorem.get_sentence(count=(1, 3))
            lorem.get_paragraph(count=2)
            make_words(pool=['p', 'q'], dupe=2)
            gen_sentence()
            gen_paragraph()

    def test_a_call_that_raises_raises_alone(self) -> None:
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            for name, call, error in (
                    ('word', lambda: lorem.word(pool=''), r'^pool must hold at least one word$'),
                    ('sentence', lambda: lorem.sentence(pool=''), r'^pool must hold at least one word$'),
                    ('paragraph', lambda: lorem.paragraph(pool=''), r'^pool must hold at least one word$'),
                    ('get_word', lambda: lorem.get_word(pool=''), r'^pool must hold at least one word$'),
                    ('get_sentence', lambda: lorem.get_sentence(pool=''), r'^pool must hold at least one word$'),
                    ('get_paragraph', lambda: lorem.get_paragraph(pool=''), r'^pool must hold at least one word$'),
                    ('sentence', lambda: lorem.sentence(count=0, pool='ab'), r'^count must be at least 1, not 0$'),
                    ('get_sentence', lambda: lorem.get_sentence(count=-1, pool='ab', word_range=(0, 1)),
                     r'^count must be at least 0, not -1$'),
                    ('get_paragraph', lambda: lorem.get_paragraph(word_range=(0, 0)),
                     r"^word_range's low bound must be at least 1, not 0$")):
                with self.subTest(name, error=error):
                    with self.assertRaisesRegex(ValueError, error):
                        call()


class TestDocs(unittest.TestCase):
    """Each ``.. deprecated:: 1.4.0`` note names the changes its callable warns for, and nothing else."""

    #: Each change's paragraph in the note.
    NOTES = {
        'pool': 'A :obj:`str` ``pool`` emits a :exc:`DeprecationWarning`, since its letters are drawn as words; '
                '2.0.0 refuses it.',
        'capital': 'A sentence whose first word has a capital after its first letter emits a '
                   ':exc:`DeprecationWarning`, since :meth:`str.capitalize` lowercases the rest (``iPhone`` starts '
                   'it as ``Iphone``); 2.0.0 capitalises only the first letter.',
        'property': 'Reading it emits a :exc:`DeprecationWarning`; 2.0.0 makes it private.',
    }

    #: The changes each callable's note names.
    NAMED = {
        lorem.LoremGenerator: {'pool'},
        lorem.LoremGenerator.pool: {'property'},
        lorem.LoremGenerator.gen_word: set(),
        lorem.LoremGenerator.gen_sentence: {'capital'},
        lorem.LoremGenerator.gen_paragraph: {'capital'},
        lorem.word: {'pool'},
        lorem.sentence: {'pool', 'capital'},
        lorem.paragraph: {'pool', 'capital'},
        lorem.get_word: {'pool'},
        lorem.get_sentence: {'pool', 'capital'},
        lorem.get_paragraph: {'pool', 'capital'},
    }  # type: Dict[Any, set]

    def test_notes(self) -> None:
        for target, expected in self.NAMED.items():
            doc = inspect.getdoc(target)
            with self.subTest(target=doc.splitlines()[0]):
                head, _, note = doc.partition('.. deprecated:: 1.4.0')
                self.assertNotIn('.. deprecated::', note)
                note = ' '.join(note.split('\n.. ')[0].split())
                self.assertEqual({change for change, text in self.NOTES.items() if text in note}, expected)
                self.assertFalse(any(text in ' '.join(head.split()) for text in self.NOTES.values()))


if __name__ == '__main__':
    unittest.main()
