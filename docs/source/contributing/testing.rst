Testing
=======

What the suite has to prove, and what a change has to bring to it, is ruled on
:ref:`test-coverage`. This page has the commands.

Running the Tests
-----------------

The tests need only the standard library, so any supported Python runs them from the
repository root with nothing installed:

.. code-block:: shell

   python -m unittest discover -s tests -t . -v

That is what every CI leg runs, the KTLO tier's included (:ref:`process`). **Assert
that** :mod:`lorem` **imports from the tree under test** --
``python -c 'import lorem; print(lorem.__file__)'`` -- since an installed copy
otherwise wins, and read the runner's own summary (``Ran N tests`` and ``OK`` or
``FAILED``) for the result, not an exit code read through a pipe.

The modules under :file:`tests/project/` are **project pins**: they read the
repository's own text -- these pages, :file:`docs/source/conf.py`,
:file:`.readthedocs.yaml` -- or drive a :file:`util/` script, or the packaging
metadata. Those importing no :mod:`lorem` are pins, whose answer does not vary by
interpreter. Each skips, naming the file, where the source distribution leaves out
what it reads. Those reading a workflow need PyYAML, the isort check isort, and the
bump-version and Get Version tests packaging, and each skips without its package, so
CI runs them in Unit Tests' ``project-tests`` job, which installs all three
(:ref:`project-pins`).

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
