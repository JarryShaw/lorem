Generator
=========

.. module:: lorem.generator

.. versionadded:: 2.0.0

   :class:`LoremGenerator` and :data:`_TEXT` move here from :mod:`lorem` (:issue:`220`).

:mod:`~lorem.generator` contains :class:`~lorem.generator.LoremGenerator`, which
draws the words, sentences and paragraphs of every function of
:mod:`~lorem.iterators` and :mod:`~lorem.strings`, and :data:`_TEXT`, the word pool
it draws from by default. :mod:`lorem` re-exports the class.

.. autodata:: _TEXT
   :no-value:

.. autoclass:: LoremGenerator
   :members:
