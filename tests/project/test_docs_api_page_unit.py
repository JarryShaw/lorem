# -*- coding: utf-8 -*-
"""#220: :mod:`lorem.generator`'s API page documents ``_TEXT`` and ``LoremGenerator`` as :file:`lorem/generator.py`
defines them.

* :class:`TestTheSource` -- :file:`lorem/generator.py` binds ``_TEXT`` with an assignment under a ``#:`` comment,
  which Sphinx reads as its description, where it reads none for an import; its ``versionadded`` names 1.0.0, the
  release that first shipped ``lorem._TEXT``. Each object 2.0.0 moved out of :file:`lorem/__init__.py` opens its
  version notes on the release that first shipped it (:data:`FIRST_SHIPPED`).
* :class:`TestTheBuild` -- a scratch Sphinx project holding :file:`docs/source/lorem/generator.rst`'s module
  directive and its ``_TEXT`` and ``LoremGenerator`` entries, with :file:`docs/source/conf.py`'s autodoc options,
  shows ``_TEXT``'s own description and version note, not :class:`tuple`'s, and the class's members in source
  order, which ``member-order: bysource`` reads from the file of the class's ``__module__``. It skips without
  Sphinx.

The source distribution ships neither the API pages under :file:`docs/source/lorem/` nor :file:`docs/source/conf.py`,
so each skips there, and a checkout without them fails.

"""

from __future__ import annotations

#: Test tier (#172): reads the docs and builds a scratch Sphinx project, a question about the tree.
__tier__ = 'LATEST'

import ast
import importlib.util
import io
import pathlib
import re
import tempfile
import unittest

from tests.project.test_docs_config import CONF, ROOT, SOURCE, assignment, shipped

PAGE = SOURCE / 'lorem' / 'generator.rst'
MODULE = ROOT / 'lorem' / 'generator.py'
HAS_SPHINX = importlib.util.find_spec('sphinx') is not None
#: ``LoremGenerator``'s documented members, in the order its body defines them.
MEMBERS = ('gen_word', 'gen_sentence', 'gen_paragraph')
#: Each object 2.0.0 moved out of :file:`lorem/__init__.py`, by the module it moved to, and the release that first
#: shipped it, which its first ``versionadded`` keeps wherever it has moved (#220).
FIRST_SHIPPED = {
    ('generator', 'LoremGenerator'): '1.2.0',
    ('generator', '_TEXT'): '1.0.0',
    ('iterators', 'word'): '1.0.0',
    ('iterators', 'sentence'): '1.0.0',
    ('iterators', 'paragraph'): '1.0.0',
    ('strings', 'get_word'): '1.0.0',
    ('strings', 'get_sentence'): '1.0.0',
    ('strings', 'get_paragraph'): '1.0.0',
}
#: A ``versionadded`` directive, capturing the release it names.
VERSIONADDED = re.compile(r'(?m)^[ \t]*\.\. versionadded:: (\S+)[ \t]*$')


def comment(name: str, module: pathlib.Path = MODULE) -> str | None:
    """The ``#:`` block directly above the module-level assignment binding ``name`` in ``module``, if any.

    Each line loses its ``#:`` and one space after it, as Sphinx reads the block.
    """
    lines = module.read_text(encoding='utf-8').splitlines()
    for node in ast.parse('\n'.join(lines)).body:
        if isinstance(node, ast.Assign) and [getattr(target, 'id', None) for target in node.targets] == [name]:
            block: list[str] = []
            for line in reversed(lines[:node.lineno - 1]):
                stripped = line.strip()
                if not stripped.startswith('#:'):
                    break
                text = stripped[2:]
                block.insert(0, text[1:] if text.startswith(' ') else text)
            return '\n'.join(block) if block else None
    return None


def notes(module: pathlib.Path, name: str) -> str | None:
    """The docstring of the module-level function or class ``name`` in ``module``, or the ``#:`` block above the
    assignment binding it, if any."""
    for node in ast.parse(module.read_text(encoding='utf-8')).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name == name:
            return ast.get_docstring(node)
    return comment(name, module)


class TestTheSource(unittest.TestCase):

    def test_moved_objects_keep_their_first_release(self) -> None:
        for (module, name), release in FIRST_SHIPPED.items():
            with self.subTest(object='lorem.{}.{}'.format(module, name)):
                shipped(SOURCE / 'lorem' / '{}.rst'.format(module))
                text = notes(ROOT / 'lorem' / '{}.py'.format(module), name)
                self.assertIsNotNone(text, 'lorem/{}.py defines no documented {}'.format(module, name))
                first = VERSIONADDED.search(text or '')
                self.assertIsNotNone(first, '{} has no versionadded'.format(name))
                self.assertEqual(first.group(1) if first else None, release,
                                 '{} keeps the versionadded of the release that first shipped it'.format(name))

    def test_text_is_assigned_under_its_description(self) -> None:
        shipped(PAGE)
        self.assertRegex(PAGE.read_text(encoding='utf-8'), r'(?m)^\.\. autodata:: _TEXT$')
        description, _, notes = (comment('_TEXT') or '').partition('\n\n')
        self.assertEqual(description, 'The original lorem ipsum text pool.')
        # lorem._TEXT first shipped in 1.0.0, a release it keeps wherever it has moved (#220).
        self.assertEqual(notes, '.. versionadded:: 1.0.0')


@unittest.skipUnless(HAS_SPHINX, 'Sphinx is not installed')
class TestTheBuild(unittest.TestCase):

    def setUp(self) -> None:
        shipped(PAGE)
        shipped(CONF)

    def build(self) -> str:
        """The text builder's output for the scratch page."""
        # pylint: disable=import-outside-toplevel
        from sphinx.application import Sphinx
        from sphinx.util.docutils import docutils_namespace
        text = PAGE.read_text(encoding='utf-8')
        blocks = [re.search(r'(?m)^\.\. module:: lorem\.generator\n', text).group(0)]
        for name in ('_TEXT', 'LoremGenerator'):
            blocks.append(re.search(r'(?m)^\.\. auto\w+:: {}\n(?:[ \t]+:[^\n]*\n)*'.format(name), text).group(0))
        settings = {name: assignment(name) for name in ('autodoc_default_options', 'autoclass_content')}
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            src = root / 'src'
            src.mkdir()
            (src / 'conf.py').write_text("extensions = ['sphinx.ext.autodoc', 'sphinx.ext.napoleon']\n"
                                         + ''.join(f'{name} = {value!r}\n' for name, value in settings.items()),
                                         encoding='utf-8')
            (src / 'index.rst').write_text('API\n===\n\n' + '\n'.join(blocks), encoding='utf-8')
            warnings = io.StringIO()
            with docutils_namespace():
                app = Sphinx(str(src), str(src), str(root / 'out'), str(root / 'doctrees'), 'text',
                             confoverrides={'project': 'x'}, status=None, warning=warnings, freshenv=True)
                app.build()
            self.assertEqual(warnings.getvalue(), '')
            return (root / 'out' / 'index.txt').read_text(encoding='utf-8')

    def test_text_shows_its_own_description(self) -> None:
        built = self.build()
        self.assertIn('The original lorem ipsum text pool.', built)
        self.assertIn('Added in version 1.0.0.', built)
        self.assertNotIn('Built-in immutable sequence', built)

    def test_the_members_render_in_source_order(self) -> None:
        built = self.build()
        found = [built.find(f'{name}(') for name in MEMBERS]
        self.assertNotIn(-1, found, built)
        self.assertEqual(found, sorted(found), 'LoremGenerator lists its members out of source order')


if __name__ == '__main__':
    unittest.main()
