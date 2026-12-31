# -*- coding: utf-8 -*-
"""#165: ``make isort`` reorders nothing, on any line of its recipe.

Lint runs no isort, so an import ``make isort`` would move fails here instead. Each recipe line of the
:file:`Makefile`'s ``isort:`` target runs as ``python -m isort --check-only`` with that line's own flags and paths,
read from the Makefile and expanded as bash expands them (:func:`arguments`), so the check cannot drift from the
target. isort reads the rest of its settings from ``[tool.isort]`` in :file:`pyproject.toml`, as the target does.

The fault cases: each line's command fails on a module whose imports it would reorder, and
:class:`TestTheRecipeReader` fails a line it cannot expand rather than run something else.

The check needs isort, and skips without it, which only the Project tests job and the gate install. The source
distribution ships no :file:`Makefile`, so there it skips too.

"""

import glob
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MAKEFILE = os.path.join(ROOT, 'Makefile')
#: The target whose recipe lines are checked.
TARGET = 'isort'
#: How each of its lines starts: the prefix CI empties with ``RUN=``, then isort.
COMMAND = '$(RUN) isort '

#: One shell word: quoted and bare runs, with no space between them.
WORD = re.compile(r'''(?:'[^']*'|"[^"]*"|[^\s'"])+''')
#: Words separated by spaces, and nothing else, such as an unbalanced quote.
WORDS = re.compile(r'\s*(?:{}(?:\s+|$))*'.format(WORD.pattern))
#: One run of a word: single-quoted, double-quoted or bare, by group.
RUN = re.compile(r''''([^']*)'|"([^"]*)"|([^'"]+)''')
#: What a bare run may not hold: expansion and shell syntax :func:`arguments` does not perform. A double-quoted
#: run may not hold ``$``, a backquote or a backslash.
UNEXPANDED = re.compile(r'[$`\\;&|<>(){}~#]')
#: The characters bash expands a bare word's pathname by.
GLOB = re.compile(r'[*?[]')


def recipe(text, target):
    """The recipe lines of ``target`` in Makefile ``text``, as ``(number, line)`` from 1, without their tab.

    A recipe line starts with a tab and follows the ``target:`` line, another recipe line, a blank line or a
    comment, which make reads past; the first other line ends the recipe. ``target:`` must be the whole line, so
    neither a ``.PHONY`` line nor a target with prerequisites is taken for it.

    """
    found = []
    inside = False
    for number, line in enumerate(text.splitlines(), 1):
        if line == '{}:'.format(target):
            inside = True
        elif inside and line.startswith('\t'):
            found.append((number, line[1:]))
        elif inside and line.strip() and not line.lstrip().startswith('#'):
            break
    return found


def arguments(line, root=ROOT):
    """isort's arguments on recipe ``line``, unquoted, each glob expanded as bash expands it under ``root``:
    sorted, without dot files. Fails on what it does not expand.

    """
    if not line.startswith(COMMAND):
        raise AssertionError('{!r} does not start with {!r}, the command this test runs'.format(line, COMMAND))
    rest = line[len(COMMAND):]
    if WORDS.fullmatch(rest) is None:
        raise AssertionError('{!r} does not split into shell words, as an unbalanced quote does not'.format(line))

    found = []
    for word in WORD.findall(rest):
        runs = [(match.lastindex, match.group(match.lastindex)) for match in RUN.finditer(word)]
        if any((kind == 3 and UNEXPANDED.search(text)) or (kind == 2 and re.search(r'[$`\\]', text))
               for kind, text in runs):
            raise AssertionError('{!r} needs expanding that this test does not do, so it cannot run {!r} as make '
                                 'does'.format(word, line))
        if not any(kind == 3 and GLOB.search(text) for kind, text in runs):
            found.append(''.join(text for _, text in runs))
            continue
        if len(runs) > 1:
            raise AssertionError('{!r} quotes part of a glob, which this test does not expand'.format(word))
        matches = sorted(os.path.relpath(path, root) for path in glob.glob(os.path.join(glob.escape(root), word)))
        if not matches:
            raise AssertionError('{!r} matches nothing under {}, so bash would pass it to isort as it is'.format(
                word, root))
        found.extend(matches)
    return found


def check(line, *extra):
    """Recipe ``line`` as ``python -m isort --check-only``, from the root as make runs it, ``extra`` appended."""
    return subprocess.run([sys.executable, '-m', 'isort', '--check-only'] + arguments(line) + list(extra),
                          cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True,
                          timeout=120, check=False)


@unittest.skipIf(importlib.util.find_spec('isort') is None, 'the check runs isort, which is not installed')
class TestIsortIsCleanOnEveryLine(unittest.TestCase):
    """``make isort`` changes nothing on a clean checkout, on any line of its recipe."""

    def setUp(self):
        if not os.path.isfile(MAKEFILE):
            self.skipTest('Makefile is not shipped in the source distribution')
        with open(MAKEFILE, encoding='utf-8') as file:
            self.lines = recipe(file.read(), TARGET)
        self.assertTrue(self.lines, 'the Makefile has no {}: target with a recipe'.format(TARGET))

    def test_check_only_is_clean_on_every_line(self):
        for number, line in self.lines:
            with self.subTest(makefile_line=number):
                result = check(line)
                self.assertEqual(result.returncode, 0, '`make isort` would change files, at Makefile:{}; run it '
                                                       'and commit the result:\n{}'.format(number, result.stdout))

    def test_each_line_rejects_an_unsorted_import(self):
        """The fault case: each line's own command fails on a module whose imports it would reorder."""
        tmp = tempfile.TemporaryDirectory(prefix='lorem-165-')
        self.addCleanup(tmp.cleanup)
        module = os.path.join(tmp.name, 'unsorted.py')
        with open(module, 'w', encoding='utf-8') as file:
            file.write('import sys\nimport os\n')
        for number, line in self.lines:
            with self.subTest(makefile_line=number):
                result = check(line, module)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn('{} Imports are incorrectly sorted'.format(module), result.stdout)

    def test_each_line_reads_the_projects_line_length(self):
        """The fault case: an import as long as ``[tool.isort]``'s ``line_length`` stays whole, though isort's
        default is 79, and one a column longer is wrapped."""
        with open(os.path.join(ROOT, 'pyproject.toml'), encoding='utf-8') as file:
            settings = re.search(r'(?ms)^\[tool\.isort\]$(.*?)(?=^\[|\Z)', file.read())
        self.assertIsNotNone(settings, 'pyproject.toml has no [tool.isort]')
        length = re.search(r'(?m)^line_length = (\d+)$', settings.group(1))
        self.assertIsNotNone(length, '[tool.isort] sets no line_length')
        columns = int(length.group(1))
        self.assertGreater(columns, 79)
        tmp = tempfile.TemporaryDirectory(prefix='lorem-165-')
        self.addCleanup(tmp.cleanup)
        for width, status in ((columns, 0), (columns + 1, 1)):
            module = os.path.join(tmp.name, 'long{}.py'.format(width))
            statement = 'from m import a, '
            with open(module, 'w', encoding='utf-8') as file:
                file.write('{}{}\n'.format(statement, 'b' * (width - len(statement))))
            for number, line in self.lines:
                with self.subTest(makefile_line=number, width=width):
                    result = check(line, module)
                    self.assertEqual(result.returncode, status, result.stdout)


class TestTheRecipeReader(unittest.TestCase):
    """:func:`recipe` and :func:`arguments` read a line as make and bash do, or fail."""

    def test_it_reads_past_blank_lines_and_comments_to_the_next_line_that_is_not_a_recipe(self):
        text = 'isort:\n\t$(RUN) isort a\n\n# a note\n\t$(RUN) isort b\nVAR = 1\n\t$(RUN) isort c\n'
        self.assertEqual(recipe(text, 'isort'), [(2, '$(RUN) isort a'), (5, '$(RUN) isort b')])

    def test_a_phony_line_or_a_target_with_prerequisites_is_not_the_target(self):
        self.assertEqual(recipe('.PHONY: isort\nisort: setup\n\t$(RUN) isort a\n', 'isort'), [])

    def test_quotes_are_removed_and_globs_expanded_without_dot_files(self):
        tmp = tempfile.TemporaryDirectory(prefix='lorem-165-')
        self.addCleanup(tmp.cleanup)
        os.mkdir(os.path.join(tmp.name, 'util'))
        for name in ('b.py', 'a.py', '.c.py', 'd.txt'):
            with open(os.path.join(tmp.name, 'util', name), 'w', encoding='utf-8'):
                pass
        line = """$(RUN) isort -l100 --skip-glob '**/__init__.py' "x y" util/*.py"""
        self.assertEqual(arguments(line, tmp.name),
                         ['-l100', '--skip-glob', '**/__init__.py', 'x y', os.path.join('util', 'a.py'),
                          os.path.join('util', 'b.py')])

    def test_a_line_it_cannot_expand_fails(self):
        """The fault case: each of these would run something other than what make runs."""
        expand = 'needs expanding that this test does not do'
        for line, reason in (('$(RUN) isort $(SOURCES)', expand), ('$(RUN) isort a; isort b', expand),
                             ("$(RUN) isort 'a", 'does not split into shell words'),
                             ('@$(RUN) isort a', "does not start with '$(RUN) isort '"),
                             ('$(RUN) isort nosuchdir/*.py', 'matches nothing under'),
                             ('$(RUN) isort "$$HOME"', expand),
                             ("$(RUN) isort 'util'/*.py", 'quotes part of a glob'),
                             ('$(RUN) isort {lorem,util}', expand), ('$(RUN) isort ~/a.py', expand)):
            with self.subTest(line=line):
                with self.assertRaisesRegex(AssertionError, re.escape(reason)):
                    arguments(line)


if __name__ == '__main__':
    unittest.main()
