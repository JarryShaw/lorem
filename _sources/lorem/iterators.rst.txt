Iterators
=========

.. module:: lorem.iterators

.. versionadded:: 2.0.0

   :func:`word`, :func:`sentence` and :func:`paragraph` move here from :mod:`lorem`
   (:issue:`220`).

:mod:`~lorem.iterators` contains the functions yielding random text without end,
a fresh word, sentence or paragraph on every :func:`next`, which :mod:`lorem`
re-exports. :mod:`~lorem.strings` joins them into strings.

.. autofunction:: word

.. autofunction:: sentence

.. autofunction:: paragraph
