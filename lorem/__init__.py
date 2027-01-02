"""Lorem Ipsum Generator
===========================

In publishing and graphic design, lorem ipsum is a placeholder text commonly
used to demonstrate the visual form of a document or a typeface without
relying on meaningful content.

The :mod:`lorem` module provides a generic access to generating the lorem ipsum
text from its very original text::

    Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod
    tempor incididunt ut labore et dolore magna aliqua. Ut enim ad minim
    veniam, quis nostrud exercitation ullamco laboris nisi ut aliquip ex ea
    commodo consequat. Duis aute irure dolor in reprehenderit in voluptate velit
    esse cillum dolore eu fugiat nulla pariatur. Excepteur sint occaecat
    cupidatat non proident, sunt in culpa qui officia deserunt mollit anim id
    est laborum.

Usage of the :mod:`lorem` module is rather simple. Depending on your needs, the
:mod:`lorem` module provides generation of *words*, *sentences*, and
*paragraphs*.

Get Random Words
----------------

The :mod:`lorem` module provides two different ways for getting random words.

1. :func:`~lorem.iterators.word` -- iterate over random words indefinitely

   .. code-block:: python

      word(count=None, *, func=None, args=(), kwargs={}, pool=_TEXT) -> Iterator[str]

2. :func:`~lorem.strings.get_word` -- return random words

   .. code-block:: python

      get_word(count=1, *, sep=' ', func=None, args=(), kwargs={}, pool=_TEXT) -> str

Get Random Sentences
--------------------

The :mod:`lorem` module provides two different ways for getting random sentences.

1. :func:`~lorem.iterators.sentence` -- iterate over random sentences indefinitely

   .. code-block:: python

      sentence(count=None, *, comma=(0, 2), word_range=(4, 8), pool=_TEXT) -> Iterator[str]

2. :func:`~lorem.strings.get_sentence` -- return random sentences

   .. code-block:: python

      get_sentence(count=1, *, sep=' ', comma=(0, 2), word_range=(4, 8), pool=_TEXT) -> str

Get Random Paragraphs
---------------------

The :mod:`lorem` module provides two different ways for getting random paragraphs.

1. :func:`~lorem.iterators.paragraph` -- iterate over random paragraphs indefinitely

   .. code-block:: python

      paragraph(count=None, *, comma=(0, 2), word_range=(4, 8), sentence_range=(5, 10),
                pool=_TEXT) -> Iterator[str]

2. :func:`~lorem.strings.get_paragraph` -- return random paragraphs

   .. code-block:: python

      get_paragraph(count=1, *, sep=os.linesep, comma=(0, 2), word_range=(4, 8), sentence_range=(5, 10),
                    pool=_TEXT) -> str

"""
from lorem import _checks, _compat, generator, iterators, strings
from lorem.generator import LoremGenerator
from lorem.iterators import paragraph, sentence, word
from lorem.strings import get_paragraph, get_sentence, get_word

__all__ = [
    'LoremGenerator',
    'word', 'sentence', 'paragraph',
    'get_word', 'get_sentence', 'get_paragraph',
]

# Before 3.10, each hint typing.get_type_hints cannot evaluate, evaluated once (lorem._compat).
_compat.resolve_annotations(_checks, _compat, generator, iterators, strings)

# version string
__version__ = '2.0.0rc1'
