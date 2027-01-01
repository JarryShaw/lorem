Strings
=======

.. module:: lorem.strings

.. versionadded:: 2.0.0

   :func:`get_word`, :func:`get_sentence` and :func:`get_paragraph` move here from
   :mod:`lorem` (:issue:`220`).

:mod:`~lorem.strings` contains the functions returning random text as one string,
a number of words, sentences or paragraphs drawn from :mod:`~lorem.iterators` and
joined by ``sep``, which :mod:`lorem` re-exports.

.. autofunction:: get_word

.. autofunction:: get_sentence

.. autofunction:: get_paragraph
