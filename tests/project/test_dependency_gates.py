# -*- coding: utf-8 -*-
"""#166, #195: the jobs running :file:`tests/project` install what its gates on :data:`GATED` ask for.

After DictDumper#238. A test gated on an optional dependency that no job installs
does not fail: it skips, and the job stays green with the test run nowhere. The
test legs install none of :data:`GATED`'s modules, so a test whose gates ask only
for them runs in Unit Tests' ``project-tests`` and, under ``gate-only``, ``gate``
alone:

* :class:`TestTheGates`: each module :data:`GATED`, :data:`ELSEWHERE` and
  :data:`STDLIB` name is one a test under :file:`tests/` probes, with
  ``find_spec`` or by an import an ``except ImportError`` catches, so no entry
  outlives its gate; and the scan finds both kinds, and nothing else. Each gate
  the suite holds is on one of them, so a new one names who installs it (#195);
  :data:`STDLIB` holds the standard library's alone; and each distribution
  :data:`GATED` names, where installed, brings its module.
* :class:`TestTheJobs`: ``project-tests`` and ``gate`` install each distribution
  :data:`GATED` and :data:`ELSEWHERE` name, a ``-r`` file's read line by line,
  so a test gating on one of each runs there (#218); and each job
  :data:`ELSEWHERE` names installs its own.

The source distribution does not ship :file:`.github/`, so :class:`TestTheJobs`
skips there, as it does without PyYAML.

"""

#: Test tier (#172): reads the suite's gates and the workflows, a question about the tree.
__tier__ = 'LATEST'

import ast
import importlib.util
import os
import re
import shlex
import sys
import tempfile
import unittest
from importlib import metadata

from tests.project.test_ci_workflows import ROOT, needs_tree, needs_yaml, steps, workflow

#: Each module a test gates on that ``project-tests`` and ``gate`` install, by the distribution that installs it.
GATED = {
    'furo': 'furo',
    'isort': 'isort',
    # Sphinx requires Jinja2, which docs/requirements.txt does not pin itself.
    'jinja2': 'Sphinx',
    'packaging': 'packaging',
    'sphinx': 'Sphinx',
    'yaml': 'PyYAML',
}
#: Each module a test gates on that a job of its own installs as well as :data:`JOBS`, by that job and the
#: distribution: coverage, which the coverage leg of ``test`` installs to measure the suite.
ELSEWHERE = {'coverage': ('test', 'coverage')}
#: Each module of the standard library a test gates on, which no job installs, by where it is missing.
STDLIB = {
    '_pyio': 'an implementation shipping no pure-Python io',
    'ensurepip': 'a build leaving it out, as Debian\'s does',
    'resource': 'Windows',
    'tomllib': 'a Python before 3.11, as the ALL tier runs on (#225)',
}
#: The jobs running :file:`tests/project`, by id.
JOBS = ('project-tests', 'gate')
#: The exceptions whose handler makes an import in its ``try`` a gate.
MISSING = ('ImportError', 'ModuleNotFoundError')
#: The name a requirement starts with.
NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]*')


def literal(node):
    """The string ``node`` spells, or :data:`None`."""
    value = node.value if isinstance(node, ast.Constant) else None
    return value if isinstance(value, str) else None


def catches_missing(handler):
    """Whether the ``except`` clause ``handler`` catches a missing module."""
    caught = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    return any(isinstance(name, ast.Name) and name.id in MISSING for name in caught)


def gates(source):
    """The top-level module each gate in ``source`` probes: a ``find_spec`` of a string, or an import a handler of
    :data:`MISSING` guards."""
    found = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Try) and any(catches_missing(handler) for handler in node.handlers):
            for statement in node.body:
                if isinstance(statement, ast.Import):
                    found.update(alias.name.partition('.')[0] for alias in statement.names)
                elif isinstance(statement, ast.ImportFrom) and statement.module and not statement.level:
                    found.add(statement.module.partition('.')[0])
        elif isinstance(node, ast.Call) and node.args:
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, 'id', None)
            module = literal(node.args[0])
            if name == 'find_spec' and module:
                found.add(module.partition('.')[0])
    return found


def suite_gates():
    """The modules the gates of every ``test_*.py`` under :file:`tests/` probe."""
    found = set()
    for directory, _, files in os.walk(os.path.join(ROOT, 'tests')):
        for name in files:
            if name.startswith('test_') and name.endswith('.py'):
                with open(os.path.join(directory, name), encoding='utf-8') as file:
                    found |= gates(file.read())
    return found


def canonical(name):
    """The distribution name ``name``, normalised as PEP 503 does."""
    return re.sub(r'[-_.]+', '-', name).lower()


def requirements(words):
    """The distributions ``pip install`` installs from ``words``, by :func:`canonical` name: each requirement's,
    and each ``-r`` file's, line by line; any other option raises :exc:`ValueError`."""
    found, words = set(), iter(words)
    for word in words:
        if word == '-r':
            with open(os.path.join(ROOT, next(words)), encoding='utf-8') as file:
                found |= requirements(line.partition('#')[0].strip() for line in file)
        elif word:
            match = NAME.match(word)
            if not match:
                raise ValueError('pip install {!r} is not read here'.format(word))
            found.add(canonical(match.group()))
    return found


def install(job):
    """The words after ``python -m pip install`` of ``job``'s one step running it."""
    [words] = [shlex.split(step['run']) for step in steps(job)
               if str(step.get('run', '')).startswith('python -m pip install ')]
    return words[4:]


class TestTheGates(unittest.TestCase):
    """:data:`GATED`, :data:`ELSEWHERE` and :data:`STDLIB` against the gates the suite holds."""

    def test_each_entry_is_a_gate_of_the_suite(self):
        for table in (GATED, ELSEWHERE, STDLIB):
            with self.subTest(table=sorted(table)):
                self.assertLessEqual(set(table), suite_gates())

    def test_each_gate_of_the_suite_is_on_a_table(self):
        """#195: a gate on none names a module no job is checked to install, so its tests may skip on every leg."""
        self.assertEqual(suite_gates() - set(GATED) - set(ELSEWHERE) - set(STDLIB), set())

    def test_stdlib_holds_the_standard_librarys_alone(self):
        self.assertLessEqual(set(STDLIB), sys.stdlib_module_names)
        self.assertEqual(sys.stdlib_module_names & (set(GATED) | set(ELSEWHERE)), set())

    def test_each_distribution_brings_its_module(self):
        """Where an entry's distribution is installed, it ships the module or requires one that does."""
        shipping = metadata.packages_distributions()
        for module, distribution in sorted(GATED.items()):
            with self.subTest(module=module):
                try:
                    required = metadata.requires(distribution) or []
                except metadata.PackageNotFoundError:
                    self.skipTest('{} is not installed'.format(distribution))
                if module not in shipping and importlib.util.find_spec(module) is not None:
                    # NOTE: an install recording no files, as Homebrew's, ships modules no distribution names.
                    self.skipTest('no installed distribution records the files of {}'.format(module))
                brought = {canonical(distribution)} | {canonical(NAME.match(requirement).group())
                                                       for requirement in required
                                                       if 'extra' not in requirement.partition(';')[2]}
                self.assertTrue(brought & {canonical(name) for name in shipping.get(module, ())},
                                '{} neither ships nor requires {}'.format(distribution, module))

    def test_the_scan_finds_both_kinds_and_nothing_else(self):
        source = '\n'.join((
            'import importlib.util', 'import json', 'from os import path',
            'try:', '    import yaml', 'except ImportError:', '    yaml = None',
            'try:', '    from packaging.version import Version',
            'except (ValueError, ModuleNotFoundError):', '    pass',
            'try:', '    import lzma', 'except ValueError:', '    pass',
            'try:', '    from . import sibling', 'except ImportError:', '    pass',
            'importlib.util.find_spec("tomli")', 'find_spec("sphinx.ext")', 'print("find_spec")',
        ))
        self.assertEqual(gates(source), {'yaml', 'packaging', 'tomli', 'sphinx'})

    def test_the_reader_reads_a_requirement_file_and_refuses_other_options(self):
        with tempfile.TemporaryDirectory() as temp:
            path = os.path.join(temp, 'requirements.txt')
            with open(path, 'w', encoding='utf-8') as file:
                file.write('# pins\nSphinx==9.2.0\n\nsphinx_copybutton>=0.5  # an extension\n')
            self.assertEqual(requirements(['PyYAML', 'isort', '-r', path]),
                             {'pyyaml', 'isort', 'sphinx', 'sphinx-copybutton'})
        for words in (['-e', '.'], ['--requirement', 'docs/requirements.txt'], ['.']):
            with self.subTest(words=words):
                with self.assertRaises(ValueError):
                    requirements(words)


@needs_tree
@needs_yaml
class TestTheJobs(unittest.TestCase):
    """What ``project-tests``, ``gate`` and each job :data:`ELSEWHERE` names install."""

    def setUp(self):
        self.jobs = workflow('unit-tests.yml')['jobs']

    def test_each_job_installs_every_gated_distribution(self):
        for job_id in JOBS:
            with self.subTest(job=job_id):
                self.assertLessEqual({canonical(name) for name in GATED.values()},
                                     requirements(install(self.jobs[job_id])))

    def test_each_job_installs_every_distribution_elsewhere_names(self):
        """#218: a test gating on a module of each table, as the coverage report's end-to-end tests do, runs here."""
        for job_id in JOBS:
            with self.subTest(job=job_id):
                self.assertLessEqual({canonical(distribution) for _, distribution in ELSEWHERE.values()},
                                     requirements(install(self.jobs[job_id])))

    def test_each_other_job_installs_its_own(self):
        for module, (job_id, distribution) in sorted(ELSEWHERE.items()):
            with self.subTest(module=module, job=job_id):
                self.assertIn(canonical(distribution), requirements(install(self.jobs[job_id])))


if __name__ == '__main__':
    unittest.main()
