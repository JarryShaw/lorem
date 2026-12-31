# -*- coding: utf-8 -*-
"""#139: :file:`.readthedocs.yaml`, which Read the Docs builds each version from.

It builds :file:`docs/source/conf.py` on a quoted CPython version, installing
:file:`docs/requirements.txt` and then the package. Whether that Python satisfies
the pinned Sphinx comes from Sphinx's installed metadata, so that check runs where
the pinned release is installed and skips elsewhere, saying why. Which versions the
project builds, and its default branch, are settings of the Read the Docs project
that no test here can read; the file's header names that branch for ``latest`` as
``LATEST_BRANCH`` in :file:`docs/source/conf.py` does (#164).

The file is read as text, since PyYAML is not in the standard library. A source
distribution leaves it out, so each test skips there, naming it, and fails a
checkout missing it.

"""

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
CONFIG = ROOT / '.readthedocs.yaml'
REQUIREMENTS = ROOT / 'docs' / 'requirements.txt'
CONF = ROOT / 'docs' / 'source' / 'conf.py'

#: The header's ``latest`` clause, capturing the branch it names.
LATEST = re.compile(r"`latest` from the project's default branch, `([^`]+)`")

#: The ``python.install`` list: the requirements file, then the package by pip.
INSTALL = re.compile(
    r'^python:\n'
    r'  install:\n'
    r'    - requirements: (\S+)\n'
    r'    - method: pip\n'
    r'      path: \.\n', re.M)


#: Whether this tree is a source distribution, which carries ``PKG-INFO`` at its root
#: where a checkout never does.
SDIST = (ROOT / 'PKG-INFO').is_file()


def shipped(path):
    """Skip the caller in a source distribution leaving ``path`` out; fail a checkout without it."""
    if path.exists():
        return
    name = path.relative_to(ROOT).as_posix()
    if SDIST:
        raise unittest.SkipTest('{} is not shipped in the source distribution'.format(name))
    raise AssertionError('{} is missing'.format(name))


def code(text):
    """``text`` without its comment lines, which describe the keys rather than set them."""
    return '\n'.join(line for line in text.split('\n') if not line.lstrip().startswith('#')) + '\n'


class TestTheConfig(unittest.TestCase):

    def setUp(self):
        shipped(CONFIG)
        self.text = code(CONFIG.read_text(encoding='utf-8'))

    def python(self):
        match = re.search(r'^build:\n(?:  \S[^\n]*\n|    [^\n]*\n)*?    python: ([^\n]+)\n', self.text, re.M)
        self.assertIsNotNone(match, 'set build.tools.python')
        return match.group(1)

    def test_it_is_a_version_2_sphinx_build(self):
        self.assertRegex(self.text, r'(?m)^version: 2$')
        self.assertRegex(self.text, r'(?m)^build:\n  os: ubuntu-\d\d\.04$')
        match = re.search(r'(?m)^sphinx:\n  configuration: (\S+)$', self.text)
        self.assertIsNotNone(match, 'name the Sphinx configuration')
        self.assertEqual(match.group(1), 'docs/source/conf.py')
        self.assertTrue((ROOT / match.group(1)).is_file())

    def test_its_python_is_a_quoted_cpython_version(self):
        self.assertRegex(self.python(), r'\A"3\.\d+"\Z', 'quote the version, or YAML reads 3.10 as 3.1')

    def test_it_installs_the_pins_then_the_package(self):
        match = INSTALL.search(self.text)
        self.assertIsNotNone(match, 'install the requirements, then the package with pip')
        self.assertEqual(match.group(1), 'docs/requirements.txt')

    def test_its_python_satisfies_the_pinned_sphinx(self):
        shipped(REQUIREMENTS)
        try:
            # NOTE: 3.8+, and the ImportError below skips the test on an older Python.
            import importlib.metadata as metadata  # novermin  # pylint: disable=import-outside-toplevel
            from packaging.specifiers import SpecifierSet  # pylint: disable=import-outside-toplevel
            installed = metadata.metadata('Sphinx')
        except ImportError:  # importlib.metadata.PackageNotFoundError among them
            self.skipTest('Sphinx, packaging or importlib.metadata is missing, so the '
                          'Requires-Python of the Sphinx docs/requirements.txt pins is unknown')
        pin = re.search(r'(?im)^sphinx==(\S+)\s*$', REQUIREMENTS.read_text(encoding='utf-8'))
        self.assertIsNotNone(pin, 'docs/requirements.txt pins no Sphinx release')
        if installed['Version'] != pin.group(1):
            self.skipTest('Sphinx {} is installed, not the {} docs/requirements.txt pins'.format(
                installed['Version'], pin.group(1)))
        version = self.python().strip('"')
        self.assertIn(version, SpecifierSet(installed['Requires-Python']),
                      'Read the Docs cannot install Sphinx {} on Python {}'.format(pin.group(1), version))


class TestTheHeader(unittest.TestCase):

    def test_latest_is_the_branch_conf_names(self):
        shipped(CONFIG)
        shipped(CONF)
        header = []
        for line in CONFIG.read_text(encoding='utf-8').split('\n'):
            if not line.startswith('#'):
                break
            header.append(line.lstrip('#').strip())
        match = LATEST.search(' '.join(header))
        self.assertIsNotNone(match, "the header names no branch for `latest`")
        branch = re.search(r"^LATEST_BRANCH = '([^']*)'$", CONF.read_text(encoding='utf-8'), re.M)
        self.assertIsNotNone(branch, 'conf.py assigns LATEST_BRANCH no string')
        self.assertEqual(match.group(1), branch.group(1))
        self.assertEqual(match.group(1), 'develop')


if __name__ == '__main__':
    unittest.main()
