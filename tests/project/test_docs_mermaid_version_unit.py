# -*- coding: utf-8 -*-
"""#139: :file:`docs/source/conf.py` pins the Mermaid release the diagrams render under.

Unset, ``mermaid_version`` is ``sphinxcontrib-mermaid``'s own default, so a plugin
release would change the renderer with no diff here. The pin makes a bump a deliberate
edit, to :data:`VERSION` as well as to :file:`conf.py`, after every diagram under
:file:`docs/source/` is checked against the new release.

* :class:`VersionTests` -- ``mermaid_version`` is :data:`VERSION`, an exact release.
* :class:`RenderingTests` -- ``mermaid_init_config`` sets the layout, look, sizing and
  wrapping the diagrams were drawn for, which Mermaid 12's defaults -- ELK, ``neo``,
  120px wrapping and a 120px minimum node width -- would replace on every diagram.

The source distribution ships only the changelog pages of :file:`docs/`, so there
these skip. Ported from DictDumper's.

"""

from __future__ import annotations

#: Test tier (#172): reads docs/source/conf.py, a question about the tree.
__tier__ = 'LATEST'

import ast
import pathlib
import unittest
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
SOURCE_DIR = ROOT / 'docs' / 'source'
CONF = SOURCE_DIR / 'conf.py'

#: The Mermaid release :file:`conf.py` pins.
VERSION = '12.4.1'

#: What ``mermaid_init_config`` sets for every diagram.
APPEARANCE = {'layout': 'dagre', 'look': 'classic'}
#: What ``mermaid_init_config`` sets for each diagram type.
PER_TYPE = {
    'flowchart': {'useMaxWidth': False, 'wrappingWidth': 200, 'minNodeWidth': 0},
    'state': {'useMaxWidth': False, 'wrappingWidth': 200, 'minNodeWidth': 0},
    'sequence': {'useMaxWidth': False},
}


def docs() -> None:
    """Skip the caller where the Sphinx project is missing, as in the source distribution, whose
    :file:`docs/` holds only the changelog pages."""
    if not CONF.is_file():
        raise unittest.SkipTest(f'{CONF.relative_to(ROOT).as_posix()} is not shipped in the source distribution')


def setting(name: str) -> Any:
    """The literal value :file:`conf.py` assigns to ``name`` at module level, or ``None``."""
    found = [ast.literal_eval(node.value) for node in ast.parse(CONF.read_text(encoding='utf-8')).body
             if isinstance(node, ast.Assign)
             and any(isinstance(target, ast.Name) and target.id == name for target in node.targets)]
    return found[-1] if found else None


class VersionTests(unittest.TestCase):
    """``mermaid_version`` is pinned."""

    def setUp(self) -> None:
        docs()

    def test_the_version_is_pinned(self) -> None:
        """Unset or ``latest``, the release moves without a diff here."""
        self.assertRegex(VERSION, r'^\d+\.\d+\.\d+$')
        self.assertEqual(setting('mermaid_version'), VERSION,
                         'bump conf.py and VERSION together, once every diagram is checked under the release')


class RenderingTests(unittest.TestCase):
    """``mermaid_init_config`` keeps the rendering the diagrams were drawn for."""

    def setUp(self) -> None:
        docs()
        config = setting('mermaid_init_config')
        self.config: dict[str, Any] = config if isinstance(config, dict) else {}

    def wrong(self, expected: dict[str, Any], actual: dict[str, Any], prefix: str = '') -> list[str]:
        """Each key of ``expected`` that ``actual`` lacks or sets otherwise."""
        # NB: comparing types keeps ``0`` from passing for ``False``, and the reverse.
        return [f'{prefix}{key} = {actual.get(key)!r}, not {value!r}' for key, value in expected.items()
                if type(actual.get(key)) is not type(value) or actual.get(key) != value]

    def test_dagre_and_the_classic_look_are_selected(self) -> None:
        """Without them, Mermaid 12 lays every diagram out with ELK and draws it in ``neo``."""
        self.assertEqual(self.wrong(APPEARANCE, self.config), [])

    def test_each_diagram_type_keeps_its_size_and_wrapping(self) -> None:
        """Without them, Mermaid 12 wraps flowchart and state labels at 120px and widens each node to 120px."""
        self.assertEqual([fault for kind, keys in PER_TYPE.items()
                          for fault in self.wrong(keys, self.config.get(kind) or {}, f'{kind}.')], [])

    def test_each_diagram_keeps_its_natural_size(self) -> None:
        """The plugin's own sizing fits every diagram into one 500px box as wide as the page."""
        self.assertEqual((setting('mermaid_width'), setting('mermaid_height')), ('fit-content', 'auto'))


if __name__ == '__main__':
    unittest.main()
