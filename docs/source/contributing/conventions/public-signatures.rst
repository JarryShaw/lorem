.. _public-signatures:

Public Signatures
-----------------

How a public function or class of :mod:`lorem` takes its arguments: the module's
functions, :class:`~lorem.generator.LoremGenerator` and its methods. The owner
ruled on :issue:`173` that lorem adopts DictDumper's public-signature rules,
warning in a minor release first, and on :issue:`185` that 2.0.0 enforces them.

The Rules
~~~~~~~~~

#. **The primary input stays positional, and everything after it is keyword-only**,
   so adding a parameter moves no other.
#. **A new parameter is keyword-only from the start**, so no later release has to
   deprecate passing it by position (:issue:`173`).
#. **A keyword set is closed.** An unknown keyword raises :exc:`TypeError`, never
   accepted and ignored. ``kwargs`` is data, the keywords handed to ``func``, not a
   way to pass more options to the call.

The rules give these shapes:

.. code-block:: python

   get_word(count=1, *, sep=' ', func=None, args=(), kwargs={}, pool=_TEXT)
   LoremGenerator(pool=_TEXT, *, dupe=1)
   generator.gen_sentence(*, comma, word_range)

The Primary Input
~~~~~~~~~~~~~~~~~

**The primary input is what the call is about**:

*  **A function's is** ``count``, how many words, sentences or paragraphs it makes.
   ``pool`` is an option there, like every parameter after ``count``.
*  :class:`~lorem.generator.LoremGenerator`'s **is** ``pool``, the words it is built
   on, as DictDumper's constructor takes the file it writes; ``dupe`` is an option.
   So ``LoremGenerator(words)`` stays a valid call.
*  **A** ``gen_*`` **method has none after** ``self``: it draws from the
   generator's own pool, and its parameters are the options that follow ``count``
   on the matching function.

Incompatible Changes
~~~~~~~~~~~~~~~~~~~~

**A signature change is deprecated before it is made**, where DictDumper makes one
outright: lorem has public dependants (:ref:`process`), so a call that works keeps
working through the minor release that warns. For :issue:`173` and :issue:`185`:

*  **1.4.0 warned** (:issue:`179`): a call passing a parameter after the primary
   input by position worked as before and emitted a :exc:`DeprecationWarning`
   naming the function and each such parameter, at the caller's line.
*  **2.0.0 refuses** such a call with :exc:`TypeError` (:issue:`180`), in the major
   release that also carries the draw-model fixes and the end-of-life drop
   (:issue:`185`). Each signature takes those parameters keyword-only, so Python
   raises the error before the call draws anything, and warns nothing.

:file:`tests/test_signatures_unit.py` pins each signature and the :exc:`TypeError`
a call passing a parameter after the primary input by position raises, and that
each docstring's ``versionchanged`` note names the parameters 2.0.0 makes
keyword-only. It also walks the signature of every public callable, so a new one
taking such a parameter by position fails there.
