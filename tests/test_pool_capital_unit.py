# -*- coding: utf-8 -*-
"""2.0.0 refuses a :obj:`str` pool, keeps the word pool private, and capitalises only a sentence's first letter (#207).

1.4.0 warned for each (#187). A :obj:`str` ``pool`` raises :exc:`TypeError` on the call, wherever a pool is taken;
:class:`lorem.LoremGenerator` has no ``pool`` attribute; and a sentence's first word keeps every letter after its
first, which :meth:`str.capitalize` lowercased. lorem warns nothing, and draws through its public methods, so an
override or a patch of one is used.

2.0.0 also refuses a pool entry that is empty or whitespace only, which 1.4.0 drew as a word (#238).

"""

from __future__ import annotations

#: Test tier (#172): each is a question about lorem's behaviour, which every leg answers.
__tier__ = 'ALL'

import inspect
import itertools
import operator
import random
import re
import unittest
import warnings
from typing import Any, Callable, Dict, Iterable, Iterator, List, Tuple
from unittest import mock

import lorem
import lorem.generator

islice = itertools.islice

#: What a :obj:`str` pool raises.
STR_POOL = r'^pool must be an iterable of words, not a str$'

#: A count of each kind refused, with the error and message it raises: not an integer, below one, below zero.
NOT_AN_INTEGER = ('3', TypeError, r"^count must be an integer, not '3'$")
BELOW_ONE = (0, ValueError, r'^count must be at least 1, not 0$')
BELOW_ZERO = (-1, ValueError, r'^count must be at least 0, not -1$')

#: Each callable taking ``count``, with each kind of count it refuses.
BAD_COUNTS = {
    'word': (lorem.word, (NOT_AN_INTEGER,)),
    'sentence': (lorem.sentence, (NOT_AN_INTEGER, BELOW_ONE)),
    'paragraph': (lorem.paragraph, (NOT_AN_INTEGER, BELOW_ONE)),
    'get_word': (lorem.get_word, (NOT_AN_INTEGER, BELOW_ZERO)),
    'get_sentence': (lorem.get_sentence, (NOT_AN_INTEGER, BELOW_ZERO)),
    'get_paragraph': (lorem.get_paragraph, (NOT_AN_INTEGER, BELOW_ZERO)),
}  # type: Dict[str, Tuple[Callable[..., Any], Tuple[Tuple[Any, type, str], ...]]]

#: A call of each callable taking ``pool``, drawing from it where the count allows.
POOLED = {
    'LoremGenerator': lambda **kwargs: lorem.LoremGenerator(**kwargs).gen_word(),
    'word': lambda **kwargs: list(islice(lorem.word(count=3, **kwargs), 4)),
    'sentence': lambda **kwargs: list(islice(lorem.sentence(count=2, **kwargs), 3)),
    'paragraph': lambda **kwargs: next(lorem.paragraph(**kwargs)),
    'get_word': lambda **kwargs: lorem.get_word(count=4, **kwargs),
    'get_sentence': lambda **kwargs: lorem.get_sentence(count=2, **kwargs),
    'get_paragraph': lambda **kwargs: lorem.get_paragraph(count=2, **kwargs),
}  # type: Dict[str, Callable[..., Any]]

#: A call of each callable making sentences, each starting one with the pool's only word.
SENTENCES = {
    'get_sentence': lambda pool: lorem.get_sentence(comma=(0, 0), word_range=(1, 1), pool=pool),
    'get_paragraph': lambda pool: lorem.get_paragraph(comma=(0, 0), word_range=(1, 1), sentence_range=(1, 1),
                                                      pool=pool),
    'sentence': lambda pool: next(lorem.sentence(count=None, comma=(0, 0), word_range=(1, 1), pool=pool)),
    'paragraph': lambda pool: next(lorem.paragraph(count=None, comma=(0, 0), word_range=(1, 1),
                                                   sentence_range=(1, 1), pool=pool)),
    'gen_sentence': lambda pool: lorem.LoremGenerator(pool=pool).gen_sentence(comma=(0, 0), word_range=(1, 1)),
    'gen_paragraph': lambda pool: lorem.LoremGenerator(pool=pool).gen_paragraph(comma=(0, 0), word_range=(1, 1),
                                                                                sentence_range=(1, 1)),
}  # type: Dict[str, Callable[[List[str]], str]]


class Text(str):
    """A :obj:`str` subclass."""


def keep_order(items: List[Any]) -> None:
    """Mock :func:`random.shuffle`, leaving the pool in the order it is given."""


class TestStrPool(unittest.TestCase):
    """A :obj:`str` pool raises :exc:`TypeError` on the call, before any word is drawn, and warns nothing."""

    def test_refused(self) -> None:
        for name, call in POOLED.items():
            for pool in ('spam', '', Text('ab')):
                with self.subTest(name=name, pool=pool):
                    with warnings.catch_warnings():
                        warnings.simplefilter('error')
                        with self.assertRaisesRegex(TypeError, STR_POOL):
                            call(pool=pool)

    def test_on_the_call(self) -> None:
        """A generator raises before it is iterated, and a count that draws nothing raises too."""
        for call in (lambda: lorem.word(pool='ab'), lambda: lorem.sentence(pool='ab'),
                     lambda: lorem.paragraph(pool='ab'), lambda: lorem.word(count=0, pool='ab'),
                     lambda: lorem.get_word(count=0, pool='ab'), lambda: lorem.get_sentence(count=0, pool='ab'),
                     lambda: lorem.get_paragraph(count=(0, 0), pool='ab')):
            with self.subTest(call=call):
                with self.assertRaisesRegex(TypeError, STR_POOL):
                    call()

    def test_a_bad_count_raises_first(self) -> None:
        """Each callable checks its arguments in parameter order, so a bad ``count`` raises before a :obj:`str` pool."""
        for name, (func, counts) in BAD_COUNTS.items():
            for count, error, message in counts:
                with self.subTest(name=name, count=count):
                    with self.assertRaisesRegex(error, message):
                        func(count=count, pool='ab')

    def test_a_bad_range_raises_first(self) -> None:
        """A ``comma`` whose low bound is below 0, or a ``word_range`` or ``sentence_range`` below 1, raises before a
        :obj:`str` pool too."""
        calls = (
            ('sentence', lorem.sentence, ('comma', 'word_range')),
            ('paragraph', lorem.paragraph, ('comma', 'word_range', 'sentence_range')),
            ('get_sentence', lorem.get_sentence, ('comma', 'word_range')),
            ('get_paragraph', lorem.get_paragraph, ('comma', 'word_range', 'sentence_range')),
        )
        bad = {'comma': ((-1, 1), 0), 'word_range': ((0, 1), 1), 'sentence_range': ((0, 1), 1)}
        for name, func, params in calls:
            for param in params:
                value, least = bad[param]
                with self.subTest(name=name, param=param):
                    with self.assertRaisesRegex(ValueError, r"^{}'s low bound must be at least {}, not {}$".format(
                            param, least, value[0])):
                        func(pool='ab', **{param: value})

    def test_its_letters_as_words(self) -> None:
        """The words a :obj:`str` gave, passed as a tuple of its letters, still draw."""
        for name, call in POOLED.items():
            with self.subTest(name=name):
                self.assertTrue(call(pool=tuple('spam')))


class TestPrivatePool(unittest.TestCase):
    """:class:`lorem.LoremGenerator` has no ``pool``, and draws from its own pool, not from a ``pool`` a subclass
    defines."""

    def test_no_pool(self) -> None:
        self.assertNotIn('pool', vars(lorem.LoremGenerator))
        generator = lorem.LoremGenerator(pool=['a'])
        with self.assertRaises(AttributeError):
            generator.pool  # pylint: disable=pointless-statement
        self.assertEqual(generator.gen_word(), 'a')

    def test_a_subclass_pool_is_not_read(self) -> None:
        class Mine(lorem.LoremGenerator):
            """A ``pool`` of its own, which lorem does not read."""

            @property
            def pool(self) -> Iterator[str]:
                return itertools.repeat('mine')

        self.assertEqual(Mine(pool=['a']).gen_sentence(comma=(0, 0), word_range=(2, 2)), 'A a.')


class TestCapital(unittest.TestCase):
    """A sentence's first word has its first letter capitalised and the rest as drawn, and nothing warns."""

    def test_first_letter_only(self) -> None:
        # chr(0x1C6) capitalises to the title-case chr(0x1C5), as str.title gives it, and str.capitalize from 3.8.
        for word, start in (('iPhone', 'IPhone'), ('LOREM', 'LOREM'), ('lorem', 'Lorem'), ('Lorem', 'Lorem'),
                            ('x', 'X'), ('ip-Sum', 'Ip-Sum'), (chr(0x1C6) + 'unGla', chr(0x1C5) + 'unGla')):
            for name, call in SENTENCES.items():
                with self.subTest(word=word, name=name):
                    with warnings.catch_warnings():
                        warnings.simplefilter('error')
                        self.assertEqual(call([word]), start + '.')

    def test_first_word_only(self) -> None:
        with mock.patch('random.shuffle', keep_order):
            generator = lorem.LoremGenerator(pool=['iPhone', 'iPhone', 'macOS'])
            self.assertEqual(generator.gen_sentence(comma=(0, 0), word_range=(3, 3)), 'IPhone iPhone macOS.')

    def test_the_default_pool_as_before(self) -> None:
        """Each default word is lowercase ASCII, so capitalising its first letter is :meth:`str.capitalize`."""
        capitalise = lorem.generator._capitalise  # pylint: disable=protected-access
        for word in lorem.generator._TEXT:  # pylint: disable=protected-access
            with self.subTest(word=word):
                self.assertEqual(capitalise(word), word.capitalize())
        self.assertEqual(capitalise(''), '')


class Bang(lorem.LoremGenerator):
    """Each sentence ends in ``!``."""

    def gen_sentence(self, *, comma: Tuple[int, int], word_range: Tuple[int, int]) -> str:
        return super().gen_sentence(comma=comma, word_range=word_range)[:-1] + '!'


class Upper(lorem.LoremGenerator):
    """Each word in capitals."""

    def gen_word(self, *, func: Any = None, args: Tuple[Any, ...] = (), kwargs: Any = None) -> str:
        return super().gen_word(func=func, args=args, kwargs=kwargs or {}).upper()


class Lower(lorem.LoremGenerator):
    """Each word in lower case, which does not commute with capitalising a sentence's first."""

    def gen_word(self, *, func: Any = None, args: Tuple[Any, ...] = (), kwargs: Any = None) -> str:
        return super().gen_word(func=func, args=args, kwargs=kwargs or {}).lower()


class TestDispatch(unittest.TestCase):
    """lorem draws through the public methods, so an override or a patch is used."""

    shape = {'comma': (0, 0), 'word_range': (1, 1)}

    def test_an_overridden_sentence(self) -> None:
        self.assertEqual(Bang(pool=['a']).gen_paragraph(sentence_range=(2, 2), **self.shape), 'A! A!')

    def test_an_overridden_word(self) -> None:
        """Its first word is drawn capitalised, then changed."""
        self.assertEqual(Upper(pool=['ab']).gen_sentence(comma=(0, 0), word_range=(2, 2)), 'AB AB.')
        self.assertEqual(Upper(pool=['iPhone']).gen_sentence(**self.shape), 'IPHONE.')
        self.assertEqual(Lower(pool=['iPhone']).gen_sentence(**self.shape), 'iphone.')

    def test_each_transform_goes_through_gen_word(self) -> None:
        """``func``, and a sentence's capitalising, are passed to :meth:`gen_word`, not applied to what it returns."""
        with mock.patch.object(lorem.LoremGenerator, 'gen_word', autospec=True, return_value='w') as gen_word:
            self.assertEqual(next(lorem.word(func='upper')), 'w')
            self.assertEqual(gen_word.call_args[1], {'func': 'upper', 'args': (), 'kwargs': {}})
            self.assertEqual(lorem.get_word(count=1, func='upper'), 'w')
            self.assertEqual(gen_word.call_args[1], {'func': 'upper', 'args': (), 'kwargs': {}})
            gen_word.reset_mock()
            self.assertEqual(lorem.LoremGenerator().gen_sentence(comma=(0, 0), word_range=(2, 2)), 'w w.')
            self.assertEqual([call[1] for call in gen_word.call_args_list], [{'func': lorem.generator._capitalise}, {}])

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


class TestNoWarnings(unittest.TestCase):
    """Every 1.4.0 warning is retired, so no call warns, under ``-W error``."""

    def test_warns_nothing(self) -> None:
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            for count in (2, None):
                list(islice(lorem.word(count=count, pool=['iPhone', 'Lorem']), 5))
                list(islice(lorem.sentence(count=count, word_range=(1, 3), pool=['iPhone']), 5))
                list(islice(lorem.paragraph(count=count, sentence_range=(1, 2)), 3))
            lorem.get_word(count=3, pool=iter(['x']))
            lorem.get_sentence(count=(1, 3), pool=['LOREM'])
            lorem.get_paragraph(count=2)
            generator = lorem.LoremGenerator(pool=['p', 'Q'], dupe=2)
            generator.gen_word()
            generator.gen_sentence(comma=(0, 2), word_range=(4, 8))
            generator.gen_paragraph(comma=(0, 2), word_range=(4, 8), sentence_range=(5, 10))


class TestDocs(unittest.TestCase):
    """Each docstring's ``versionchanged:: 2.0.0`` note names what 2.0.0 changes for it, and no note warns of it."""

    #: Each change's paragraph in the note.
    NOTES = {
        'str': "Refuses a :obj:`str` ``pool`` with :exc:`TypeError`, where it drew the string's letters as words.",
        'capital': 'Capitalises only the first letter of a sentence, so ``iPhone`` starts one as ``IPhone``, where '
                   ':meth:`str.capitalize` gave ``Iphone``.',
    }

    #: The changes each callable's note names.
    NAMED = {
        lorem.LoremGenerator: {'str'},
        lorem.LoremGenerator.gen_word: set(),
        lorem.LoremGenerator.gen_sentence: {'capital'},
        lorem.LoremGenerator.gen_paragraph: {'capital'},
        lorem.word: {'str'},
        lorem.sentence: {'str', 'capital'},
        lorem.paragraph: {'str', 'capital'},
        lorem.get_word: {'str'},
        lorem.get_sentence: {'str', 'capital'},
        lorem.get_paragraph: {'str', 'capital'},
    }  # type: Dict[Any, set]

    def test_notes(self) -> None:
        for target, expected in self.NAMED.items():
            doc = inspect.getdoc(target)
            with self.subTest(target=doc.splitlines()[0]):
                _, _, note = doc.partition('.. versionchanged:: 2.0.0')
                note = ' '.join(note.split('\n.. ')[0].split())
                self.assertEqual({change for change, text in self.NOTES.items() if text in note}, expected)
                self.assertNotIn('2.0.0 refuses it', doc)
                self.assertNotIn('lowercases the rest', doc)

    def test_no_deprecation_note(self) -> None:
        for target in self.NAMED:
            with self.subTest(target=target.__qualname__):
                self.assertNotIn('.. deprecated::', inspect.getdoc(target))

    def test_the_property_is_removed(self) -> None:
        doc = ' '.join(inspect.getdoc(lorem.LoremGenerator).split())
        self.assertIn('.. versionremoved:: 2.0.0 The ``pool`` property.', doc)
        self.assertIn('TypeError: If ``pool`` is a :obj:`str`.', doc)


#: Each pool holding an entry that is empty or whitespace only, with the entry refused (#238).
BLANK = ((('',), ''), ((' ',), ' '), (('a', ''), ''), (('a', '\t'), '\t'))

#: Each kind of container, which can be read again, so a call scans it.
CONTAINERS = {
    'list': list,
    'tuple': tuple,
    'frozenset': frozenset,
    'dict': dict.fromkeys,
    'values': lambda words: dict(enumerate(words)).values(),
}  # type: Dict[str, Callable[[Tuple[str, ...]], Iterable[str]]]

#: Each function taking ``pool``: the generators, which draw on :func:`next`, and the ``get_*`` functions.
GENERATORS = {'word': lorem.word, 'sentence': lorem.sentence, 'paragraph': lorem.paragraph}
GETTERS = {'get_word': lorem.get_word, 'get_sentence': lorem.get_sentence, 'get_paragraph': lorem.get_paragraph}

#: Each draw of a :class:`lorem.LoremGenerator`.
DRAWS = {
    'gen_word': lambda generator: generator.gen_word(),
    'gen_sentence': lambda generator: generator.gen_sentence(comma=(0, 2), word_range=(4, 8)),
    'gen_paragraph': lambda generator: generator.gen_paragraph(comma=(0, 2), word_range=(4, 8),
                                                               sentence_range=(5, 10)),
}  # type: Dict[str, Callable[[lorem.LoremGenerator], str]]

#: A call of each callable taking ``pool``, and what it gives for a pool whose only word is ``b``.
ONE_WORD = {
    'LoremGenerator': (lambda pool: lorem.LoremGenerator(pool=pool).gen_word(), 'b'),
    'word': (lambda pool: next(lorem.word(pool=pool)), 'b'),
    'sentence': (lambda pool: next(lorem.sentence(comma=(0, 0), word_range=(1, 1), pool=pool)), 'B.'),
    'paragraph': (lambda pool: next(lorem.paragraph(comma=(0, 0), word_range=(1, 1), sentence_range=(1, 1),
                                                    pool=pool)), 'B.'),
    'get_word': (lambda pool: lorem.get_word(count=2, pool=pool), 'b b'),
    'get_sentence': (lambda pool: lorem.get_sentence(comma=(0, 0), word_range=(1, 1), pool=pool), 'B.'),
    'get_paragraph': (lambda pool: lorem.get_paragraph(comma=(0, 0), word_range=(1, 1), sentence_range=(1, 1),
                                                       pool=pool), 'B.'),
}  # type: Dict[str, Tuple[Callable[[Iterable[str]], str], str]]


def refusing(entry: str) -> str:
    """The message refusing ``entry``."""
    return r'^pool must hold only words, not {}$'.format(re.escape(repr(entry)))


class OneShot:
    """A sized pool that can be read only once, as its :meth:`__iter__` returns one shared iterator."""

    def __init__(self, words: Tuple[str, ...]) -> None:
        self.size = len(words)
        self.words = iter(words)

    def __len__(self) -> int:
        return self.size

    def __iter__(self) -> Iterator[str]:
        return self.words


class Noisy:
    """A sized pool that draws from :mod:`random` as it is read, so reading it twice changes seeded output."""

    def __init__(self, words: Tuple[str, ...]) -> None:
        self.words = words

    def __len__(self) -> int:
        return len(self.words)

    def __iter__(self) -> Iterator[str]:
        for word in self.words:
            random.random()  # nosec: B311
            yield word


def unread(pool: Iterable[str]) -> int:
    """How many entries of ``pool`` are left to read."""
    return operator.length_hint(pool.words if isinstance(pool, OneShot) else pool)


class TestBlankEntry(unittest.TestCase):
    """A ``pool`` entry that is empty or whitespace only raises :exc:`ValueError` where an empty pool does (#238).

    A sequence, set or mapping raises on the call, before anything is drawn. Any other pool, and a
    :class:`lorem.LoremGenerator`'s, raises on the first draw, which reads it, so a pool that can be read only once
    still draws (#206). The first draw scans the pool again, unless a ``get_*`` function drew it at once.

    """

    def test_every_callable(self) -> None:
        """The cases below take every public callable with a ``pool`` parameter."""
        found = {name for name in lorem.__all__ if 'pool' in inspect.signature(getattr(lorem, name)).parameters}
        self.assertEqual(found, set(GENERATORS) | set(GETTERS) | {'LoremGenerator'})
        self.assertEqual(set(ONE_WORD), found)

    def test_a_container_on_the_call(self) -> None:
        for name, func in dict(GENERATORS, **GETTERS).items():
            for pool, entry in BLANK:
                for kind, make in CONTAINERS.items():
                    with self.subTest(name=name, pool=pool, kind=kind):
                        random.seed(0)
                        state = random.getstate()
                        with self.assertRaisesRegex(ValueError, refusing(entry)):
                            func(pool=make(pool))
                        self.assertEqual(random.getstate(), state)

    def test_any_other_pool_on_the_first_draw(self) -> None:
        """A generator reads it on its first :func:`next`, and a ``get_*`` function within the call."""
        for pool, entry in BLANK:
            for make in (iter, OneShot):
                for name, func in GENERATORS.items():
                    with self.subTest(name=name, pool=pool, kind=make.__name__):
                        words = make(pool)
                        items = func(pool=words)
                        self.assertEqual(unread(words), len(pool))
                        with self.assertRaisesRegex(ValueError, refusing(entry)):
                            next(items)
                for name, func in GETTERS.items():
                    with self.subTest(name=name, pool=pool, kind=make.__name__):
                        random.seed(0)
                        state = random.getstate()
                        with self.assertRaisesRegex(ValueError, refusing(entry)):
                            func(pool=make(pool))
                        self.assertEqual(random.getstate(), state)

    def test_a_container_changed_after_the_call(self) -> None:
        """A generator's first :func:`next` scans the pool again, as it may have changed since the call."""
        for pool, entry in BLANK:
            for name, func in GENERATORS.items():
                with self.subTest(name=name, pool=pool):
                    words = ['a']
                    items = func(pool=words)
                    words[:] = pool
                    with self.assertRaisesRegex(ValueError, refusing(entry)):
                        next(items)

    def test_a_generator_on_its_first_draw(self) -> None:
        """:class:`lorem.LoremGenerator` reads its pool on its first draw, as it does an empty one, and each later
        draw raises the same."""
        for pool, entry in BLANK:
            for make in (list, iter, OneShot):
                for name, draw in DRAWS.items():
                    with self.subTest(name=name, pool=pool, kind=make.__name__):
                        words = make(pool)
                        generator = lorem.LoremGenerator(pool=words, dupe=2)
                        self.assertEqual(unread(words), len(pool))
                        for _ in range(2):
                            with self.assertRaisesRegex(ValueError, refusing(entry)):
                                draw(generator)

    def test_a_pool_read_once_draws(self) -> None:
        """A sized pool that can be read only once draws on every callable, since only the draw reads it."""
        for name, (call, expected) in ONE_WORD.items():
            with self.subTest(name=name):
                self.assertEqual(call(OneShot(('b',))), expected)

    def test_a_pool_drawing_random_is_read_once(self) -> None:
        """A sized pool drawing from :mod:`random` as it is read keeps its seeded output: it gives what a list gives
        after as many draws, as only the draw reads it."""
        words = ('a', 'b', 'c', 'd', 'e')
        for name, call in POOLED.items():
            with self.subTest(name=name):
                random.seed(0)
                drawn = call(pool=Noisy(words))
                random.seed(0)
                for _ in words:
                    random.random()  # nosec: B311
                self.assertEqual(drawn, call(pool=list(words)))

    def test_each_scan(self) -> None:
        """The default pool is never scanned and an iterator once, by the first draw. A list is scanned on the call
        and again by the first :func:`next` of a generator, once by a ``get_*`` function, which draws at once, and
        once by a :class:`lorem.LoremGenerator`'s first draw."""
        words = lorem.generator._TEXT  # pylint: disable=protected-access
        lists = dict.fromkeys(GENERATORS, (1, 1))
        lists.update(dict.fromkeys(GETTERS, (1, 0)), LoremGenerator=(0, 1))
        self.assertEqual(set(lists), set(POOLED))
        for name, call in POOLED.items():
            for kind, make, scans in (('default', None, (0, 0)), ('list', list, lists[name]), ('iter', iter, (0, 1))):
                with self.subTest(name=name, pool=kind):
                    with mock.patch('lorem._checks._check_words') as on_call, \
                            mock.patch('lorem.generator._check_words') as on_draw:
                        call(**({} if make is None else {'pool': make(words)}))
                    self.assertEqual((on_call.call_count, on_draw.call_count), scans)

    def test_words_still_draw(self) -> None:
        """A space inside an entry, and the default pool, draw as before; an entry that is not a :obj:`str` is
        left for ``func``, beside a blank one still refused."""
        self.assertEqual(lorem.get_word(count=2, pool=['a b']), 'a b a b')
        self.assertEqual(lorem.get_sentence(comma=(0, 0), word_range=(2, 2), pool=iter(['a b'])), 'A b a b.')
        self.assertEqual(next(lorem.word(pool=('a b',))), 'a b')
        self.assertEqual(lorem.LoremGenerator(pool=['a b']).gen_word(), 'a b')
        for name, call in POOLED.items():
            with self.subTest(name=name):
                self.assertTrue(call())
        self.assertEqual(lorem.get_word(count=2, func=str, pool=[7]), '7 7')  # type: ignore[list-item]
        drawn = lorem.get_word(count=2, sep='|', func=str, pool=[7, 'a b'])  # type: ignore[list-item]
        self.assertEqual(set(drawn.split('|')), {'7', 'a b'})
        with self.assertRaisesRegex(ValueError, refusing(' ')):
            lorem.get_word(func=str, pool=[7, ' '])  # type: ignore[list-item]

    def test_a_zero_count_reads_no_pool(self) -> None:
        """A call that draws nothing raises nothing, as for an empty pool."""
        self.assertEqual(list(itertools.islice(lorem.word(count=0, pool=['']), 1)), [])
        for name, func in GETTERS.items():
            with self.subTest(name=name):
                self.assertEqual(func(count=0, pool=['']), '')

    def test_documented(self) -> None:
        """Each ``pool`` says it, and each callable's ``versionchanged:: 2.0.0`` note names the refusal."""
        notes = dict.fromkeys(list(GENERATORS.values()) + list(GETTERS.values()),
                              'Refuses an empty or whitespace-only ``pool`` entry with :exc:`ValueError`')
        notes.update(dict.fromkeys((lorem.LoremGenerator.gen_word, lorem.LoremGenerator.gen_sentence,
                                    lorem.LoremGenerator.gen_paragraph),
                                   'Raises :exc:`ValueError` for an empty or whitespace-only entry in the word pool'))
        for target, text in notes.items():
            doc = inspect.getdoc(target)
            with self.subTest(target=target.__qualname__):
                _, _, note = doc.partition('.. versionchanged:: 2.0.0')
                self.assertIn(text, ' '.join(note.split('\n.. ')[0].split()))
                self.assertIn('an empty or whitespace-only entry', ' '.join(doc.partition('Raises:')[2].split()))
        for target in list(GENERATORS.values()) + list(GETTERS.values()) + [lorem.LoremGenerator]:
            with self.subTest(target=target.__qualname__):
                self.assertIn('pool: List of words to be used as random word pool, none of them empty or whitespace '
                              'only.', ' '.join(inspect.getdoc(target).split()))


if __name__ == '__main__':
    unittest.main()
