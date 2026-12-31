# -*- coding: utf-8 -*-
"""Import ``lorem`` as each interpreter named on the command line installed it (#166, DictDumper#395).

Unit Tests' ``installed-package`` job builds the sdist and a wheel from it, as
Create Release's ``pypi`` job does, installs each into a venv of its own, and runs::

    python util/installed_package.py "$RUNNER_TEMP/wheel/bin/python" "$RUNNER_TEMP/sdist/bin/python"

The tests import a tree, the checkout or the extracted sdist's, so Unit Tests'
``sdist-tests`` sees what the sdist leaves out, but no test sees what the wheel, or
pip's install from either distribution, leaves out. Each interpreter here runs
:data:`PROBE` under ``-I``, from a fresh temporary directory, so neither the
checkout nor the working directory is on its :data:`sys.path`, and the script fails
unless, in each of them:

* ``lorem`` imports, and not from the source tree;
* every module under the source tree's :file:`lorem/` imports, from the same path
  under the installed package, so a module no ``__init__`` imports is checked too;
* :func:`importlib.resources.files` finds ``py.typed``, the PEP 561 marker, in the
  installed package.

``--source`` names the source tree's :file:`lorem/`, this repository's by default.
The job runs it on ``latest``, so it may use what that Python has.

"""

from __future__ import annotations

import argparse
import json
import pathlib
# Each interpreter named, with a fixed argument list and no shell.
import subprocess  # nosec B404
import sys
import tempfile
from collections.abc import Sequence
from typing import Any

try:  # run as `python util/<script>.py`, with util/ first on sys.path
    import _actions
except ImportError:  # imported as util.<script>, or loaded by path, from the repository root
    from util import _actions

__all__ = ['PACKAGE', 'SOURCE', 'MARKER', 'TIMEOUT', 'PROBE', 'ProbeError', 'modules', 'probe', 'problems', 'main']

#: The import package the distributions install.
PACKAGE = 'lorem'
#: This repository's source tree of it.
SOURCE = pathlib.Path(__file__).resolve().parents[1] / PACKAGE
#: The PEP 561 marker the installed package holds.
MARKER = 'py.typed'
#: Seconds each probe may take.
TIMEOUT = 120
#: Run as ``python -I -c PROBE <marker> <package> <module>...``: imports each
#: module, then prints, as JSON on its last line, each one's ``__file__`` or the
#: error its import raised, and whether the package holds the marker. It spells
#: the error itself: 3.15's :mod:`traceback` imports the failed package again.
PROBE = '''\
import importlib, importlib.resources, json, sys

marker, package, *names = sys.argv[1:]
found, typed = {}, None
for name in (package, *names):
    try:
        found[name] = {'file': getattr(importlib.import_module(name), '__file__', None)}
    except Exception as error:
        found[name] = {'error': f'{type(error).__name__}: {error}'}
if 'file' in found[package]:
    typed = importlib.resources.files(package).joinpath(marker).is_file()
print(json.dumps({'modules': found, 'typed': typed}))
'''


class ProbeError(Exception):
    """An interpreter that did not run :data:`PROBE` to its report."""


def modules(source: pathlib.Path) -> dict[str, pathlib.Path]:
    """Each module of the source tree ``source``, by dotted name, and its path relative to ``source``."""
    found = {}
    for path in source.rglob('*.py'):
        relative = path.relative_to(source)
        parts = relative.with_suffix('').parts
        if parts[-1] == '__init__':
            parts = parts[:-1]
        found['.'.join((PACKAGE, *parts))] = relative
    return dict(sorted(found.items()))


def probe(python: str, names: Sequence[str], *, timeout: float = TIMEOUT) -> dict[str, Any]:
    """What :data:`PROBE` reports for ``names`` in ``python``, run under ``-I`` from a fresh temporary directory."""
    with tempfile.TemporaryDirectory(prefix='lorem-166-') as cwd:
        try:
            done = subprocess.run([python, '-I', '-c', PROBE, MARKER, PACKAGE,  # nosec B603
                                   *(name for name in names if name != PACKAGE)],
                                  cwd=cwd, capture_output=True, text=True, check=False, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ProbeError(f'the probe did not run: {error}') from error
    lines = done.stdout.splitlines()
    try:
        report = json.loads(lines[-1]) if done.returncode == 0 and lines else None
    except ValueError:
        report = None
    if not isinstance(report, dict):
        output = (done.stderr + done.stdout).strip() or 'no output'
        raise ProbeError(f'the probe exited {done.returncode} with no report: {output}')
    return report


def problems(source: pathlib.Path, report: dict[str, Any]) -> tuple[pathlib.Path | None, list[tuple[str, str]]]:
    """The installed package's directory in ``report``, from :func:`probe`, and the ``(title, message)`` of each
    way it falls short of the source tree ``source``."""
    found = report.get('modules', {})
    package = found.get(PACKAGE, {})
    if package.get('file') is None:
        error = package.get('error', 'it imported as a namespace package, with no __init__.py')
        return None, [(f'{PACKAGE} did not import', error)]
    root = pathlib.Path(package['file']).resolve().parent
    if root.is_relative_to(source.resolve()):
        return root, [(f'{PACKAGE} imported from the source tree', f'{root} is the source tree, not an install')]

    failed = []
    for name, relative in modules(source).items():
        entry = found.get(name, {'error': 'the probe did not import it'})
        if 'error' in entry:
            failed.append(('An installed module did not import', f'{name}: {entry["error"]}'))
        elif entry['file'] is None or pathlib.Path(entry['file']).resolve() != (root / relative).resolve():
            failed.append(('An installed module imported from elsewhere',
                           f'{name} imported from {entry["file"]}, not {root / relative}'))
    if report.get('typed') is not True:
        failed.append((f'The installed package has no {MARKER}',
                       f'importlib.resources.files({PACKAGE!r}) finds no {MARKER} in {root}'))
    return root, failed


def main(argv: Sequence[str] | None = None) -> int:
    """Probe each interpreter ``argv`` names; the exit status, 1 where any install falls short."""
    parser = argparse.ArgumentParser(description='Import lorem as each interpreter installed it.')
    parser.add_argument('--source', type=pathlib.Path, default=SOURCE,
                        help="the source tree's lorem/ (default: this repository's)")
    parser.add_argument('python', nargs='+', help='the interpreter of an install')
    args = parser.parse_args(argv)

    names = modules(args.source)
    if PACKAGE not in names:
        _actions.annotate('error', f'{args.source} holds no __init__.py', title=f'No {PACKAGE} source tree')
        return 1
    failed = 0
    for python in args.python:
        try:
            root, found = problems(args.source, probe(python, list(names)))
        except ProbeError as error:
            found = [('The probe did not run', str(error))]
        for title, message in found:
            _actions.annotate('error', f'{python}: {message}', title=title)
        if found:
            failed = 1
        else:
            noun = 'module' if len(names) == 1 else 'modules'
            print(f'{python}: {PACKAGE} from {root}, its {len(names)} {noun} and {MARKER}')
    return failed


if __name__ == '__main__':
    sys.exit(main())
