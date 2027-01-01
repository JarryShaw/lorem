# -*- coding: utf-8 -*-
"""The examples in :mod:`lorem`'s docstrings run, and give what they show (#134, #140).

Each docstring example seeds :mod:`random`, so it shows its exact output, compared as :mod:`doctest` does with
whitespace normalised. The examples are looked for in every module of the package, each found in the module
defining it, and run where a reader would: with :mod:`itertools`, :mod:`random` and lorem's public names bound
(#220).

"""

from __future__ import annotations

#: Test tier (#172): lorem's documented examples, on every Python it supports.
__tier__ = 'ALL'

import doctest
import importlib
import io
import itertools
import pkgutil
import random
import unittest

import lorem


class TestDocstringExamples(unittest.TestCase):
    """Each public function shows an example, which gives what it shows."""

    def test_examples(self) -> None:
        modules = [lorem] + [importlib.import_module(f'lorem.{info.name}')
                             for info in pkgutil.iter_modules(lorem.__path__)]
        globs = {'itertools': itertools, 'random': random, **{name: getattr(lorem, name) for name in lorem.__all__}}
        tests = [test for module in modules for test in doctest.DocTestFinder().find(module, globs=globs)
                 if test.examples]
        self.assertEqual({test.name for test in tests},
                         {f'{getattr(lorem, name).__module__}.{name}' for name in lorem.__all__
                          if name != 'LoremGenerator'})
        runner = doctest.DocTestRunner(optionflags=doctest.NORMALIZE_WHITESPACE)
        for test in tests:
            with self.subTest(test=test.name):
                report = io.StringIO()
                self.assertEqual(runner.run(test, out=report.write).failed, 0, report.getvalue())


if __name__ == '__main__':
    unittest.main()
