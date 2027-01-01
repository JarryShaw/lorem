.. The root document carries the root ``toctree`` directives, which populate the
   global sidebar on every page.

======================================
lorem - Pythonic Lorem Ipsum Generator
======================================

lorem is an open source Python library that generates lorem ipsum placeholder
text -- words, sentences and paragraphs -- from the words of the original passage,
or from a word pool of your own.

.. important::

   lorem supports **Python 3.7** or later. CI blocks on the Pythons that are not
   end-of-life and runs the older ones as non-blocking legs (:ref:`process`). A
   source build needs Python 3.10 or later, so 3.7 to 3.9 install the wheel.

.. .. contents::
..    :depth: 2
..    :local:

.. toctree::
   :maxdepth: 1
   :caption: API Reference
   :hidden:

   lorem/index

.. toctree::
   :maxdepth: 1
   :caption: Changelog
   :hidden:

   changelog

.. toctree::
   :maxdepth: 1
   :caption: Contributing
   :hidden:

   contributing/testing
   contributing/conventions/index
   contributing/releasing
   contributing/workflows
   contributing/maintenance

About
=====

In publishing and graphic design, lorem ipsum is a placeholder text commonly used
to demonstrate the visual form of a document or a typeface without relying on
meaningful content. :mod:`lorem` draws its words from the original passage:

.. code-block:: text

   Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod
   tempor incididunt ut labore et dolore magna aliqua. Ut enim ad minim
   veniam, quis nostrud exercitation ullamco laboris nisi ut aliquip ex ea
   commodo consequat. Duis aute irure dolor in reprehenderit in voluptate velit
   esse cillum dolore eu fugiat nulla pariatur. Excepteur sint occaecat
   cupidatat non proident, sunt in culpa qui officia deserunt mollit anim id
   est laborum.

Each kind of text has a generator, which yields without end, and a function that
joins a number of them into one string:

.. list-table::
   :header-rows: 1

   * - Text
     - Generator
     - String
   * - words
     - :func:`~lorem.iterators.word`
     - :func:`~lorem.strings.get_word`
   * - sentences
     - :func:`~lorem.iterators.sentence`
     - :func:`~lorem.strings.get_sentence`
   * - paragraphs
     - :func:`~lorem.iterators.paragraph`
     - :func:`~lorem.strings.get_paragraph`

.. code-block:: python

   import itertools
   import lorem

   lorem.get_sentence(count=2)                            # two sentences, joined by a space
   lorem.get_word(count=(3, 5), func='upper')             # three to five upper-cased words
   list(itertools.islice(lorem.paragraph(), 3))           # three paragraphs, each drawn afresh
   lorem.get_word(count=4, pool=['spam', 'ham', 'eggs'])  # words of your own

How the functions build on each other is drawn on :doc:`lorem/index`.

Installation
============

Install the current version from PyPI:

.. code-block:: shell

   pip install python-lorem

Or the development version from the repository's ``develop`` branch (a plain
clone is the released ``main``):

.. code-block:: shell

   git clone -b develop https://github.com/JarryShaw/lorem.git
   cd lorem
   pip install -e .

From conda:

.. code-block:: shell

   conda install -c jarryshaw lorem

On a Python older than 3.7, pin the 1.x line, whose 1.4.x releases get security
fixes only:

.. code-block:: shell

   pip install "python-lorem<2"

.. _extras:

Extras
------

The extras are for working on :mod:`lorem` itself, installed from a clone as
``pip install -e '.[docs]'``:

.. list-table::
   :header-rows: 1
   :widths: 14 40 46

   * - Extra
     - Installs
     - For
   * - ``docs``
     - ``Sphinx>=9.0``, ``furo``, ``sphinx-autodoc-typehints``,
       ``sphinxext-opengraph``, ``sphinx-copybutton`` and ``sphinxcontrib-mermaid``
     - building these docs

The test suite needs nothing beyond the standard library (:doc:`contributing/testing`).

Indices and Tables
==================

* :ref:`genindex`
* :ref:`modindex`
* :ref:`search`
