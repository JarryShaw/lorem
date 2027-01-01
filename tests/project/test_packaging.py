# -*- coding: utf-8 -*-
"""What a release ships, and the files that build and describe it (#136).

* :class:`TestPyproject` -- one ``lorem`` package with ``py.typed`` and no tests, the README as the long
  description, a floor of 3.7 with a classifier for each supported Python from 3.11, and one build floor that
  reads the metadata.
* :class:`TestCitation` -- :file:`CITATION.cff` names ``__version__``.

"""

#: Test tier (#172): reads the packaging files; it imports lorem for its __version__ alone.
__tier__ = 'LATEST'

import os
import re
import tomllib
import unittest

import lorem

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

#: The build requirement, one setuptools floor for every Python.
FLOOR = re.compile(r'^setuptools>=(?P<floor>[\d.]+)$')


def version(text):
    """``text``, a dotted version, as a :obj:`tuple` of :obj:`int`."""
    return tuple(int(part) for part in text.split('.'))


def read(*path):
    """The file at ``path`` under :data:`ROOT`, or skip the test where it is not shipped."""
    name = os.path.join(ROOT, *path)
    if not os.path.isfile(name):
        raise unittest.SkipTest('{} is not shipped in the source distribution'.format('/'.join(path)))
    with open(name, 'r', encoding='utf-8') as file:
        return file.read()


class TestPyproject(unittest.TestCase):
    """:file:`pyproject.toml`."""

    def setUp(self):
        self.pyproject = tomllib.loads(read('pyproject.toml'))
        self.project = self.pyproject['project']

    def test_layout(self):
        """One package, typed; no ``py-modules``, so ``test_lorem`` is no longer installed (#132)."""
        setuptools = self.pyproject['tool']['setuptools']
        self.assertEqual(setuptools['packages'], ['lorem'])
        self.assertNotIn('py-modules', setuptools)
        self.assertEqual(setuptools['package-data'], {'lorem': ['py.typed']})
        # No per-interpreter wheel: nothing customises bdist_wheel. The sdist writes a setup.cfg of its own.
        self.assertFalse(os.path.exists(os.path.join(ROOT, 'setup.py')))
        if os.path.isfile(os.path.join(ROOT, 'setup.cfg')):
            self.assertNotIn('bdist_wheel', read('setup.cfg'))

    def test_metadata(self):
        self.assertEqual(self.project['requires-python'], '>=3.7')
        self.assertEqual(self.project['readme'], {'file': 'README.md', 'content-type': 'text/markdown'})
        self.assertNotIn('readme', self.project['dynamic'])
        expected = ['Programming Language :: Python :: 3.{}'.format(minor) for minor in range(11, 16)]
        expected += ['Programming Language :: Python :: Implementation :: ' + name for name in ('CPython', 'PyPy')]
        classifiers = self.project['classifiers']
        self.assertEqual([name for name in classifiers if name.startswith(('Programming Language :: Python :: 3.',
                                                                           'Programming Language :: Python :: Imp'))],
                         expected)
        self.assertIn('Typing :: Typed', classifiers)
        self.assertEqual(self.project['optional-dependencies']['docs'],
                         ['Sphinx>=9.0', 'furo', 'sphinx-autodoc-typehints', 'sphinxext-opengraph', 'sphinx-copybutton',
                          'sphinxcontrib-mermaid'])
        self.assertEqual(self.project['urls']['changelog'], 'https://jarryshaw.github.io/lorem/changelog.html')

    def test_build_floor_is_one_that_reads_the_metadata(self):
        """One floor, with no marker, from 77.0.1, the first setuptools to read PEP 639's ``license``, so ``[project]``
        too (61.0.0)."""
        floors = [FLOOR.match(requirement) for requirement in self.pyproject['build-system']['requires']]
        self.assertEqual(len(floors), 1)
        self.assertIsNotNone(floors[0], self.pyproject['build-system']['requires'])
        self.assertGreaterEqual(version(floors[0].group('floor')), (77, 0, 1))


class TestCitation(unittest.TestCase):
    """:file:`CITATION.cff` names the version ``lorem.__version__`` holds."""

    def test_version(self):
        self.assertIn('\nversion: {}\n'.format(lorem.__version__), read('CITATION.cff'))


if __name__ == '__main__':
    unittest.main()
