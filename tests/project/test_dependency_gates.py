# -*- coding: utf-8 -*-
"""#166: the jobs running :file:`tests/project` install what its gates on :data:`GATED` ask for.

After DictDumper#238. A test gated on an optional dependency that no job installs
does not fail: it skips, and the job stays green with the test run nowhere. The
test legs install nothing, so a test whose gates ask only for :data:`GATED`'s
modules runs in Unit Tests' ``project-tests`` and, under ``gate-only``, ``gate``
alone:

* :class:`TestTheGates`: each module :data:`GATED` names is one a test under
  :file:`tests/` probes, with ``find_spec`` or by an import an ``except
  ImportError`` catches, so no entry outlives its gate; and the scan finds both
  kinds, and nothing else.
* :class:`TestTheJobs`: ``project-tests`` and ``gate`` install each distribution
  :data:`GATED` names.

The source distribution does not ship :file:`.github/`, so :class:`TestTheJobs`
skips there, as it does without PyYAML.

"""

import ast
import os
import shlex
import unittest

from tests.project.test_ci_workflows import ROOT, needs_tree, needs_yaml, steps, workflow

#: Each module a test gates on that ``project-tests`` and ``gate`` install, by the distribution that installs it.
GATED = {'isort': 'isort', 'packaging': 'packaging', 'yaml': 'PyYAML'}
#: The jobs running :file:`tests/project`, by id.
JOBS = ('project-tests', 'gate')
#: The exceptions whose handler makes an import in its ``try`` a gate.
MISSING = ('ImportError', 'ModuleNotFoundError')


def literal(node):
    """The string ``node`` spells, or :data:`None`: an ``ast.Constant``, or before 3.8 an ``ast.Str``."""
    value = node.value if hasattr(node, 'value') else getattr(node, 's', None)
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


class TestTheGates(unittest.TestCase):
    """:data:`GATED` against the gates the suite holds."""

    def test_each_entry_is_a_gate_of_the_suite(self):
        self.assertLessEqual(set(GATED), suite_gates())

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


@needs_tree
@needs_yaml
class TestTheJobs(unittest.TestCase):
    """What ``project-tests`` and ``gate`` install."""

    def test_each_job_installs_every_gated_distribution(self):
        jobs = workflow('unit-tests.yml')['jobs']
        for job_id in JOBS:
            with self.subTest(job=job_id):
                [install] = [shlex.split(step['run']) for step in steps(jobs[job_id])
                             if str(step.get('run', '')).startswith('python -m pip install ')]
                self.assertEqual(install[:4], ['python', '-m', 'pip', 'install'])
                self.assertLessEqual(set(GATED.values()), set(install[4:]))


if __name__ == '__main__':
    unittest.main()
