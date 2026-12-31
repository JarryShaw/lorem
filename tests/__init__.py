"""The test suite: :mod:`lorem`'s own tests, and under :mod:`tests.project` the repository's.

Its ``load_tests`` loads the test tier the leg runs (#172), as :mod:`tests._tiers` rules.
"""

import os

from tests import _tiers


def load_tests(loader, tests, pattern):
    """Discovery's hook for this package: :func:`tests._tiers.load` over its directory."""
    return _tiers.load(loader, tests, pattern, os.path.dirname(os.path.abspath(__file__)))
