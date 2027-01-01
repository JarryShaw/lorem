Lorem Ipsum Generator
=====================

.. module:: lorem

.. versionadded:: 1.0.0

.. versionremoved:: 1.2.0

   ``set_pool()``, which replaced the word pool of the whole module; pass ``pool``
   to each call instead.

.. versionchanged:: 1.4.0

   A package, ``lorem/``, with a ``py.typed`` marker, where it was the module
   ``lorem.py``. It imports on Python 3.5, where 1.3.0's
   :func:`~lorem.iterators.word` signature was a :exc:`SyntaxError`.

.. versionchanged:: 2.0.0

   Requires Python 3.11 or later, where 1.4.0 allowed 3.5; an older Python keeps
   ``python-lorem<2``.

.. versionremoved:: 2.0.0

   ``lorem._TEXT``; the default pool is :data:`lorem.generator._TEXT`.

Each function draws its words from ``pool``, by default
:data:`~lorem.generator._TEXT`, the words of the original passage. The ``get_*``
functions of :mod:`~lorem.strings` return a string; the generators of
:mod:`~lorem.iterators` they join yield without end, drawing through
:class:`~lorem.generator.LoremGenerator` of :mod:`~lorem.generator`. :mod:`lorem`
re-exports every function and the class.

.. toctree::
   :maxdepth: 1

   generator
   iterators
   strings

Call Flow
---------

Each arrow runs from a function to the one it calls, or to the word pool it draws
from, and each box links to its API entry:

.. mermaid::

   flowchart TD
       accTitle: lorem call flow
       accDescr: Flowchart: get_word and word each build a LoremGenerator and call its gen_word, get_sentence and sentence call its gen_sentence, and get_paragraph and paragraph call its gen_paragraph. gen_paragraph calls gen_sentence, gen_sentence calls gen_word, and gen_word draws the next word from the generator's pool.

       GW["get_word()"] --> LW["LoremGenerator.gen_word()"]
       W["word()"] --> LW
       GS["get_sentence()"] --> LS["LoremGenerator.gen_sentence()"]
       S["sentence()"] --> LS
       GP["get_paragraph()"] --> LP["LoremGenerator.gen_paragraph()"]
       P["paragraph()"] --> LP
       LP --> LS
       LS --> LW
       LW --> POOL["word pool"]

       click GW href "strings.html#lorem.strings.get_word"
       click GS href "strings.html#lorem.strings.get_sentence"
       click GP href "strings.html#lorem.strings.get_paragraph"
       click W href "iterators.html#lorem.iterators.word"
       click S href "iterators.html#lorem.iterators.sentence"
       click P href "iterators.html#lorem.iterators.paragraph"
       click LW href "generator.html#lorem.generator.LoremGenerator.gen_word"
       click LS href "generator.html#lorem.generator.LoremGenerator.gen_sentence"
       click LP href "generator.html#lorem.generator.LoremGenerator.gen_paragraph"
       click POOL href "generator.html#lorem.generator.LoremGenerator"
