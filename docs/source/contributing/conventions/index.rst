House Conventions
=================

.. important::

   The pages below record **design rulings** for :mod:`lorem`: decisions not
   derivable from the code, which a maintainer or an automated contributor would
   otherwise rediscover from a closed issue thread. Each ruling names where it was
   settled. lorem adopts DictDumper's and PyPCAPKit's conventions for 1.4.0
   (:issue:`130`), so a rule that names no issue is carried over from DictDumper's
   page of the same name.

   What each page governs:

   * :ref:`process` -- the repository rather than any of its code;
   * :ref:`documentation` -- the prose itself, on these pages and in the API
     reference, rather than any code at all;
   * :ref:`test-coverage` -- what the test suite has to prove;
   * :ref:`public-signatures` -- how a public function or class of :mod:`lorem`
     takes its arguments;
   * :ref:`package-layout` -- which modules of :mod:`lorem` are public, and what
     :file:`lorem/__init__.py` holds.

   **A ruling that stays in its thread is a ruling that gets rediscovered.** So a
   question answered in a way the code cannot express on its own -- a
   classification, a naming rule, a deliberate asymmetry -- is written onto the page
   that covers it in the same change that implements it.

.. toctree::
   :maxdepth: 1

   process
   documentation
   test-coverage
   public-signatures
   package-layout
