.. _test-coverage:

Testing a Change
----------------

What the test suite has to prove, and what a change has to bring to it.
:doc:`../testing` has the commands.

The Shape of the Suite
~~~~~~~~~~~~~~~~~~~~~~

**The suite is plain** :mod:`unittest` **and needs nothing but the standard
library**; a check that needs a third-party package skips without it, saying why. An
``ALL`` module, with every helper it imports, runs on every CI leg, the KTLO tier's
Python 3.5 included (:ref:`test-tiers`, :ref:`process`), so it is Python 3.5 syntax
-- no f-strings, no variable annotations, no ``from __future__ import annotations``.
A ``LATEST`` module runs on ``latest`` alone and may use any syntax ``latest`` parses.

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
test, put it back, and say that you did: in the pull request, or, for
:ref:`a direct change <maintenance-direct-changes>`, in its report to the coordinator.
Diff the committed fix from the merge base, with three dots, against
``origin/<base>``, the branch the change targets: a two-dot
``git diff origin/<base>`` also carries the commits the base has and the branch
lacks, as reverse deltas. The diff goes in the worktree's own git directory, so
parallel worktrees on one host never overwrite each other's. Each recipe here starts
at the worktree's top level, since ``git diff`` reads its pathspec relative to the
current directory and ``git apply`` skips the paths outside it.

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
fail-without-fix proof goes, naming the mutation. With the change committed, make
the break in a tracked file, since ``git diff`` leaves out a new one, then:

.. code-block:: shell

   cd "$(git rev-parse --show-toplevel)"
   mutation="$(git rev-parse --git-dir)/mutation.diff"
   git diff > "$mutation"
   python -m unittest tests.test_<name> -v    # must fail
   git apply -R "$mutation"
   python -m unittest tests.test_<name> -v    # must pass

The Coverage Floor and the No-Drop Gate
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

**Coverage must not drop, nor fall below its floor where one is set**, as the
``coverage`` job in :file:`.github/workflows/unit-tests.yml` checks
(:issue:`137`, :doc:`../workflows`):

*  **The floor** is ``fail_under`` in :file:`.coveragerc`'s ``[report]`` section,
   100 (:issue:`166`). The job fails a total below it.
*  **The no-drop gate** is that job's ``Compare with the base`` step, on the
   workflow's own pull request run: it measures the merge commit's first parent as
   ``test`` measured the head, and fails a lower total.

Both gate through ``Required checks passed``. **Measure coverage locally with**
``coverage run``, which reads :file:`.coveragerc`, and narrow at report time, since
its ``source = lorem`` overrides a run-time ``--include``:

.. code-block:: shell

   python -m coverage run -m unittest discover -s tests -t .
   python -m coverage report --include='lorem/*'
