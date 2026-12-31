# -*- coding: utf-8 -*-
"""#136: the conda recipe's summary and license are :file:`pyproject.toml`'s.

The recipe's ``about.summary`` is ``project.description``, compared as written,
and its ``about.license`` the SPDX id of ``project.license``: a table naming the
license by its text, as setuptools before 77.0.1 reads it, where conda takes the
id. The source distribution ships no :file:`conda/`, so the test skips there.
Ported from DictDumper's.

"""

from __future__ import annotations

#: Test tier (#172): reads the conda recipe and pyproject.toml, a question about the tree.
__tier__ = 'LATEST'

import tomllib
import unittest

from tests.project.test_conda_links import RECIPE, ROOT, about

#: The SPDX id of each license text :file:`pyproject.toml` may give.
SPDX = {'BSD 3-Clause License': 'BSD-3-Clause'}


class AboutMetadataTests(unittest.TestCase):
    """``about.summary`` and ``about.license`` in :file:`conda/lorem/meta.yaml`."""

    def setUp(self) -> None:
        if not RECIPE.is_file():
            self.skipTest(f'{RECIPE.relative_to(ROOT).as_posix()} is not shipped in the source distribution')

    def test_summary_and_license_are_the_project_metadata(self) -> None:
        project = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))['project']
        self.assertEqual(project['license'], {'text': 'BSD 3-Clause License'})
        found = about()
        # Quoted, since YAML reads a bare ': ' as a mapping.
        self.assertEqual({key: found.get(key) for key in ('summary', 'license')},
                         {'summary': f'"{project["description"]}"', 'license': SPDX[project['license']['text']]})


if __name__ == '__main__':
    unittest.main()
