# -*- coding: utf-8 -*-
"""Passing a parameter after the primary input by position is deprecated, and nothing else changes (#173, #179).

The primary input is ``count`` for the module's functions and ``pool`` for :class:`lorem.LoremGenerator`; its
``gen_*`` methods have none after ``self``. A call passing a later parameter by position works as before, gives the
same seeded output, and emits one :exc:`DeprecationWarning` attributed to the caller, naming the function and each
such parameter. A keyword call, or one that does not bind, warns nothing, and :mod:`lorem` never warns on its own
behalf.

"""

#: Test tier (#172): the deprecation warning's attribution and default filters differ by interpreter.
__tier__ = 'ALL'

import inspect
import itertools
import os
import random
import re
import subprocess  # nosec B404
import sys
import typing
import unittest
import warnings
from typing import Any, Callable, Dict, List, Tuple

import lorem

islice = itertools.islice
POK = inspect.Parameter.POSITIONAL_OR_KEYWORD
KWONLY = inspect.Parameter.KEYWORD_ONLY

#: Each deprecated callable's name, as the warning names it, with its signature's parameters and their kinds.
SIGNATURES = {
    'word': (('count', POK), ('func', POK), ('args', POK), ('kwargs', POK), ('pool', KWONLY)),
    'sentence': (('count', POK), ('comma', POK), ('word_range', POK), ('pool', KWONLY)),
    'paragraph': (('count', POK), ('comma', POK), ('word_range', POK), ('sentence_range', POK), ('pool', KWONLY)),
    'get_word': (('count', POK), ('sep', POK), ('func', POK), ('args', POK), ('kwargs', POK), ('pool', POK)),
    'get_sentence': (('count', POK), ('sep', POK), ('comma', POK), ('word_range', POK), ('pool', KWONLY)),
    'get_paragraph': (('count', POK), ('sep', POK), ('comma', POK), ('word_range', POK), ('sentence_range', POK),
                      ('pool', KWONLY)),
    'LoremGenerator': (('self', POK), ('pool', POK), ('dupe', POK)),
    'LoremGenerator.gen_word': (('self', POK), ('func', POK), ('args', POK), ('kwargs', POK)),
    'LoremGenerator.gen_sentence': (('self', POK), ('comma', POK), ('word_range', POK)),
    'LoremGenerator.gen_paragraph': (('self', POK), ('comma', POK), ('word_range', POK), ('sentence_range', POK)),
}  # type: Dict[str, Tuple[Tuple[str, Any], ...]]

#: Each callable's default for every parameter that has one: a call leaving one out gets it.
DEFAULTS = {
    'word': {'count': 1, 'func': None, 'args': (), 'kwargs': {}, 'pool': lorem._TEXT},
    'sentence': {'count': 1, 'comma': (0, 2), 'word_range': (4, 8), 'pool': lorem._TEXT},
    'paragraph': {'count': 1, 'comma': (0, 2), 'word_range': (4, 8), 'sentence_range': (5, 10),
                  'pool': lorem._TEXT},
    'get_word': {'count': 1, 'sep': ' ', 'func': None, 'args': (), 'kwargs': {}, 'pool': lorem._TEXT},
    'get_sentence': {'count': 1, 'sep': ' ', 'comma': (0, 2), 'word_range': (4, 8), 'pool': lorem._TEXT},
    'get_paragraph': {'count': 1, 'sep': os.linesep, 'comma': (0, 2), 'word_range': (4, 8),
                      'sentence_range': (5, 10), 'pool': lorem._TEXT},
    'LoremGenerator': {'pool': lorem._TEXT, 'dupe': 1},
    'LoremGenerator.gen_word': {'func': None, 'args': (), 'kwargs': {}},
    'LoremGenerator.gen_sentence': {},
    'LoremGenerator.gen_paragraph': {},
}  # type: Dict[str, Dict[str, Any]]

#: How many leading parameters each callable takes by position without a warning: ``count``, or ``self`` and
#: any primary input.
KEEP = {'LoremGenerator': 2}

#: The arguments each call passes, in signature order after the primary input: every parameter a
#: :exc:`DeprecationWarning` may name, and no keyword-only one.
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


def deprecated(name: str) -> List[str]:
    """The parameters ``name`` warns for when passed by position: every one after :data:`KEEP` but keyword-only ones."""
    return [param for param, kind in SIGNATURES[name][KEEP.get(name, 1):] if kind == POK]


def target(name: str) -> Callable[..., Any]:
    """The callable ``name`` names: a module function, the class, or a method of the class."""
    value = lorem  # type: Any
    for part in name.split('.'):
        value = getattr(value, part)
    return value


def call(name: str, extra: int) -> Any:
    """Call ``name`` passing its first ``extra`` deprecated parameters by position and the rest by keyword.

    A function also takes ``count`` and the class ``pool``, by position; a method is called bound. What the call
    gives is made a list, so a generator is drawn from inside any :func:`warnings.catch_warnings` around it.

    """
    positional = ARGUMENTS[name][:extra]
    keywords = dict(zip(deprecated(name)[extra:], ARGUMENTS[name][extra:]))
    if name.startswith('LoremGenerator.'):
        generator = lorem.LoremGenerator(pool=('p', 'q', 'r'), dupe=2)
        return getattr(generator, name.split('.')[1])(*positional, **keywords)
    if name == 'LoremGenerator':
        return list(islice(lorem.LoremGenerator(('p', 'q', 'r'), *positional, **keywords)._pool, 6))
    value = target(name)(2, *positional, **keywords)
    return value if isinstance(value, str) else list(islice(value, 3))


def message(name: str, params: typing.Sequence[str]) -> str:
    """The :exc:`DeprecationWarning` ``name`` emits for ``params`` passed by position."""
    return 'passing {} to lorem.{}() by position is deprecated; lorem 2.0.0 makes {} keyword-only'.format(
        ', '.join(map(repr, params)), name, 'it' if len(params) == 1 else 'them')


class TestSignatures(unittest.TestCase):
    """Each signature is unchanged, so :func:`inspect.signature` and a type checker read the same parameters."""

    def test_parameters(self) -> None:
        for name, expected in SIGNATURES.items():
            func = target(name)
            if name == 'LoremGenerator':
                func = lorem.LoremGenerator.__init__
            with self.subTest(name=name):
                signature = inspect.signature(func)
                self.assertEqual(tuple((param.name, param.kind) for param in signature.parameters.values()),
                                 expected)
                self.assertEqual(signature, inspect.signature(inspect.unwrap(func), follow_wrapped=False))
                self.assertEqual(typing.get_type_hints(func), typing.get_type_hints(inspect.unwrap(func)))

    def test_defaults(self) -> None:
        """Each parameter's default is the one :data:`DEFAULTS` pins, so a call leaving it out gives the same."""
        self.assertEqual(set(DEFAULTS), set(SIGNATURES))
        for name, expected in DEFAULTS.items():
            func = lorem.LoremGenerator.__init__ if name == 'LoremGenerator' else target(name)
            with self.subTest(name=name):
                parameters = inspect.signature(func).parameters.values()
                self.assertEqual({param.name: param.default for param in parameters
                                  if param.default is not param.empty}, expected)

    def test_class_signature(self) -> None:
        self.assertEqual(list(inspect.signature(lorem.LoremGenerator).parameters), ['pool', 'dupe'])


class TestPositionalWarns(unittest.TestCase):
    """A parameter after the primary input passed by position warns, naming each, and changes nothing else."""

    def run_call(self, name: str, extra: int) -> Tuple[Any, int, List[warnings.WarningMessage]]:
        """Seed :mod:`random`, then :func:`call`, recording every warning."""
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            random.seed(name)
            value = call(name, extra)
            bits = random.getrandbits(32)  # nosec B311
        return value, bits, caught

    def test_warning(self) -> None:
        self.assertEqual(set(ARGUMENTS), set(SIGNATURES))
        for name, arguments in ARGUMENTS.items():
            params = deprecated(name)
            self.assertEqual(len(arguments), len(params))
            expected = self.run_call(name, 0)
            self.assertEqual(expected[2], [], 'a keyword call warns, or lorem warns on its own behalf')
            for extra in range(1, len(arguments) + 1):
                with self.subTest(name=name, extra=extra):
                    value, bits, caught = self.run_call(name, extra)
                    self.assertEqual((value, bits), expected[:2])
                    self.assertEqual([warning.category for warning in caught], [DeprecationWarning])
                    self.assertEqual(str(caught[0].message), message(name, params[:extra]))
                    self.assertTrue(os.path.samefile(caught[0].filename, __file__), caught[0].filename)

    def test_defaults_warn_nothing(self) -> None:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            for func in (lorem.word, lorem.sentence, lorem.paragraph):
                next(func())
            for func in (lorem.get_word, lorem.get_sentence, lorem.get_paragraph):
                func()
                func(3)
            generator = lorem.LoremGenerator()
            generator.gen_word()
            generator.gen_paragraph(comma=(0, 2), word_range=(4, 8), sentence_range=(5, 10))
        self.assertEqual(caught, [])

    def test_unbound_call_raises_alone(self) -> None:
        """A call that does not bind raises its :exc:`TypeError` with no warning, so ``-W error`` changes nothing."""
        # pylint: disable=too-many-function-args,redundant-keyword-arg,no-value-for-parameter
        generator = lorem.LoremGenerator()
        calls = (
            ('positional argument', lambda: lorem.get_sentence(1, ' ', (0, 2), (4, 8), ('x',))),
            ('positional argument', lambda: lorem.LoremGenerator(('x',), 1, 2)),
            ("multiple values for argument 'sep'", lambda: lorem.get_word(1, '-', sep='+')),
            ("multiple values for argument 'count'", lambda: lorem.get_word(1, '-', count=2)),
            ("multiple values for argument 'pool'", lambda: lorem.LoremGenerator(('x',), 2, pool=('y',))),
            ('unexpected keyword argument', lambda: lorem.get_sentence(1, ' ', bogus=1)),
            ('missing 1 required', lambda: generator.gen_sentence((0, 1))),
            ('missing 1 required', lambda: generator.gen_paragraph((0, 1), (1, 2))),
        )  # type: Tuple[Tuple[str, Callable[[], Any]], ...]
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            for index, (error, func) in enumerate(calls):
                with self.subTest(call=index, error=error):
                    with self.assertRaisesRegex(TypeError, error):
                        func()
            with self.assertRaises(DeprecationWarning):  # a call that binds still warns
                lorem.get_word(1, '-')

    def test_docstrings_name_the_parameters(self) -> None:
        """Each ``.. deprecated:: 1.4.0`` note's first paragraph names exactly the parameters its callable warns for."""
        note = re.compile(r'^[ \t]*\.\. deprecated:: 1\.4\.0\n\n((?:[ \t]+\S[^\n]*\n)+)', re.M)
        for name in SIGNATURES:
            with self.subTest(name=name):
                notes = note.findall(inspect.getdoc(target(name)) + '\n')
                self.assertEqual(len(notes), 1)
                named = re.findall(r'``(\w+)``', notes[0])
                self.assertEqual(named, deprecated(name))


class TestMainShowsTheWarning(unittest.TestCase):
    """Under the default filters, a call in ``__main__`` shows the warning from Python 3.7 (:pep:`565`)."""

    def test_main(self) -> None:
        code = ('import sys; sys.path.insert(0, sys.argv[1]); import lorem; print(lorem.__file__); '
                'lorem.get_word(1, "-"); lorem.get_word(count=1, sep="-")')
        root = os.path.dirname(os.path.dirname(os.path.abspath(lorem.__file__)))
        result = subprocess.run([sys.executable, '-I', '-c', code, root], stdout=subprocess.PIPE,  # nosec B603
                                stderr=subprocess.PIPE, universal_newlines=True, timeout=120, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(os.path.samefile(result.stdout.strip(), lorem.__file__))
        if sys.version_info < (3, 7):
            self.assertEqual(result.stderr, '')
            return
        # NOTE: the code's file is ``-c`` before Python 3.8, ``<string>`` from it.
        shown = r'(?:-c|<string>):1: DeprecationWarning: {}\n\Z'.format(re.escape(message('get_word', ['sep'])))
        self.assertRegex(result.stderr, '^' + shown)


if __name__ == '__main__':
    unittest.main()
