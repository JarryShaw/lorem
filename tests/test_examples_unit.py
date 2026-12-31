# -*- coding: utf-8 -*-
"""The examples in :mod:`lorem`'s docstrings run, and give what they show (#134, #140).

Each docstring example seeds :mod:`random`, so it shows its exact output, compared as :mod:`doctest` does with
whitespace normalised.

"""

#: Test tier (#172): lorem's documented examples, on every Python it supports.
__tier__ = 'ALL'

import doctest
import io
import unittest

import lorem


class TestDocstringExamples(unittest.TestCase):
    """Each public function shows an example, which gives what it shows."""

    def test_examples(self) -> None:
        tests = [test for test in doctest.DocTestFinder().find(lorem) if test.examples]
        self.assertEqual({test.name for test in tests},
                         {'lorem.' + name for name in lorem.__all__ if name != 'LoremGenerator'})
        runner = doctest.DocTestRunner(optionflags=doctest.NORMALIZE_WHITESPACE)
        for test in tests:
            with self.subTest(test=test.name):
                report = io.StringIO()
                self.assertEqual(runner.run(test, out=report.write).failed, 0, report.getvalue())


if __name__ == '__main__':
    unittest.main()
