"""Tests of the repository rather than the package.

They cover the workflows and their scripts, packaging, tooling, the docs
configuration and the changelog. Its ``load_tests`` loads the test tier the leg
runs where discovery starts here, as :mod:`tests._tiers` rules (#172).
"""

import os

from tests import _tiers


def load_tests(loader, tests, pattern):
    """Discovery's hook for this package: :func:`tests._tiers.load` over its directory."""
    return _tiers.load(loader, tests, pattern, os.path.dirname(os.path.abspath(__file__)))
