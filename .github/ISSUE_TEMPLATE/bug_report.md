---
name: Bug report
about: Create a report to help us improve
labels: bug

---

**Describe the bug**
A clear and concise description of what the bug is.

**Reproduction**
The shortest script that shows the problem, and the output you got from running it
-- paste real output rather than describing it. Where the output is random, pass a
seed, so the same call gives the same text again.

**Expected behavior**
What you expected to happen. Where a value is wrong, give the observed value next to
the expected one.

**System information**
 - OS Version: [e.g. macOS 15.3, Ubuntu 24.04, Windows 11]
 - Python Version: [e.g. 3.15, 3.13, 3.11]
 - Python Implementation: [e.g. CPython, PyPy]
 - Installed distribution: [`python -m pip show python-lorem`, its `Name:` and `Version:` lines]
 - Where `lorem` imports from: [`python -c "import lorem; print(lorem.__file__)"`]
 - From a checkout rather than an installed release, the commit too
   [`git rev-parse --short HEAD`]: the version string alone does not identify the
   tree.

This project is `python-lorem` on PyPI. `pip install lorem` installs a different
project, which also imports as `lorem`: if `pip show python-lorem` finds nothing,
or `lorem.__file__` is not in its install, that other project is what ran. See
[Troubleshooting](https://github.com/JarryShaw/lorem/blob/main/README.md#troubleshooting).

**Traceback stack**
If the bug raises, paste the full traceback. If nothing is raised, say so and leave
this section out.

**Additional context**
Any other context about the problem. If you have found the offending code, a
permalink to it is the most useful thing you can include; so is a note on why the
existing tests do not catch it.
