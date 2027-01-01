# -*- coding: utf-8 -*-
"""#226: every annotated module imports ``annotations`` from :mod:`__future__`.

So each hint stays a string, which no Python evaluates as the function is defined:
``int | None`` and ``list[str]`` would raise there before 3.10 and 3.9, and
:file:`lorem/_compat.py` resolves lorem's own before 3.10. vermin evaluates no
annotation (:file:`vermin.ini`), so nothing else catches a module missing the import.
Read by AST over :data:`TREES`, each one the source distribution leaves out skipped.

"""

from __future__ import annotations

#: Test tier (#172): reads the repository's modules, a question about the tree.
__tier__ = 'LATEST'

import ast
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
#: The directories holding Python modules.
TREES = ('lorem', 'util', 'tests', 'docs')


def annotated(tree: ast.Module) -> bool:
    """Whether ``tree`` holds an annotation: a parameter's, a return's or a variable's."""
    for node in ast.walk(tree):
        if isinstance(node, ast.arg) and node.annotation is not None:
            return True
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.returns is not None:
            return True
        if isinstance(node, ast.AnnAssign):
            return True
    return False


def imports_annotations(tree: ast.Module) -> bool:
    """Whether ``tree`` imports ``annotations`` from :mod:`__future__`."""
    return any(isinstance(node, ast.ImportFrom) and node.module == '__future__'
               and any(alias.name == 'annotations' for alias in node.names) for node in tree.body)


def modules() -> list[pathlib.Path]:
    """Each module under :data:`TREES`, sorted."""
    return sorted(path for name in TREES if (ROOT / name).is_dir() for path in (ROOT / name).rglob('*.py'))


class TestTheImport(unittest.TestCase):
    """Each annotated module, and no other reading, is held to the import."""

    def test_every_annotated_module_imports_it(self) -> None:
        found = modules()
        self.assertIn(ROOT / 'lorem' / '__init__.py', found)
        missing = []
        for path in found:
            tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
            if annotated(tree) and not imports_annotations(tree):
                missing.append(path.relative_to(ROOT).as_posix())
        self.assertEqual(missing, [])

    def test_the_check_sees_each_annotation_and_the_import(self) -> None:
        """The fault case: each annotation is seen without the import, and the import only as it is written."""
        for source, has_annotation in (('def f(a: int): pass\n', True), ('def f() -> int: pass\n', True),
                                       ('def f(*a: int, **k: int): pass\n', True), ('x: int = 1\n', True),
                                       ('class C:\n    x: int\n', True), ('def f():\n    x: int = 1\n', True),
                                       ('def f(a, *b, **c): pass\nx = 1\n', False)):
            with self.subTest(source=source):
                self.assertEqual(annotated(ast.parse(source)), has_annotation)
        for source, imports in (('from __future__ import annotations\n', True),
                                ('from __future__ import division, annotations\n', True),
                                ('from __future__ import division\n', False), ('import __future__\n', False),
                                ('def f():\n    from __future__ import annotations\n', False)):
            with self.subTest(source=source):
                self.assertEqual(imports_annotations(ast.parse(source)), imports)


if __name__ == '__main__':
    unittest.main()
