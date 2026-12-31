# -*- coding: utf-8 -*-
"""The files that build and release lorem, outside the package itself (#136).

* :class:`TestCondaRecipe` -- the conda recipe is ``noarch``, run on ``requires-python``'s floor.
* :class:`TestMakefile` -- the Makefile reads no ``.env``, and no target uploads, tags or pushes.
* :class:`TestBumpVersion` -- :file:`util/bump_version.py` keeps the ``__version__`` line, and the lines after
  it, intact however often it runs. It needs :mod:`packaging`, and skips without it.

The source distribution ships no recipe and no Makefile, so those classes skip there.

"""

import contextlib
import importlib.util
import io
import os
import shutil
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def read(*path):
    """The file at ``path`` under :data:`ROOT`, or skip the test where it is not shipped."""
    name = os.path.join(ROOT, *path)
    if not os.path.isfile(name):
        raise unittest.SkipTest('{} is not shipped in the source distribution'.format('/'.join(path)))
    with open(name, 'r', encoding='utf-8') as file:
        return file.read()


class TestCondaRecipe(unittest.TestCase):
    """:file:`conda/lorem/meta.yaml` builds one package, for every Python from ``requires-python``'s floor."""

    def test_noarch(self):
        recipe = read('conda', 'lorem', 'meta.yaml')
        self.assertRegex(recipe, r'\n  noarch: python\n')
        self.assertRegex(recipe, r'\n  run:\n    - python >=3\.11\n')


class TestMakefile(unittest.TestCase):
    """The Makefile runs on a fresh clone, and no target uploads, tags or pushes."""

    def test_publishes_nothing(self):
        makefile = read('Makefile')
        self.assertNotRegex(makefile, r'(?m)^-?include\b')
        self.assertNotRegex(makefile, r'\b(twine|upload|publish)\b|\bgit\b.*\b(push|tag)\b')


class TestBumpVersion(unittest.TestCase):
    """:file:`util/bump_version.py`, run on a copy of the module and the citation file."""

    def setUp(self):
        if importlib.util.find_spec('packaging') is None:  # pragma: no cover
            self.skipTest('util/bump_version.py needs packaging')
        spec = importlib.util.spec_from_file_location('bump_version', os.path.join(ROOT, 'util', 'bump_version.py'))
        self.script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.script)
        self.tempdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tempdir)

    def write(self, name, text):
        path = os.path.join(self.tempdir, name)
        with open(path, 'w', encoding='utf-8', newline='') as file:
            file.write(text)
        return path

    def test_bumps(self):
        for old, new in (('1.3.0', '1.3.0.post1'), ('1.3.0.post3', '1.3.0.post4'), ('1.4.0rc1', '1.4.0rc2'),
                         ('1.4.0.post1.dev2', '1.4.0.post1.dev3')):
            with self.subTest(version=old):
                self.assertEqual(self.script.bump(old), new)

    def test_runs_keep_the_file(self):
        """Each run rewrites the version line alone, with its line ending, however often it runs (#136)."""
        init = self.write('init.py', "__version__ = '1.3.0.post3'\r\n\n#: Pool.\n_TEXT = ()\n")
        citation = self.write('CITATION.cff', "cff-version: 1.2.0\nversion: 1.3.0.post3\ndate-released: '2024-06-26'\n")
        for _ in range(3):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(self.script.main(['--init', init, '--citation', citation]), 0)
        with open(init, 'r', encoding='utf-8', newline='') as file:
            self.assertEqual(file.read(), "__version__ = '1.3.0.post6'\r\n\n#: Pool.\n_TEXT = ()\n")
        with open(citation, 'r', encoding='utf-8') as file:
            self.assertRegex(file.read(), r"^cff-version: 1\.2\.0\nversion: 1\.3\.0\.post6\n"
                                          r"date-released: '\d{4}-\d{2}-\d{2}'\n$")

    def test_citation_without_version(self):
        """A citation file with no top-level ``version`` field is refused, and neither file is written."""
        init_text = "__version__ = '1.3.0.post3'\n"
        citation_text = "cff-version: 1.2.0\npreferred-citation:\n  version: 1.3.0.post3\n"
        init = self.write('init.py', init_text)
        citation = self.write('CITATION.cff', citation_text)
        with self.assertRaisesRegex(RuntimeError, r'^refusing to bump: .+ has no top-level version field$'):
            self.script.main(['--init', init, '--citation', citation])
        for path, text in ((init, init_text), (citation, citation_text)):
            with open(path, 'r', encoding='utf-8', newline='') as file:
                self.assertEqual(file.read(), text)


if __name__ == '__main__':
    unittest.main()
