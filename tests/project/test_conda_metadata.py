# -*- coding: utf-8 -*-
"""#136: the conda recipe's summary and license are :file:`pyproject.toml`'s.

The recipe's ``about.summary`` is ``project.description``, compared as written, its
``about.license`` the SPDX expression of ``project.license`` (#204), and its
``about.license_file`` list ``project.license-files``. The source distribution ships
no :file:`conda/`, so the test skips there. Ported from DictDumper's.

"""

from __future__ import annotations

#: Test tier (#172): reads the conda recipe and pyproject.toml, a question about the tree.
__tier__ = 'LATEST'

import re
import tomllib
import unittest

from tests.project.test_conda_links import RECIPE, ROOT, about


def license_files() -> list[str]:
    """The entries of the recipe's ``about.license_file`` list."""
    section = re.search(r'(?m)^  license_file:\n((?:    - .*\n)*)', RECIPE.read_text(encoding='utf-8'))
    return re.findall(r'(?m)^    - (\S.*)$', section.group(1)) if section else []


class AboutMetadataTests(unittest.TestCase):
    """``about.summary``, ``about.license`` and ``about.license_file`` in :file:`conda/lorem/meta.yaml`."""

    def setUp(self) -> None:
        if not RECIPE.is_file():
            self.skipTest(f'{RECIPE.relative_to(ROOT).as_posix()} is not shipped in the source distribution')
        self.project = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))['project']

    def test_summary_and_license_are_the_project_metadata(self) -> None:
        self.assertEqual(self.project['license'], 'BSD-3-Clause')
        found = about()
        # Quoted, since YAML reads a bare ': ' as a mapping.
        self.assertEqual({key: found.get(key) for key in ('summary', 'license', 'license_family')},
                         {'summary': f'"{self.project["description"]}"', 'license': self.project['license'],
                          'license_family': 'BSD'})

    def test_license_files_are_the_projects(self) -> None:
        self.assertEqual(license_files(), self.project['license-files'])
        self.assertEqual(self.project['license-files'], ['LICENSE'])


if __name__ == '__main__':
    unittest.main()
