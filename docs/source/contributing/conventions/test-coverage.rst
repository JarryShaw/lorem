.. _test-coverage:

Testing a Change
----------------

What the test suite has to prove, and what a change has to bring to it.
:doc:`../testing` has the commands.

The Shape of the Suite
~~~~~~~~~~~~~~~~~~~~~~

**The suite is plain** :mod:`unittest` **and needs nothing but the standard
library**, since every CI leg runs it, the KTLO tier's Python 3.5 included
(:ref:`process`). So a test module is Python 3.5 syntax -- no f-strings, no variable
annotations, no ``from __future__ import annotations`` -- and imports nothing from
outside the standard library; a check that needs a third-party package skips
without it, saying why.

*  **A defect gets a test that names it**: the case cites its issue, as ``(#134)`` in
   the test's docstring, and asserts the behaviour the issue asks for.
*  **A test that reads a file the source distribution leaves out skips**, naming the
   file, so the suite still passes from an unpacked sdist, which
   :file:`MANIFEST.in` decides.

Raising Coverage
~~~~~~~~~~~~~~~~

**Every change keeps or raises coverage, and each new test is shown to fail without
its fix, or to catch a named mutation where the behaviour already holds.** A test of a
fix that also passes on the unfixed tree cannot tell the fix from its absence, so it
pins nothing. For a fix, before handing the change over, take it out, run the new
test, put it back, and say that you did in the pull request. Diff the committed fix
from the merge base, with three dots, against ``origin/<base>``, the branch the change
targets: a two-dot ``git diff origin/<base>`` also carries the commits the base has
and the branch lacks, as reverse deltas.

.. code-block:: shell

   cd "$(git rev-parse --show-toplevel)"
   fix="$(git rev-parse --git-dir)/fix.diff"
   git diff origin/<base>...HEAD -- lorem/ > "$fix"
   git apply -R "$fix"
   python -m unittest tests.test_<name> -v    # must fail
   git apply "$fix"
   python -m unittest tests.test_<name> -v    # must pass

A pin under :file:`tests/project/` proves the same against the base branch's tree,
exported with ``git archive``, since what it pins is usually text rather than
:mod:`lorem`.

**A test of behaviour that already holds has no fix to take out, so it is shown to
catch a named mutation instead**: a deliberate break in what the test pins. The test
fails on the mutated tree and passes on the unmutated one. Report both runs where the
fail-without-fix proof goes, naming the mutation.

**Measure coverage with** ``coverage run``, which reads :file:`.coveragerc`, and
narrow at report time, since its ``source = lorem`` overrides a run-time
``--include``:

.. code-block:: shell

   python -m coverage run -m unittest discover -s tests -t .
   python -m coverage report --include='lorem/*'
