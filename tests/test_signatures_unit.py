# -*- coding: utf-8 -*-
"""Every parameter after the primary input is keyword-only, so passing one by position raises (#173, #180).

The primary input is ``count`` for the module's functions and ``pool`` for :class:`lorem.LoremGenerator`; its
``gen_*`` methods have none after ``self``. 2.0.0 ends the deprecation 1.4.0 started (#179): a call passing a later
parameter by position raises :exc:`TypeError` before it draws anything, and warns nothing. Every public callable's
signature is walked as well, so a new one taking an option by position fails here.

"""

from __future__ import annotations

#: Test tier (#172): the signatures are the public contract on every interpreter, which raises the TypeError.
__tier__ = 'ALL'

import importlib.util
import inspect
import itertools
import os
import random
import re
import unittest
import warnings
from typing import Any, Callable, Dict, Tuple
from unittest import mock

import lorem
import lorem.generator

islice = itertools.islice
POK = inspect.Parameter.POSITIONAL_OR_KEYWORD
KWONLY = inspect.Parameter.KEYWORD_ONLY

#: Each public callable's name, with its signature's parameters and their kinds.
SIGNATURES = {
    'word': (('count', POK), ('func', KWONLY), ('args', KWONLY), ('kwargs', KWONLY), ('pool', KWONLY)),
    'sentence': (('count', POK), ('comma', KWONLY), ('word_range', KWONLY), ('pool', KWONLY)),
    'paragraph': (('count', POK), ('comma', KWONLY), ('word_range', KWONLY), ('sentence_range', KWONLY),
                  ('pool', KWONLY)),
    'get_word': (('count', POK), ('sep', KWONLY), ('func', KWONLY), ('args', KWONLY), ('kwargs', KWONLY),
                 ('pool', KWONLY)),
    'get_sentence': (('count', POK), ('sep', KWONLY), ('comma', KWONLY), ('word_range', KWONLY), ('pool', KWONLY)),
    'get_paragraph': (('count', POK), ('sep', KWONLY), ('comma', KWONLY), ('word_range', KWONLY),
                      ('sentence_range', KWONLY), ('pool', KWONLY)),
    'LoremGenerator': (('self', POK), ('pool', POK), ('dupe', KWONLY)),
    'LoremGenerator.gen_word': (('self', POK), ('func', KWONLY), ('args', KWONLY), ('kwargs', KWONLY)),
    'LoremGenerator.gen_sentence': (('self', POK), ('comma', KWONLY), ('word_range', KWONLY)),
    'LoremGenerator.gen_paragraph': (('self', POK), ('comma', KWONLY), ('word_range', KWONLY),
                                     ('sentence_range', KWONLY)),
}  # type: Dict[str, Tuple[Tuple[str, Any], ...]]

#: Each callable's default for every parameter that has one: a call leaving one out gets it.
DEFAULTS = {
    'word': {'count': None, 'func': None, 'args': (), 'kwargs': {}, 'pool': lorem.generator._TEXT},
    'sentence': {'count': None, 'comma': (0, 2), 'word_range': (4, 8), 'pool': lorem.generator._TEXT},
    'paragraph': {'count': None, 'comma': (0, 2), 'word_range': (4, 8), 'sentence_range': (5, 10),
                  'pool': lorem.generator._TEXT},
    'get_word': {'count': 1, 'sep': ' ', 'func': None, 'args': (), 'kwargs': {}, 'pool': lorem.generator._TEXT},
    'get_sentence': {'count': 1, 'sep': ' ', 'comma': (0, 2), 'word_range': (4, 8), 'pool': lorem.generator._TEXT},
    'get_paragraph': {'count': 1, 'sep': os.linesep, 'comma': (0, 2), 'word_range': (4, 8),
                      'sentence_range': (5, 10), 'pool': lorem.generator._TEXT},
    'LoremGenerator': {'pool': lorem.generator._TEXT, 'dupe': 1},
    'LoremGenerator.gen_word': {'func': None, 'args': (), 'kwargs': {}},
    'LoremGenerator.gen_sentence': {},
    'LoremGenerator.gen_paragraph': {},
}  # type: Dict[str, Dict[str, Any]]

#: The parameters 2.0.0 makes keyword-only, in signature order: each one 1.4.0 took by position, with a warning.
MADE_KEYWORD_ONLY = {
    'word': ('func', 'args', 'kwargs'),
    'sentence': ('comma', 'word_range'),
    'paragraph': ('comma', 'word_range', 'sentence_range'),
    'get_word': ('sep', 'func', 'args', 'kwargs', 'pool'),
    'get_sentence': ('sep', 'comma', 'word_range'),
    'get_paragraph': ('sep', 'comma', 'word_range', 'sentence_range'),
    'LoremGenerator': ('dupe',),
    'LoremGenerator.gen_word': ('func', 'args', 'kwargs'),
    'LoremGenerator.gen_sentence': ('comma', 'word_range'),
    'LoremGenerator.gen_paragraph': ('comma', 'word_range', 'sentence_range'),
}  # type: Dict[str, Tuple[str, ...]]

#: The value each call passes for each parameter of :data:`MADE_KEYWORD_ONLY`, in its order.
ARGUMENTS = {
    'word': ('upper', (), {}),
    'sentence': ((0, 1), (2, 3)),
    'paragraph': ((0, 1), (1, 2), (1, 2)),
    'get_word': ('-', 'replace', ('i', 'I'), {}, ('ab', 'ci', 'ef')),
    'get_sentence': ('|', (0, 1), (2, 3)),
    'get_paragraph': ('/', (0, 1), (1, 2), (1, 2)),
    'LoremGenerator': (2,),
    'LoremGenerator.gen_word': ('upper', (), {}),
    'LoremGenerator.gen_sentence': ((0, 1), (2, 3)),
    'LoremGenerator.gen_paragraph': ((0, 1), (1, 2), (1, 2)),
}  # type: Dict[str, Tuple[Any, ...]]


def target(name: str) -> Callable[..., Any]:
    """The callable ``name`` names: a module function, the class, or a method of the class."""
    value = lorem  # type: Any
    for part in name.split('.'):
        value = getattr(value, part)
    return value


def signed(name: str) -> Callable[..., Any]:
    """The function whose signature ``name`` has: a class's ``__init__``, or the callable itself."""
    value = target(name)
    return value.__init__ if inspect.isclass(value) else value


def public_callables() -> Dict[str, Tuple[Callable[..., Any], int]]:
    """Every public callable of :mod:`lorem`, by name, with how many leading parameters it takes by position.

    A function takes its primary input, a class's ``__init__`` takes ``self`` and the class's, a public method takes
    ``self`` alone, since a ``gen_*`` method has no primary input, and a static or class method, read bound, nothing.

    """
    found = {}  # type: Dict[str, Tuple[Callable[..., Any], int]]
    for name in lorem.__all__:
        value = getattr(lorem, name)
        if not inspect.isclass(value):
            found[name] = (value, 1)
            continue
        found[name] = (value.__init__, 2)
        for attr, member in sorted(vars(value).items()):
            if attr.startswith('_'):
                continue
            if inspect.isfunction(member):
                found['{}.{}'.format(name, attr)] = (member, 1)
            elif isinstance(member, (classmethod, staticmethod)):
                found['{}.{}'.format(name, attr)] = (getattr(value, attr), 0)
    return found


def call(name: str, extra: int) -> Any:
    """Call ``name`` passing its first ``extra`` :data:`MADE_KEYWORD_ONLY` parameters by position, the rest by keyword.

    A function also takes ``count`` and the class ``pool``, by position; a method is called bound. What the call
    gives is made a list, so a generator is drawn from inside any :func:`warnings.catch_warnings` around it.

    """
    positional = ARGUMENTS[name][:extra]
    keywords = dict(zip(MADE_KEYWORD_ONLY[name][extra:], ARGUMENTS[name][extra:]))
    if name.startswith('LoremGenerator.'):
        generator = lorem.LoremGenerator(pool=('p', 'q', 'r'), dupe=2)
        return getattr(generator, name.split('.')[1])(*positional, **keywords)
    if name == 'LoremGenerator':
        return list(islice(lorem.LoremGenerator(('p', 'q', 'r'), *positional, **keywords)._pool, 6))
    value = target(name)(2, *positional, **keywords)
    return value if isinstance(value, str) else list(islice(value, 3))


class TestSignatures(unittest.TestCase):
    """Each signature is the one pinned, read off the function itself, with no wrapper between."""

    def test_parameters(self) -> None:
        for name, expected in SIGNATURES.items():
            with self.subTest(name=name):
                signature = inspect.signature(signed(name), follow_wrapped=False)
                self.assertEqual(tuple((param.name, param.kind) for param in signature.parameters.values()),
                                 expected)

    def test_defaults(self) -> None:
        """Each parameter's default is the one :data:`DEFAULTS` pins, so a call leaving it out gives the same."""
        self.assertEqual(set(DEFAULTS), set(SIGNATURES))
        for name, expected in DEFAULTS.items():
            with self.subTest(name=name):
                parameters = inspect.signature(signed(name)).parameters.values()
                self.assertEqual({param.name: param.default for param in parameters
                                  if param.default is not param.empty}, expected)

    def test_class_signature(self) -> None:
        self.assertEqual(list(inspect.signature(lorem.LoremGenerator).parameters), ['pool', 'dupe'])

    def test_the_paragraph_separator_follows_the_os(self) -> None:
        """``get_paragraph``'s ``sep`` is :data:`os.linesep` as its module loads, which a ``'\\n'`` matches on POSIX
        alone: a second copy of the module that defines it, loaded under a fresh name with ``'\\r\\n'`` patched in,
        joins with that. A copy, not a reload, since the other tests hold this process's :mod:`lorem` objects."""
        spec = importlib.util.spec_from_file_location('lorem_linesep_copy', inspect.getfile(lorem.get_paragraph))
        self.assertIsNotNone(spec)
        second = importlib.util.module_from_spec(spec)
        with mock.patch('os.linesep', '\r\n'):
            spec.loader.exec_module(second)
        self.assertIsNot(second.get_paragraph, lorem.get_paragraph)
        self.assertEqual(inspect.signature(second.get_paragraph).parameters['sep'].default, '\r\n')
        text = second.get_paragraph(count=2)
        self.assertEqual(len(text.split('\r\n')), 2, text)
        self.assertNotIn('\n', text.replace('\r\n', ''))


class TestEveryPublicCallable(unittest.TestCase):
    """Walk every public callable's own signature: past the primary input, each parameter is keyword-only."""

    def test_options_are_keyword_only(self) -> None:
        found = public_callables()
        self.assertLessEqual(set(SIGNATURES), set(found), 'the walk misses a public callable')
        for name, (func, keep) in sorted(found.items()):
            with self.subTest(name=name):
                params = list(inspect.signature(func, follow_wrapped=False).parameters.values())
                self.assertEqual([param.kind for param in params[:keep]], [POK] * keep,
                                 'the primary input stays positional')
                self.assertEqual([param.name for param in params[keep:] if param.kind is not KWONLY], [],
                                 'a parameter after the primary input is not keyword-only')


class TestPositionalRaises(unittest.TestCase):
    """A parameter after the primary input passed by position raises :exc:`TypeError`, drawing and warning nothing."""

    def test_raises(self) -> None:
        self.assertEqual(set(ARGUMENTS), set(SIGNATURES))
        self.assertEqual(set(MADE_KEYWORD_ONLY), set(SIGNATURES))
        for name, arguments in ARGUMENTS.items():
            self.assertEqual(len(arguments), len(MADE_KEYWORD_ONLY[name]))
            for extra in range(1, len(arguments) + 1):
                with self.subTest(name=name, extra=extra):
                    random.seed(name)
                    expected = random.getrandbits(32)  # nosec B311
                    random.seed(name)
                    with warnings.catch_warnings():
                        warnings.simplefilter('error')
                        with self.assertRaisesRegex(TypeError, r'positional argument'):
                            call(name, extra)
                    self.assertEqual(random.getrandbits(32), expected, 'the call drew before it raised')  # nosec B311

    def test_keyword_calls_warn_nothing(self) -> None:
        """Each parameter passed by keyword, or left out, works and warns nothing: lorem never warns for itself."""
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            for name in ARGUMENTS:
                call(name, 0)
            for func in (lorem.word, lorem.sentence, lorem.paragraph):
                next(func())
            for func in (lorem.get_word, lorem.get_sentence, lorem.get_paragraph):
                func()
                func(3)
            generator = lorem.LoremGenerator()
            generator.gen_word()
            generator.gen_paragraph(comma=(0, 2), word_range=(4, 8), sentence_range=(5, 10))
        self.assertEqual(caught, [])

    def test_a_call_that_does_not_bind_raises(self) -> None:
        """The primary input is passed once, a required option always, and an unknown keyword never (rule 3)."""
        generator = lorem.LoremGenerator()
        calls = (
            ("multiple values for argument 'count'", lambda: lorem.get_word(1, count=2)),
            ("multiple values for argument 'pool'", lambda: lorem.LoremGenerator(('x',), pool=('y',))),
            ('unexpected keyword argument', lambda: lorem.get_sentence(count=1, bogus=1)),
            ('missing 1 required', lambda: generator.gen_sentence(comma=(0, 1))),
            ('missing 1 required', lambda: generator.gen_paragraph(comma=(0, 1), word_range=(1, 2))),
        )  # type: Tuple[Tuple[str, Callable[[], Any]], ...]
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            for index, (error, func) in enumerate(calls):
                with self.subTest(call=index, error=error):
                    with self.assertRaisesRegex(TypeError, error):
                        func()

    def test_docstrings_name_the_parameters(self) -> None:
        """Each ``.. versionchanged:: 2.0.0`` note's first paragraph names exactly what 2.0.0 makes keyword-only."""
        note = re.compile(r'^[ \t]*\.\. versionchanged:: 2\.0\.0\n\n((?:[ \t]+\S[^\n]*\n)+)', re.M)
        for name in SIGNATURES:
            with self.subTest(name=name):
                doc = inspect.getdoc(target(name)) + '\n'
                notes = note.findall(doc)
                self.assertEqual(len(notes), 1)
                self.assertIn('keyword-only', notes[0])
                self.assertEqual(re.findall(r'``(\w+)``', notes[0]), list(MADE_KEYWORD_ONLY[name]))
                self.assertNotIn('by position emits', ' '.join(doc.split()))


if __name__ == '__main__':
    unittest.main()
