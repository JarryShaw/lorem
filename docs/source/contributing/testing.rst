Testing
=======

What the suite has to prove, and what a change has to bring to it, is ruled on
:ref:`test-coverage`. This page has the commands.

Running the Tests
-----------------

The tests need only the standard library. On ``latest``, from the repository root with
nothing installed, this runs them all; on an older Python set ``LOREM_TEST_TIER=ALL``
(`Test Tiers`_):

.. code-block:: shell

   python -m unittest discover -s tests -t . -v

That is what every leg of Unit Tests but the coverage one runs, the KTLO tier's
included (:ref:`process`), and a leg below the tree's floor skips by name
(:ref:`ktlo-tier`); the coverage leg runs the same discovery under
``coverage run --parallel-mode`` (:doc:`workflows`). Each leg loads the test tier it
runs (`Test Tiers`_). **Assert that** :mod:`lorem`
**imports from the tree under test** --
``python -c 'import lorem; print(lorem.__file__)'`` -- since an installed copy
otherwise wins, and read the runner's own summary (``Ran N tests`` and ``OK`` or
``FAILED``) for the result, not an exit code read through a pipe.

The modules under :file:`tests/project/` are **project pins**: they read the
repository's own text -- these pages, :file:`docs/source/conf.py`,
:file:`.readthedocs.yaml` -- or drive a :file:`util/` script, or the packaging
metadata. Those importing no :mod:`lorem` are pins, whose answer does not vary by
interpreter. Each skips, naming the file, where the source distribution leaves out
what it reads. Those reading a workflow need PyYAML, the isort check isort, the
bump-version and Get Version tests packaging, the tests that measure
with :file:`util/coverage_report.py` coverage, and the tests of the Sphinx build and of
furo's and Jinja2's templates the pins of :file:`docs/requirements.txt`. Each skips
without its package, so CI runs them in Unit Tests' ``project-tests`` job, which
installs them all (:ref:`project-pins`), and a gate on any other package fails
:file:`tests/project/test_dependency_gates.py` until its tables say what installs it.

.. _test-tiers:

Test Tiers
----------

Every test module is in one of two *test tiers*, as in PyPCAPKit (:issue:`172`):
``ALL``, which every CI leg runs, and ``LATEST``, which runs on ``latest`` alone, with
the rest of the suite. :file:`tests/_tiers.py` holds the rule, and
:file:`tests/project/test_test_tiers.py` enforces it.

*  **The marker.** A module joins ``ALL`` with a module-level ``__tier__ = 'ALL'``,
   under a ``#: Test tier (#172): <reason>`` comment. It is read from the source, by
   AST or, where the running Python cannot parse the module, by its text, and never by
   importing the module. A value other than ``'ALL'`` or ``'LATEST'``, a second
   assignment, or one anywhere but at the module's top level fails.
*  **The default.** A module stating no tier is ``LATEST``, so a new module runs on
   ``latest`` until it says why every leg needs it; ``__tier__ = 'LATEST'`` records
   why one is not on every leg. A module comparing ``sys.version_info``,
   ``sys.implementation`` or the like states its tier either way. The check is
   syntactic and best-effort: :mod:`sys` under an alias, or a gate in a helper, is not
   seen, and such a module states its tier by hand.
*  **Which modules are** ``ALL``. lorem's own tests, the modules directly under
   :file:`tests/`, so each Python lorem supports runs them. A project pin gives one
   answer on every interpreter, so it is ``LATEST``, unless it tests what runs on the
   older Pythons too: the :file:`util/` scripts a KTLO leg runs, the README's examples,
   and the tier reader. An ``ALL`` module imports no ``LATEST`` one, directly or through
   a helper, so the readers they share live in a helper such as
   :file:`tests/_workflow_files.py`.

Where ``LOREM_TEST_TIER`` is ``ALL``, as on each leg off ``latest``
(:ref:`unit-tests-tiers`), the ``load_tests`` hook of :file:`tests/__init__.py` and
:file:`tests/project/__init__.py` loads the ``ALL`` modules alone, so a ``LATEST``
module is never imported there and may use any syntax ``latest`` parses. Unset or
empty, discovery loads every module, as it would without the hook, and any other
value fails the run. Naming a module bypasses the selection:
``python -m unittest tests.project.test_ci_release`` runs that ``LATEST`` module
whatever the variable says. A leg's selection runs locally as:

.. code-block:: shell

   LOREM_TEST_TIER=ALL python -m unittest discover -s tests -t . -v

So an ``ALL`` module, and what it imports from :file:`tests/`, keeps to Python 3.7
syntax. ``python tests/_tiers.py`` lists those files, and ``make vermin-ci`` checks
them with :mod:`lorem`.

Building the Documentation
--------------------------

.. code-block:: shell

   python -m pip install -r docs/requirements.txt -e .
   python -m sphinx -b html -W -n docs/source /tmp/lorem-docs

That builds nitpicky, with warnings as errors, on the pins Read the Docs installs.
``make -C docs html`` builds without either flag. :file:`docs/requirements.txt` pins
a Sphinx that needs Python 3.13 or later.

The Changelog File
------------------

:file:`CHANGELOG.md` is generated from the newest page under
:file:`docs/source/changelog/`, never edited by hand:

.. code-block:: shell

   python util/changelog_md.py            # rewrite it
   python util/changelog_md.py --check    # fail, with a diff, where it is stale
