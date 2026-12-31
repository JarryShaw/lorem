# -*- coding: utf-8 -*-
"""#163: the *Contributing* pages' structure.

* :class:`TestConventionPages` -- each page under
  :file:`docs/source/contributing/conventions/` defines the ``.. _label:`` of its own
  name, alone of the pages, and both the index's toctree and its list of what each
  page governs name it.
* :class:`TestRootToctree` -- the root document's *Contributing* toctree lists every
  page under :file:`docs/source/contributing/` that no other toctree lists.

Ported from DictDumper's :file:`tests/project/test_contributing_pages.py`
(DictDumper#148). The Docs build runs ``-W -n``, which already fails a dangling
reference and a page no toctree lists; these check what a build does not, such as a
page listed in the wrong toctree. The source distribution ships none of these pages,
so there every check skips, and a checkout missing them fails.

"""

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'docs' / 'source'
PAGES = SOURCE / 'contributing'
CONVENTIONS = PAGES / 'conventions'
#: Whether this tree is a source distribution, which carries ``PKG-INFO`` at its root.
SDIST = (ROOT / 'PKG-INFO').is_file()


def shipped():
    """Skip the caller where :file:`docs/source/contributing` is missing in the source distribution; fail a
    checkout without it."""
    if PAGES.is_dir():
        return
    name = PAGES.relative_to(ROOT).as_posix()
    if SDIST:
        raise unittest.SkipTest('{} is not shipped in the source distribution'.format(name))
    raise AssertionError('{} is missing'.format(name))


def toctree(path, caption=None):
    """The entries of the toctree in ``path``, the one with ``caption`` where given."""
    text = path.read_text(encoding='utf-8')
    for block in re.finditer(r'^\.\. toctree::\n((?:   .*\n|\n)+)', text, re.MULTILINE):
        body = block.group(1)
        if caption is not None and '   :caption: {}\n'.format(caption) not in body:
            continue
        return [line.strip() for line in body.splitlines() if line.strip() and not line.strip().startswith(':')]
    captioned = ' captioned {!r}'.format(caption) if caption else ''
    raise AssertionError('{} has no toctree{}'.format(path.relative_to(ROOT).as_posix(), captioned))


def labels(path):
    """The ``.. _label:`` targets ``path`` defines."""
    return re.findall(r'^\.\. _([\w-]+):$', path.read_text(encoding='utf-8'), re.MULTILINE)


def unlisted(root, conventions, pages):
    """The pages, relative to :data:`SOURCE` and without a suffix, that the toctrees list wrongly.

    ``root`` and ``conventions`` are the entries of the root's *Contributing* toctree
    and of the conventions index's; ``pages`` every page under :data:`PAGES`. The
    answer is a pair: the pages the root should list and does not, and the entries it
    lists that it should not.

    """
    nested = {'contributing/conventions/{}'.format(entry) for entry in conventions}
    wanted = set(pages) - nested
    return sorted(wanted - set(root)), sorted(set(root) - wanted)


class TestConventionPages(unittest.TestCase):

    def setUp(self):
        shipped()
        self.assertTrue(CONVENTIONS.is_dir(), '{} is missing'.format(CONVENTIONS.relative_to(ROOT)))
        self.pages = sorted(path.stem for path in CONVENTIONS.glob('*.rst') if path.stem != 'index')
        self.assertTrue(self.pages, 'no conventions page found, so these checks check nothing')

    def test_each_page_defines_its_own_label_alone(self):
        for page in self.pages:
            with self.subTest(page=page):
                owners = [path.stem for path in sorted(PAGES.rglob('*.rst')) if page in labels(path)]
                self.assertEqual(owners, [page])

    def test_the_index_lists_each_page(self):
        index = CONVENTIONS / 'index.rst'
        self.assertEqual(sorted(toctree(index)), self.pages)
        governs = re.findall(r'^   \* :ref:`([\w-]+)` -- ', index.read_text(encoding='utf-8'), re.MULTILINE)
        self.assertEqual(sorted(governs), self.pages)


class TestRootToctree(unittest.TestCase):

    def setUp(self):
        shipped()
        self.root = toctree(SOURCE / 'index.rst', 'Contributing')
        self.conventions = toctree(CONVENTIONS / 'index.rst')
        self.pages = [path.relative_to(SOURCE).with_suffix('').as_posix() for path in PAGES.rglob('*.rst')]

    def test_it_lists_every_contributing_page(self):
        self.assertEqual(unlisted(self.root, self.conventions, self.pages), ([], []))

    def test_a_page_listed_wrongly_is_caught(self):
        self.assertIn('contributing/workflows', self.root)
        dropped = [entry for entry in self.root if entry != 'contributing/workflows']
        self.assertEqual(unlisted(dropped, self.conventions, self.pages), (['contributing/workflows'], []))
        nested = self.root + ['contributing/conventions/process']
        self.assertEqual(unlisted(nested, self.conventions, self.pages), ([], ['contributing/conventions/process']))


if __name__ == '__main__':
    unittest.main()
