# -*- coding: utf-8 -*-
"""The workflow files under :file:`.github/workflows/`, read for a test that runs on every leg (#172).

Kept to Python 3.11, as an ``ALL`` module may import it; :mod:`tests.project.test_ci_workflows` re-exports it. PyYAML
is installed by ``project-tests`` and ``gate`` alone, and the sdist ships no :file:`.github/`, so a test reading a
workflow skips without either.

"""

import os
import unittest

try:
    import yaml
except ImportError:  # the test legs install nothing
    yaml = None

#: The repository root, or the extracted sdist's.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOWS = os.path.join(ROOT, '.github', 'workflows')

needs_tree = unittest.skipUnless(os.path.isdir(WORKFLOWS), 'the sdist ships no .github/')
needs_yaml = unittest.skipUnless(yaml is not None, 'reading the workflows needs PyYAML')


def names():
    """Every workflow file's name, sorted."""
    return sorted(name for name in os.listdir(WORKFLOWS) if name.endswith('.yml'))


def text(name):
    with open(os.path.join(WORKFLOWS, name), encoding='utf-8') as file:
        return file.read()


def workflow(name):
    """The workflow ``name``, its ``on:`` key read as ``on``, not as YAML 1.1's :data:`True`."""
    spec = yaml.safe_load(text(name))
    return {('on' if key is True else key): value for key, value in spec.items()}


def steps(job):
    return job.get('steps') or []
