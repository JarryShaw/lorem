.. _public-signatures:

Public Signatures
-----------------

How a public function or class of :mod:`lorem` takes its arguments: the module's
functions, :class:`~lorem.LoremGenerator` and its methods. The owner ruled on
:issue:`173` that lorem adopts DictDumper's public-signature rules, warning in a
minor release first, and on :issue:`185` that 2.0.0 enforces them.

The Rules
~~~~~~~~~

#. **The primary input stays positional, and everything after it is keyword-only**,
   so adding a parameter moves no other.
#. **A new parameter is keyword-only from the start**, so no later release has to
   deprecate passing it by position (:issue:`173`).
#. **A keyword set is closed.** An unknown keyword raises :exc:`TypeError`, never
   accepted and ignored. ``kwargs`` is data, the keywords handed to ``func``, not a
   way to pass more options to the call.

The rules give these shapes, which 2.0.0 enforces:

.. code-block:: python

   get_word(count=1, *, sep=' ', func=None, args=(), kwargs={}, pool=_TEXT)
   LoremGenerator(pool=_TEXT, *, dupe=1)
   generator.gen_sentence(*, comma, word_range)

The Primary Input
~~~~~~~~~~~~~~~~~

**The primary input is what the call is about**:

*  **A function's is** ``count``, how many words, sentences or paragraphs it makes.
   There ``pool`` is an option, keyword-only on every function but
   :func:`~lorem.get_word`, where it is the last parameter.
*  :class:`~lorem.LoremGenerator`'s **is** ``pool``, the words it is built on, as
   DictDumper's constructor takes the file it writes; ``dupe`` is an option. So
   ``LoremGenerator(words)`` stays a valid call.
*  **A** ``gen_*`` **method has none after** ``self``: it draws from the
   generator's own pool, and its parameters are the options that follow ``count``
   on the matching function.

The module's own calls already pass by keyword everything the rules make
keyword-only, so 2.0.0 changes none of them.

Incompatible Changes
~~~~~~~~~~~~~~~~~~~~

**A signature change is deprecated before it is made**, where DictDumper makes one
outright: lorem has public dependants (:ref:`process`), so a call that works keeps
working through the minor release that warns. For :issue:`173` and :issue:`185`:

*  **1.4.0 warns.** Each signature stays as it was, positional parameters included,
   for :func:`inspect.signature` and a type checker alike. A call passing a parameter
   after the primary input by position works as before and emits a
   :exc:`DeprecationWarning` naming the function and each such parameter, at the
   caller's line. So Python shows it by default for a call in ``__main__`` from 3.7
   (:pep:`565`), and under a test runner; Python 3.5 and 3.6 hide it unless warnings
   are enabled, as with ``python -W default``. A call that does not bind raises its
   :exc:`TypeError` with no warning, so ``-W error`` leaves that exception as it was.
*  **2.0.0 refuses** such a call with :exc:`TypeError` (:issue:`180`), in the major
   release that also carries the draw-model fixes and the end-of-life drop
   (:issue:`185`).

:file:`tests/test_signatures_unit.py` pins each signature, the warning and the line
it names, that a keyword call or one that does not bind warns nothing, and that each
docstring's ``deprecated`` note names the parameters its callable warns for.
