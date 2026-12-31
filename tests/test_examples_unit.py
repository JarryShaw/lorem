# -*- coding: utf-8 -*-
"""The examples in :mod:`lorem`'s docstrings and in the README run, and give what they show (#134, #140).

Each docstring example seeds :mod:`random`, so it shows its exact output, compared as :mod:`doctest` does with
whitespace normalised. The README's examples are unseeded, so each is run and its output checked against the
shape of what the README shows after it: the same number of sentences, every word from the pool.

"""

#: Test tier (#172): lorem's documented examples, on every Python it supports.
__tier__ = 'ALL'

import doctest
import io
import os
import re
import unittest
from unittest import mock

import lorem

#: The README, which the sdist ships.
README = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'README.md')
#: A Python fence, and the quoted output shown after it, if any.
FENCE = re.compile(r'^```python\n(?P<code>.*?)^```\n(?:\n(?P<shown>(?:> [^\n]*\n)+))?', re.MULTILINE | re.DOTALL)
#: A sentence lorem writes.
SENTENCE = re.compile(r'[A-Z][a-z]*(?:,? [a-z]+)*\.')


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


class TestReadmeExamples(unittest.TestCase):
    """Each Python fence in the README runs, and prints sentences shaped as the README shows."""

    def test_examples(self) -> None:
        if not os.path.isfile(README):  # pragma: no cover
            self.skipTest('README.md is not present')
        with open(README, 'r', encoding='utf-8') as file:
            fences = list(FENCE.finditer(file.read()))
        self.assertTrue(fences)
        for fence in fences:
            with self.subTest(code=fence.group('code')):
                with mock.patch('sys.stdout', new_callable=io.StringIO) as stdout:
                    exec(compile(fence.group('code'), README, 'exec'), {})  # nosec B102
                if fence.group('shown') is not None:
                    shown = ' '.join(line[2:] for line in fence.group('shown').splitlines())
                    self.assertEqual(len(SENTENCE.findall(stdout.getvalue())), len(SENTENCE.findall(shown)))
                    for text in (stdout.getvalue(), shown):
                        self.assertEqual(SENTENCE.sub('', text).strip(), '')
                        self.assertLessEqual(set(re.findall(r'[a-z]+', text.lower())), set(lorem._TEXT))


if __name__ == '__main__':
    unittest.main()
