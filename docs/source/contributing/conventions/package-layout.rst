.. _package-layout:

Package Layout
--------------

Which modules of :mod:`lorem` are public, and what :file:`lorem/__init__.py` holds.
Settled on :issue:`220`, after DictDumper's layout.

*  **A module holding a public function or class is public**, and gets its own API
   page: :mod:`lorem.generator` holds :class:`~lorem.generator.LoremGenerator`,
   :mod:`lorem.iterators` :func:`~lorem.iterators.word`,
   :func:`~lorem.iterators.sentence` and :func:`~lorem.iterators.paragraph`, and
   :mod:`lorem.strings` the ``get_*`` functions. Each keeps its module as its
   ``__module__``, as DictDumper's classes do. A module holding only private helpers
   stays private: :file:`lorem/_checks.py` holds the argument checks,
   :file:`lorem/_compat.py` the ports of what a Python newer than the floor adds
   (:ref:`process`), and :file:`lorem/_pool.py` the default word pool. Modules stay
   flat, one per concern, since ``packages = ["lorem"]`` ships no subpackage.
*  :file:`lorem/__init__.py` **holds its docstring, the re-exports,** ``__all__``,
   ``__version__`` **and the call resolving each module's hints before 3.10
   alone** (:issue:`226`). Its ``__all__`` is the public modules'
   ``__all__``, so ``lorem.word`` is :func:`lorem.iterators.word`, and a pickle
   naming a public name on :mod:`lorem`, as 1.x wrote, still loads. ``__version__``
   stays a literal, which the packaging, the release workflows and :file:`util/` read
   by path.
*  **No module imports the package itself**, only its modules, by absolute name, so
   no import cycle runs through :file:`lorem/__init__.py`. :mod:`lorem.iterators`
   imports :class:`~lorem.generator.LoremGenerator` from :mod:`lorem.generator`, and
   each function's generator looks it up as it first draws, so patching
   ``lorem.iterators.LoremGenerator`` reaches every function.
*  :data:`~lorem.generator._TEXT` **is assigned under its** ``#:`` **description**,
   which Sphinx reads from an assignment but not from an import. A module taking the
   pool as a default imports it as ``_TEXT`` too, since the API page renders a
   default as its source text.

:file:`tests/test_package_unit.py` fails on a public name outside its public module
or missing from :mod:`lorem`, on a re-export list that is not the public modules'
``__all__``, on :mod:`lorem` binding a name of its own, on a module importing the
package, on a class defined outside its ``__module__``'s file, and on a function no
longer drawing through ``lorem.iterators.LoremGenerator``;
:file:`tests/project/test_docs_api_page_unit.py` on ``_TEXT`` losing its description
or the class's members rendering out of source order.
