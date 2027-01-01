Lorem Ipsum Generator
=====================

.. module:: lorem

.. versionadded:: 1.0.0

.. versionremoved:: 1.2.0

   ``set_pool()``, which replaced the word pool of the whole module; pass ``pool``
   to each call instead.

.. versionchanged:: 1.4.0

   A package, ``lorem/``, with a ``py.typed`` marker, where it was the module
   ``lorem.py``. It imports on Python 3.5, where 1.3.0's :func:`word` signature was a
   :exc:`SyntaxError`.

.. versionchanged:: 2.0.0

   Requires Python 3.11 or later, where 1.4.0 allowed 3.5; an older Python keeps
   ``python-lorem<2``.

Each function draws its words from ``pool``, by default :data:`_TEXT`, the words of
the original passage. The ``get_*`` functions return a string; the generators they
join yield without end.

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

       click GW href "#lorem.get_word"
       click GS href "#lorem.get_sentence"
       click GP href "#lorem.get_paragraph"
       click W href "#lorem.word"
       click S href "#lorem.sentence"
       click P href "#lorem.paragraph"
       click LW href "#lorem.LoremGenerator.gen_word"
       click LS href "#lorem.LoremGenerator.gen_sentence"
       click LP href "#lorem.LoremGenerator.gen_paragraph"
       click POOL href "#lorem.LoremGenerator"

Get Random Words
----------------

.. autofunction:: word

.. autofunction:: get_word

Get Random Sentences
--------------------

.. autofunction:: sentence

.. autofunction:: get_sentence

Get Random Paragraphs
---------------------

.. autofunction:: paragraph

.. autofunction:: get_paragraph

Word Pool
---------

.. autodata:: _TEXT
   :no-value:

.. autoclass:: LoremGenerator
   :members:
