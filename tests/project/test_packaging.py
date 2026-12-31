# -*- coding: utf-8 -*-
"""What a release ships, and the files that build and describe it (#136).

* :class:`TestPyproject` -- one ``lorem`` package with ``py.typed`` and no tests, the README as the long
  description, a classifier for each Python from 3.5, and build floors each Python resolves. It needs
  :mod:`tomllib`, so it skips before 3.11.
* :class:`TestCitation` -- :file:`CITATION.cff` names ``__version__``.

"""

#: Test tier (#172): reads the packaging files; it imports lorem for its __version__ alone.
__tier__ = 'LATEST'

import operator
import os
import re
import unittest

import lorem

try:
    import tomllib  # novermin: guarded, and the tests needing it skip without it
except ImportError:  # pragma: no cover
    tomllib = None

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

#: A build requirement, one Python's setuptools floor.
FLOOR = re.compile(r"^setuptools>=(?P<floor>[\d.]+); python_version (?P<op>[<>=]=?) '(?P<python>3\.\d+)'$")
OPS = {'<': operator.lt, '<=': operator.le, '==': operator.eq, '>=': operator.ge, '>': operator.gt}
#: The newest setuptools on each Python that cannot run the newest; 61.0.0 is the first to read ``[project]``.
NEWEST = {(3, 7): '68.0.0', (3, 8): '75.3.4', (3, 9): '82.0.1'}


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


@unittest.skipIf(tomllib is None, 'tomllib needs Python 3.11')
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
        self.assertEqual(self.project['requires-python'], '>=3.5')
        self.assertEqual(self.project['readme'], {'file': 'README.md', 'content-type': 'text/markdown'})
        self.assertNotIn('readme', self.project['dynamic'])
        expected = ['Programming Language :: Python :: 3.{}'.format(minor) for minor in range(5, 16)]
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

    def test_build_floors_resolve(self):
        """Each Python from 3.5 meets one floor, which it can install where it can read ``[project]``."""
        floors = [FLOOR.match(requirement) for requirement in self.pyproject['build-system']['requires']]
        self.assertNotIn(None, floors)
        for minor in range(5, 16):
            with self.subTest(python='3.{}'.format(minor)):
                met = [version(floor.group('floor')) for floor in floors
                       if OPS[floor.group('op')]((3, minor), version(floor.group('python')))]
                self.assertEqual(len(met), 1)
                if minor >= 7:
                    self.assertGreaterEqual(met[0], (61, 0, 0))
                    self.assertLessEqual(met[0], version(NEWEST.get((3, minor), '84.1.0')))


class TestCitation(unittest.TestCase):
    """:file:`CITATION.cff` names the version ``lorem.__version__`` holds."""

    def test_version(self):
        self.assertIn('\nversion: {}\n'.format(lorem.__version__), read('CITATION.cff'))


if __name__ == '__main__':
    unittest.main()
