# -*- coding: utf-8 -*-
"""The floors of :file:`util/` (#182): lorem's own for the KTLO scripts, the oldest supported CPython's for the rest.

Python Compatibility's ``Compile the util scripts`` compiles :data:`UTIL_FLOOR_SCRIPTS`
on each KTLO leg, down to :data:`UTIL_FLOOR`, and the whole of :file:`util/` on a
supported leg alone, which parses the rest at :data:`SUPPORTED_FLOOR`. The two floors meet
while no CPython is KTLO, and part once an end-of-life one stays as a KTLO leg (#185).
Standard library only, and kept to Python 3.7, so an ``ALL`` module may import it (#172).

"""

__all__ = ['SUPPORTED_FLOOR', 'UTIL_FLOOR', 'UTIL_FLOOR_SCRIPTS']

#: ``requires-python``'s floor, which no KTLO leg is below: the oldest version of :file:`.github/python-versions.toml`.
UTIL_FLOOR = (3, 7)

#: The grammar every :file:`util/` script off :data:`UTIL_FLOOR_SCRIPTS` keeps to: the oldest supported CPython,
#: whose ``Compat`` leg compiles all of :file:`util/` (#182).
SUPPORTED_FLOOR = (3, 11)

#: The :file:`util/` scripts held to :data:`UTIL_FLOOR`, each with what runs it on a KTLO leg.
UTIL_FLOOR_SCRIPTS = {
    'util/_actions.py': 'imported by util/leg_summary.py and util/python_floor.py',
    'util/cap_file_size.py': "the leg's Python, under the test command of unit-tests.yml's test-ktlo",
    'util/leg_summary.py': ("the leg's python3, in the KTLO summary of test-ktlo, of python-compatibility.yml's "
                            "compatibility and of create-release.yml's pypi-ktlo"),
    'util/python_floor.py': "the leg's Python, in each KTLO job's Check the tree's Python floor (#225)",
}
