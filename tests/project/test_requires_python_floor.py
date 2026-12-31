# -*- coding: utf-8 -*-
"""#130: lorem requires Python 3.5, the floor it keeps for its dependants.

lorem keeps its committed floor, with its shims, and runs the versions past their end
of life as non-blocking KTLO legs (#132). Pinned here:

* ``requires-python`` is floored at 3.5, the oldest version of
  :file:`.github/python-versions.toml`, and at nothing else;
* the classifiers claim ``3 :: Only`` and both implementations;
* no requirement carries a ``python_version`` marker that reads the same on every
  version from the floor up;
* the license is a table with its classifier, as the oldest Pythons' setuptools
  reads no SPDX expression, and the newest Pythons' setuptools is floored past its
  advisories, in the conda recipe too;
* :file:`vermin.ini` targets the ``requires-python`` floor with a ``-``, and no
  Makefile recipe running vermin overrides it.

:file:`util/` has two floors, by the Python each script runs on (#182):

* :data:`~tests._util_floors.UTIL_FLOOR_SCRIPTS`, the scripts a KTLO leg's own Python
  runs, as :func:`floor_set` derives them from the workflows, and the scripts they
  import, parse at :data:`~tests._util_floors.UTIL_FLOOR` and import only each other
  and the standard library that floor has;
* every other :file:`util/` script runs on ubuntu-latest's ``python3``, conda's base
  ``python`` or setup-python's ``latest``, and parses at
  :data:`SUPPORTED_FLOOR`, whose ``Compat`` leg compiles all of :file:`util/`, as
  :mod:`tests.project.test_compat_util_floor` pins; a module every test leg imports
  names one only to read it, or skips below the Python it needs.

:class:`ConditionTests` pins the subset of Actions' expressions
:mod:`tests._workflows` reads. The version classifiers, the tiers and each matrix are
pinned by :mod:`tests.project.test_ci_python_versions`, and the conda recipe's run floor
by :mod:`tests.project.test_ci_conda_noarch`. Ported from DictDumper's.

"""

from __future__ import annotations

#: Test tier (#172): reads the packaging files, vermin.ini, the workflows and util/, a question about the tree.
__tier__ = 'LATEST'

import ast
import configparser
import io
import itertools
import operator
import pathlib
import re
import sys
import tokenize
import tomllib
import unittest
from typing import TYPE_CHECKING

from tests import _tiers, _workflows
from tests._util_floors import UTIL_FLOOR, UTIL_FLOOR_SCRIPTS
from tests._workflows import NULL, STATUS, UnsupportedExpression, evaluate_condition, parse_condition
from tests.project.test_ci_python_versions import expand, live_outputs, matrix, read_tiers, resolve

if TYPE_CHECKING:
    from collections.abc import Iterator
    from typing import Any

ROOT = _workflows.ROOT

#: The floor lorem keeps (#130).
FLOOR = (3, 5)

#: The grammar every :file:`util/` script off :data:`~tests._util_floors.UTIL_FLOOR_SCRIPTS` keeps to: the oldest
#: supported CPython, whose ``Compat`` leg compiles all of :file:`util/` (#182).
SUPPORTED_FLOOR = (3, 11)

#: Each top-level standard library module newer than :data:`FLOOR`, with the CPython adding it, which a floor script
#: may not import: :data:`sys.stdlib_module_names` is the running Python's, never the floor's.
NEWER_THAN_FLOOR = {
    'secrets': (3, 6), 'contextvars': (3, 7), 'dataclasses': (3, 7), 'graphlib': (3, 9), 'zoneinfo': (3, 9),
    'tomllib': (3, 11), 'annotationlib': (3, 14), 'compression': (3, 14), 'profiling': (3, 15),
}

#: A ``python_version`` comparison in a requirement's marker.
MARKER = re.compile(r'''python_version\s*(<=|>=|==|!=|<|>)\s*['"](\d+)\.(\d+)['"]''')

#: A ``Programming Language :: Python :: 3.N`` classifier.
VERSION_CLASSIFIER = re.compile(r'^Programming Language :: Python :: (\d+\.\d+)$')

#: The first setuptools on PyPI that reads an SPDX ``license`` string (PEP 639).
FIRST_WITH_PEP_639 = (77, 0, 1)

#: The first setuptools past every advisory the GitHub Advisory Database lists for it
#: (GHSA-xmj3-9gf7-h52w's fix): the newest Pythons' build floor, and the conda recipe's.
FIRST_PAST_ADVISORIES = (84, 1, 0)

#: A ``setuptools>=X.Y.Z`` requirement in :file:`pyproject.toml`, for the Pythons its marker names.
SETUPTOOLS_FLOOR = re.compile(r"^setuptools>=(\d+)\.(\d+)\.(\d+); python_version (<=|>=|==|<|>) '(\d+)\.(\d+)'$")

#: A ``setuptools>=X.Y.Z`` requirement of the conda recipe.
RECIPE_SETUPTOOLS = re.compile(r'^\s*(?:-\s*)?setuptools\s*>=\s*(\d+)\.(\d+)\.(\d+)\s*$')

OPERATORS = {'<': operator.lt, '<=': operator.le, '==': operator.eq, '>=': operator.ge, '>': operator.gt}

#: vermin's configuration, which the source distribution leaves out.
VERMIN_INI = ROOT / 'vermin.ini'

#: The Makefile, whose recipes run vermin from the root, where it finds :data:`VERMIN_INI`.
MAKEFILE = ROOT / 'Makefile'

#: A vermin option that adds to or clears :data:`VERMIN_INI`'s targets, or stops vermin
#: reading it.
VERMIN_OVERRIDE = re.compile(r'(?<!\S)(?:-t=\S*|--target=\S*|--no-target|--no-config-file|--config-file|-c)(?!\S)')

#: The Pythons :func:`script_runs` names that hold a script to :data:`~tests._util_floors.UTIL_FLOOR`: a KTLO leg's.
FLOOR_PYTHONS = frozenset({'ktlo'})

#: Every Python a workflow runs a script on, each at :data:`SUPPORTED_FLOOR` or newer but a KTLO leg's: a supported
#: leg's own, ubuntu-latest's ``python3``, conda's base ``python`` and setup-python's ``latest``.
KNOWN_PYTHONS = FLOOR_PYTHONS | {'leg', 'image', 'conda', 'latest'}

#: The runner whose image's ``python3`` is ``image``; another runner's is ``image <runner>``.
IMAGE = 'ubuntu-latest'

#: A setup-python ``python-version`` naming the leg's version, or the script's ``latest`` output.
LEG_VERSION = re.compile(r'\$\{\{\s*matrix\.python-version\s*\}\}')
LATEST_VERSION = re.compile(r'\$\{\{\s*(?:needs|steps)\.[\w-]+\.outputs\.latest\s*\}\}')
#: A setup-python's ``python-path`` output, as a step's ``env`` passes it on.
PYTHON_PATH = re.compile(r'\$\{\{\s*steps\.(?P<id>[\w-]+)\.outputs\.python-path\s*\}\}')
#: A job's ``runs-on`` or ``container`` reading a ``matrix`` property, with the value it falls back to.
MATRIX_VALUE = re.compile(r"\$\{\{\s*matrix\.(?P<key>[\w-]+)(?:\s*\|\|\s*'(?P<default>[^']*)')?\s*\}\}")
#: A Python version, CPython's or PyPy's, as a matrix names it.
VERSION = re.compile(r'(?:pypy)?(\d+)\.(\d+)')
#: The tokens opening an f-string or a t-string, which :func:`ast.parse` reads at any ``feature_version`` from 3.12
#: on, and a string prefix holding ``f`` or ``t``, as an older :mod:`tokenize` reads one.
FORMATTED = frozenset(getattr(tokenize, name) for name in ('FSTRING_START', 'TSTRING_START') if hasattr(tokenize, name))
FORMATTED_PREFIX = re.compile(r'[a-z]*[ft][a-z]*$', re.IGNORECASE)

#: A :file:`util/` script a ``run:`` runs: an interpreter, its options, then the script by
#: any path ending in its name, as project-status.yml runs the copy it fetches, or as
#: ``-m util.<name>``. The interpreter is ``python`` or ``python3``, bare or as the image's
#: ``/usr/bin/python3``, ``"${pythonLocation}/bin/python"``,
#: ``"$(command -v python || command -v python3)"`` or a quoted variable; anything else
#: naming a Python or a variable is ``other``, which :func:`script_runs` reads as unplaced.
#: A compile, as ``python -m compileall``, runs none. Not seen, so a script reached only so
#: goes unread: ``pypy3 util/x.py``, ``coverage run``, ``./util/x.py``, ``sh util/x.py``, a
#: backslash-newline before the path, and a loop running each name of a list, as
#: ``for f in a.py b.py; do python3 "$f"; done``. A listed script reached only so fails, as running
#: on no floor Python.
RUN = re.compile(
    r'''(?<![\w./${}-])(?:(?P<image>/usr/bin/)?(?P<bare>python3?)|(?P<located>"\$\{pythonLocation\}/bin/python3?")'''
    r'''|(?P<either>"\$\(command -v python \|\| command -v python3\)")|"\$\{?(?P<var>\w+)\}?"'''
    r'''|(?P<other>"\$\([^"]*\)"|"\$[^"\s]*"|\$\{?\w+\}?|[^\s"'=()]*python[\w.]*(?<!\.py)))'''
    r'''\s+(?:-[WX]\s+\S+\s+|-(?!m\s)\S+\s+)*'''
    r'''(?:-m\s+util\.(?P<module>\w+)\b|["']?[^\s"']*?(?<![\w.-])(?P<name>\w[\w-]*)\.py\b)''')

#: The setup actions that change the Python a step runs on.
SETUPS = ('actions/setup-python@', 'conda-incubator/setup-miniconda@')

#: A login shell, which activates conda's base environment after setup-miniconda.
LOGIN_SHELL = re.compile(r'^bash\s+-\w*l')

#: A script's file name in a string, as a test names a script it loads or runs.
SCRIPT_NAME = re.compile(r'(?<![\w.-])(?P<stem>\w[\w-]*)\.py\b')

#: The modules every test leg imports that name a script off :data:`UTIL_FLOOR_SCRIPTS` to load or run it, each
#: skipping below the Python it needs, and how.
GUARDED = {
    'tests/project/test_ci_scripts.py': 'needs(), from the Python each script it loads needs',
    'tests/project/test_test_tiers.py': 'skipIf, below the 3.11 util/python_versions.py needs',
}

#: The modules every test leg imports that name a script off :data:`UTIL_FLOOR_SCRIPTS` and neither load nor run
#: one, each with what they read.
READS_ONLY = {
    'tests/project/test_file_size_caps.py': "a step's command line",
}

#: Each script off the floor set that a step runs on other than setup-python's ``latest``, with those Pythons.
OFF_LATEST = {f'util/{stem}.py': {'image'} for stem in (
    'check_suite_report', 'classify_changes', 'codeql_report', 'discussion_report', 'issue_pr_kinds', 'milestone',
    'project_status', 'python_versions', 'release_status', 'release_tags', 'release_upload', 'stable_branch',
    'sync_develop', 'update_python_versions')}
OFF_LATEST['util/release_conda.py'] = {'image', 'conda'}


def requires_python_floor(requires_python: str) -> str:
    """The ``X.Y`` of the one ``>=`` clause of ``requires_python``."""
    floors = [clause.strip()[2:].strip() for clause in requires_python.split(',') if clause.strip().startswith('>=')]
    if len(floors) != 1 or not re.fullmatch(r'\d+\.\d+', floors[0]):
        raise AssertionError(f'requires-python {requires_python!r} has no one ">=X.Y" clause')
    return floors[0]


def util_imports(tree: ast.Module) -> set[str]:
    """Each absolute import of ``tree``, as its top-level module, or as ``util/<name>.py`` for a script.

    A script imports another as ``_actions`` or as ``util._actions``, the latter also
    spelt ``from util import _actions``.

    """
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names = [f'{node.module}.{alias.name}' for alias in node.names] if node.module == 'util' else [node.module]
        else:
            continue
        for name in names:
            parts = name.split('.')
            script = parts[1] if parts[0] == 'util' and len(parts) > 1 else parts[0]
            found.add(f'util/{script}.py' if (ROOT / 'util' / f'{script}.py').is_file() else parts[0])
    return found


def outcomes(condition: Any, leg: dict[str, Any]) -> set[bool]:
    """What an ``if:`` can read on ``leg``, whatever the contexts other than ``matrix`` hold.

    Each other path takes each string the condition or the leg holds, ``''``, ``null``
    and one more, and each status function both answers; a condition outside
    :func:`~tests._workflows.parse_condition`'s subset raises.

    """
    if condition is None or isinstance(condition, bool):
        return {condition is not False}
    # Beside the strings it names, a path can be empty, unset or any other value, and each reads differently.
    paths, values, todo = set(), {NULL, '', 'other'}, [parse_condition(str(condition))]
    values.update(value for value in leg.values() if isinstance(value, str))
    while todo:
        node = todo.pop()
        if node[0] == 'path' and not node[1].startswith('matrix.'):
            paths.add(node[1])
        elif node[0] == 'lit' and isinstance(node[1], str):
            values.add(node[1])
        todo.extend(child for part in node[1:] for child in (part if isinstance(part, list) else [part])
                    if isinstance(child, tuple))
    found: set[bool] = set()
    for assignment in itertools.product(sorted(values, key=repr), repeat=len(paths)):
        for status in itertools.product((False, True), repeat=3):
            context: Any = {'matrix': leg, STATUS: dict(zip(('cancelled', 'success', 'failure'), status))}
            for path, value in zip(sorted(paths), assignment):
                *parents, last = path.split('.')
                node = context
                for part in parents:
                    node = node.setdefault(part, {})
                if value is not NULL:
                    node[last] = value
            try:
                found.add(evaluate_condition(str(condition), context))
            except ValueError:  # fromJSON of a value no run writes
                found.update((True, False))
            if found == {True, False}:
                return found
    return found


def job_legs(name: str, job_id: str, job: dict[str, Any]) -> list[dict[str, Any]]:
    """The legs ``job`` expands to: one with no matrix, else as :func:`~tests.project.test_ci_python_versions.expand`
    expands its matrix, read from the script's outputs by :func:`~tests.project.test_ci_python_versions.matrix`
    where it holds an expression."""
    spec = (job.get('strategy') or {}).get('matrix')
    if spec is None:
        return [{}]
    return expand(matrix(name, job_id) if '${{' in str(spec) else spec)


def version_of(text: object) -> tuple[int, int] | None:
    """The ``(major, minor)`` of a version a matrix or setup-python names, CPython's or PyPy's, or :data:`None`."""
    found = VERSION.fullmatch(str(text))
    return None if found is None else (int(found.group(1)), int(found.group(2)))


def version_key(text: object) -> tuple[int, int]:
    """:func:`version_of` ``text``, which must name a version."""
    found = version_of(text)
    if found is None:
        raise AssertionError(f'{text!r} names no Python version')
    return found


def is_ktlo(leg: dict[str, Any]) -> bool:
    """Whether ``leg`` is a KTLO leg (#132): flagged ``ktlo``, or on a version older than :data:`SUPPORTED_FLOOR`."""
    version = version_of(leg.get('python-version'))
    return leg.get('ktlo') is True or (version is not None and version < SUPPORTED_FLOOR)


def on_leg(value: Any, leg: dict[str, Any]) -> str:
    """A job's ``runs-on`` or ``container`` on ``leg``: as written, or the ``matrix`` property it reads, or where that
    is empty the value after ``||``."""
    if value is None:
        return ''
    found = MATRIX_VALUE.fullmatch(str(value).strip())
    if found is None:
        return str(value)
    return str(leg.get(found['key']) or found['default'] or '')


def first_python(job: dict[str, Any], leg: dict[str, Any]) -> str:
    """The Python a job on ``leg`` starts on: on a KTLO leg its own, ``ktlo``; else the container's, or the runner
    image's ``python3``, ``image`` on :data:`IMAGE`."""
    if is_ktlo(leg):
        return 'ktlo'
    container = on_leg(job.get('container'), leg)
    if container:
        return f'container {container}'
    runner = on_leg(job.get('runs-on'), leg)
    return 'image' if runner == IMAGE else f'image {runner}'


def setup_python(name: str, job_id: str, step: dict[str, Any], leg: dict[str, Any], latest: str) -> str | None:
    """The Python a setup-python step puts first: ``latest``; ``ktlo`` on a KTLO leg or for a version older than
    :data:`SUPPORTED_FLOOR`, else ``leg``; or ``setup-python <version>`` for a version neither the leg nor an output
    names; :data:`None` where the output names none."""
    text = str((step.get('with') or {}).get('python-version'))
    if LATEST_VERSION.fullmatch(text):
        return 'latest'
    try:
        version = leg.get('python-version') if LEG_VERSION.fullmatch(text) else resolve(name, job_id, text)
    except (AssertionError, KeyError, OSError, StopIteration):
        version = None
    if version is None:
        return f'setup-python {text}'
    versions = str(version).split()
    if not versions:
        return None
    if set(versions) == {latest}:
        return 'latest'
    found = [version_of(entry) for entry in versions]
    known = [entry for entry in found if entry is not None]
    if len(known) != len(found):
        return f'setup-python {version}'
    return 'ktlo' if is_ktlo(leg) or min(known) < SUPPORTED_FLOOR else 'leg'


def script_runs(documents: dict[str, Any], latest: str) -> Iterator[tuple[str, str, frozenset[str]]]:
    """Each :file:`util/` script a step of ``documents``, parsed workflows by file name, runs: where, the script,
    and each Python it may run on, over the legs of its job.

    A job starts on :func:`first_python`, with ``pythonLocation`` unset. A setup-python
    moves both to its own Python, as :func:`setup_python` names it, and one that may not
    run leaves the Python before it possible; one with ``update-environment: false``
    moves neither, and a variable holding its ``python-path`` output reads its Python,
    any other variable an unplaced one. A setup-python whose version reads empty moves
    neither. After setup-miniconda, a login shell's ``python`` is conda's base,
    ``conda``. The image's ``/usr/bin/python3`` is the job's first Python. A step whose
    ``if:`` cannot hold on a leg, and a comment line, run nothing there.

    """
    for name, document in sorted(documents.items()):
        shell = ((document.get('defaults') or {}).get('run') or {}).get('shell')
        for job_id, job in (document.get('jobs') or {}).items():
            job_shell = ((job.get('defaults') or {}).get('run') or {}).get('shell', shell)
            found: dict[tuple[str, str], set[str]] = {}
            for leg in job_legs(name, job_id, job):
                first = first_python(job, leg)
                pythons = frozenset({first})
                located: frozenset[str] = frozenset({'unset pythonLocation'})
                conda: frozenset[str] = frozenset()
                paths: dict[Any, str] = {}
                for step in job.get('steps') or []:
                    uses = str(step.get('uses', ''))
                    run = '\n'.join(line for line in str(step.get('run') or '').splitlines()
                                    if not line.lstrip().startswith('#'))
                    matches = [match for match in RUN.finditer(run)
                               if (ROOT / f"util/{match['module'] or match['name']}.py").is_file()]
                    if not (matches or uses.startswith(SETUPS)):
                        continue
                    ran = outcomes(step.get('if'), leg)
                    if True not in ran:
                        continue
                    if uses.startswith('actions/setup-python@'):
                        python = setup_python(name, job_id, step, leg, latest)
                        if python is None:
                            continue
                        paths[step.get('id')] = python
                        if str((step.get('with') or {}).get('update-environment', True)).lower() != 'false':
                            pythons = pythons | {python} if False in ran else frozenset({python})
                            located = located | {python} if False in ran else frozenset({python})
                    elif uses.startswith('conda-incubator/setup-miniconda@'):
                        conda = conda | {'conda'} | (pythons if False in ran else frozenset())
                    bare = conda if conda and LOGIN_SHELL.match(str(step.get('shell', job_shell) or '')) else pythons
                    env = dict(document.get('env') or {}, **(job.get('env') or {}), **(step.get('env') or {}))
                    for match in matches:
                        if match['image']:
                            on = {first}
                        elif match['bare'] or match['either']:
                            on = set(bare)
                        elif match['located']:
                            on = set(located)
                        else:
                            source = PYTHON_PATH.fullmatch(str(env.get(match['var']))) if match['var'] else None
                            on = ({paths[source['id']]} if source and source['id'] in paths else
                                  {f'unplaced {match["other"] or match["var"]}'})
                        where = f"{name} {job_id}: {step.get('name') or uses or 'a step'}"
                        found.setdefault((where, f"util/{match['module'] or match['name']}.py"), set()).update(on)
            for (where, script), on in sorted(found.items()):
                yield where, script, frozenset(on)


def floor_set(documents: dict[str, Any], latest: str) -> set[str]:
    """The scripts :func:`script_runs` finds on a :data:`FLOOR_PYTHONS` Python, and each script they import."""
    found = {script for _, script, pythons in script_runs(documents, latest) if pythons & FLOOR_PYTHONS}
    todo = sorted(found)
    while todo:
        path = ROOT / todo.pop()
        for name in util_imports(ast.parse(path.read_text(encoding='utf-8'), filename=str(path))):
            if name.startswith('util/') and name not in found:
                found.add(name)
                todo.append(name)
    return found


def formatted_strings(source: str) -> list[int]:
    """The line each f-string or t-string of ``source`` opens on: grammar newer than 3.5's."""
    found = []
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        prefix = re.match(r"[a-zA-Z]*", token.string)
        if token.type in FORMATTED or (token.type == tokenize.STRING and prefix is not None
                                       and FORMATTED_PREFIX.match(prefix.group(0))):
            found.append(token.start[0])
    return found


def workflows() -> dict[str, Any]:
    """Every workflow under :data:`tests._workflows.WORKFLOWS`, parsed, by file name."""
    return {path.name: _workflows.load(path.name) for path in sorted(_workflows.WORKFLOWS.glob('*.yml'))}


def vermin_targets(text: str) -> list[str]:
    """The targets of vermin configuration ``text``, read as vermin reads them: each line of ``[vermin] targets``."""
    parser = configparser.ConfigParser(allow_no_value=True)
    parser.read_string(text)
    value = parser.get('vermin', 'targets', fallback=None) or ''
    return [line.strip() for line in value.strip().splitlines() if line.strip()]


def constant_from_floor(operator_: str, version: tuple[int, int]) -> bool:
    """Whether ``python_version <operator_> version`` reads the same on every version from :data:`FLOOR`."""
    if operator_ in ('<', '>='):
        return version <= FLOOR
    return version < FLOOR


def setuptools_floors(pyproject: dict[str, Any]) -> list[tuple[tuple[int, int, int], str, tuple[int, int]]]:
    """Each setuptools floor of ``pyproject``'s build requirements, with the comparison its marker makes."""
    found = []
    for text in pyproject['build-system']['requires']:
        match = SETUPTOOLS_FLOOR.match(text)
        if match is None:
            raise AssertionError(f'{text!r} is no setuptools floor for the Pythons its marker names')
        major, minor, micro, op, python_major, python_minor = match.groups()
        found.append(((int(major), int(minor), int(micro)), op, (int(python_major), int(python_minor))))
    return found


def named_scripts(path: pathlib.Path, stems: set[str]) -> set[str]:
    """Each of ``stems``, scripts' names, the module at ``path`` names other than in a docstring: as ``<stem>.py``
    in a string, or as a string of the name alone, as ``load('<stem>')`` loads one."""
    tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    docstrings = {id(node.body[0].value) for node in ast.walk(tree)
                  if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                  and node.body and isinstance(node.body[0], ast.Expr)
                  and isinstance(node.body[0].value, ast.Constant)}
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            found.update(match['stem'] for match in SCRIPT_NAME.finditer(node.value))
            found.add(node.value)
    return found & stems


class RequiresPythonFloorTests(unittest.TestCase):
    """``requires-python``, the classifiers and the requirements agree on 3.5."""

    def setUp(self) -> None:
        self.pyproject = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))
        self.project = self.pyproject['project']

    def requirements(self) -> list[tuple[str, str]]:
        """Every requirement string, with where it is declared."""
        found = [('build-system.requires', text) for text in self.pyproject['build-system']['requires']]
        found += [('project.dependencies', text) for text in self.project['dependencies']]
        for extra, texts in self.project['optional-dependencies'].items():
            found += [(f'project.optional-dependencies.{extra}', text) for text in texts]
        return found

    def test_requires_python_is_floored_at_3_5(self) -> None:
        """The oldest CPython of .github/python-versions.toml, a KTLO leg's."""
        clauses = [clause.strip() for clause in self.project['requires-python'].split(',')]
        floors = [clause for clause in clauses if clause.startswith('>')]
        self.assertEqual(floors, ['>=3.5'])
        self.assertEqual(requires_python_floor(self.project['requires-python']), f'{FLOOR[0]}.{FLOOR[1]}')
        if not (ROOT / '.github').is_dir():
            self.skipTest('.github/ is not shipped in the source distribution')
        versions = read_tiers()[1]['cpython']
        oldest = min(versions, key=version_key)
        self.assertEqual(version_key(oldest), FLOOR)
        self.assertEqual(versions[oldest]['tier'], 'ktlo')

    def test_classifiers_claim_python_3_only_on_both_implementations(self) -> None:
        classifiers = set(self.project['classifiers'])
        self.assertIn('Programming Language :: Python :: 3 :: Only', classifiers)
        self.assertEqual({text for text in classifiers if ':: Implementation ::' in text}, {
            'Programming Language :: Python :: Implementation :: CPython',
            'Programming Language :: Python :: Implementation :: PyPy',
        })

    def test_no_marker_is_constant_from_the_floor(self) -> None:
        constant = [f'{where}: {text}' for where, text in self.requirements()
                    for operator_, major, minor in MARKER.findall(text)
                    if constant_from_floor(operator_, (int(major), int(minor)))]
        self.assertEqual(constant, [])
        self.assertTrue([text for _, text in self.requirements() if MARKER.search(text)], 'no marker was read')

    def test_a_marker_constant_from_the_floor_is_caught(self) -> None:
        """The fault case: a ``python_version`` marker below the floor, or ``<`` or ``>=`` the floor itself, reads
        the same on every version from it; one at the floor otherwise, or above it, does not."""
        below, floor, above = (f'{major}.{minor}' for major, minor in ((FLOOR[0], FLOOR[1] - 1), FLOOR,
                                                                       (FLOOR[0], FLOOR[1] + 1)))
        cases = (
            (f"tomli; python_version < '{floor}'", True), (f"tomli; python_version >= '{floor}'", True),
            (f"tomli; python_version <= '{below}'", True), (f"tomli; python_version > '{below}'", True),
            (f"tomli; python_version == '{below}'", True), (f"tomli; python_version != '{below}'", True),
            (f"tomli; python_version < '{above}'", False), (f"tomli; python_version>='{above}'", False),
            (f"tomli; python_version <= '{floor}'", False), (f'tomli; python_version > "{floor}"', False),
            (f"tomli; python_version == '{floor}'", False), (f"tomli; python_version != '{floor}'", False),
        )
        for text, constant in cases:
            with self.subTest(text=text):
                found = [constant_from_floor(op, (int(major), int(minor))) for op, major, minor in MARKER.findall(text)]
                self.assertEqual(found, [constant])


class VerminTargetTests(unittest.TestCase):
    """vermin checks the code against the ``requires-python`` floor."""

    def setUp(self) -> None:
        project = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))['project']
        self.floor = requires_python_floor(project['requires-python'])

    def test_vermin_targets_the_floor(self) -> None:
        """``X.Y-``: nothing needs a newer Python. A bare ``X.Y`` fails unless some code needs exactly that."""
        if not VERMIN_INI.is_file():
            self.skipTest('vermin.ini is not shipped in the source distribution')
        self.assertEqual(vermin_targets(VERMIN_INI.read_text(encoding='utf-8')), [f'{self.floor}-'])

    def test_no_makefile_recipe_overrides_the_target(self) -> None:
        if not MAKEFILE.is_file():
            self.skipTest('Makefile is not shipped in the source distribution')
        text = MAKEFILE.read_text(encoding='utf-8')
        flags = ' '.join(re.findall(r'(?m)^VERMIN_FLAGS\s*[:?+]?=\s*(.*)$', text))
        lines = [line.replace('$(VERMIN_FLAGS)', flags)
                 for line in text.splitlines() if re.match(r'\t\$\(RUN\) vermin\b', line)]
        self.assertTrue(lines, 'no Makefile recipe runs vermin')
        self.assertEqual([line for line in lines if VERMIN_OVERRIDE.search(line)], [])

    def test_the_floor_and_the_target_read_back_in_each_spelling(self) -> None:
        self.assertEqual(requires_python_floor('>=3.5, <4'), '3.5')
        for text in ('[vermin]\ntargets = 3.5-\n', '[vermin]\ntargets=3.5-\n', '[vermin]\ntargets: 3.5-\n'):
            with self.subTest(text=text):
                self.assertEqual(vermin_targets(text), ['3.5-'])
        self.assertIsNone(VERMIN_OVERRIDE.search('--eval-annotations -vv lorem tests/_tiers.py'))

    def test_a_target_off_the_floor_is_caught(self) -> None:
        """The fault case: none of these reads as the floor with a ``-``, or as no override."""
        for text in ('[vermin]\ntargets = 3.5\n', '[vermin]\ntargets = 3.4-\n', '[vermin]\n#targets = 3.5-\n',
                     '[vermin]\ntargets =\n  3.5-\n  3.6-\n', '[other]\ntargets = 3.5-\n'):
            with self.subTest(text=text):
                self.assertNotEqual(vermin_targets(text), ['3.5-'])
        with self.assertRaises(configparser.Error):
            vermin_targets('[vermin]\ntargets = 3.5-\ntargets = 3.6-\n')
        for requires in ('>3.5', '~=3.5', '>=3', '>=3.5, >=3.6', '<4'):
            with self.subTest(requires=requires):
                with self.assertRaises(AssertionError):
                    requires_python_floor(requires)
        for flags in ('-t=3.6-', '--target=3.6-', '--no-target', '--no-config-file', '--config-file x', '-c x'):
            with self.subTest(flags=flags):
                self.assertIsNotNone(VERMIN_OVERRIDE.search(f'--eval-annotations {flags} lorem'))


class LicenseMetadataTests(unittest.TestCase):
    """The license fields, and the setuptools that reads them."""

    def setUp(self) -> None:
        self.pyproject = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))

    def test_the_license_is_a_table_with_its_classifier_while_a_floor_reads_no_spdx_expression(self) -> None:
        """setuptools reads an SPDX ``license`` string from 77.0.1 alone, and the oldest Pythons' floors predate it,
        so the license stays a table, with its classifier."""
        self.assertLess(min(floor for floor, _, _ in setuptools_floors(self.pyproject)), FIRST_WITH_PEP_639)
        project = self.pyproject['project']
        self.assertEqual(project['license'], {'text': 'BSD 3-Clause License'})
        self.assertNotIn('license-files', project)
        self.assertEqual([text for text in project['classifiers'] if text.startswith('License ::')],
                         ['License :: OSI Approved :: BSD License'])

    def test_setuptools_is_floored_past_its_advisories_on_the_newest_pythons(self) -> None:
        """The floor the newest version classifier meets, and the conda recipe's, which builds on ``latest``."""
        self.assertEqual(setuptools_floors(self.pyproject), [
            ((65, 5, 1), '<', (3, 8)), ((70, 0, 0), '==', (3, 8)), ((78, 1, 1), '==', (3, 9)),
            (FIRST_PAST_ADVISORIES, '>=', (3, 10))])
        self.assertGreaterEqual(FIRST_PAST_ADVISORIES, FIRST_WITH_PEP_639, 'the floor should still read PEP 639')
        newest = max(version_key(match.group(1))
                     for match in map(VERSION_CLASSIFIER.match, self.pyproject['project']['classifiers']) if match)
        met = [floor for floor, op, python in setuptools_floors(self.pyproject) if OPERATORS[op](newest, python)]
        self.assertEqual(met, [FIRST_PAST_ADVISORIES])

        recipe = ROOT / 'conda' / 'lorem' / 'meta.yaml'
        if not recipe.is_file():
            self.skipTest('conda/ is not shipped in the source distribution')
        pins = {tuple(map(int, match.groups()))
                for match in map(RECIPE_SETUPTOOLS.match, recipe.read_text(encoding='utf-8').splitlines()) if match}
        self.assertEqual(pins, {FIRST_PAST_ADVISORIES})


class UtilFloorTests(unittest.TestCase):
    """#182: every :file:`util/` script parses at the floor of the Pythons it runs on, and a floor script imports
    only the standard library of :data:`~tests._util_floors.UTIL_FLOOR` and other floor scripts.

    ``feature_version`` is best-effort on a newer interpreter: there it rejects some
    newer grammar but reads PEP 701's f-strings. ``Compile the util scripts`` compiles
    the floor scripts on each KTLO leg and every script on each supported one, so it is
    the authoritative check of their grammar, as
    :file:`tests/project/test_compat_util_floor.py` pins.

    """

    def test_the_floors_are_the_oldest_cpythons_of_their_tiers(self) -> None:
        """:data:`~tests._util_floors.UTIL_FLOOR` is ``requires-python``'s, and :data:`SUPPORTED_FLOOR` the oldest
        supported CPython's."""
        self.assertEqual(UTIL_FLOOR, FLOOR)
        self.assertLess(UTIL_FLOOR, SUPPORTED_FLOOR)
        if not (ROOT / '.github').is_dir():
            self.skipTest('.github/ is not shipped in the source distribution')
        versions = read_tiers()[1]['cpython']
        supported = [version for version, entry in versions.items() if entry['tier'] == 'supported']
        self.assertEqual(min(map(version_key, supported)), SUPPORTED_FLOOR)

    def test_the_floor_scripts_parse_at_the_util_floor(self) -> None:
        """And hold no f-string, a 3.6 form that :func:`ast.parse` reads at any ``feature_version`` from 3.12 on."""
        self.assertEqual(formatted_strings("x = f'{1}'\ny = rb'x'\nz = (b'a',\n     Rf'a')\n"), [1, 4])
        for name in sorted(UTIL_FLOOR_SCRIPTS):
            with self.subTest(script=name):
                path = ROOT / name
                text = path.read_text(encoding='utf-8')
                ast.parse(text, filename=str(path), feature_version=UTIL_FLOOR)
                self.assertEqual(formatted_strings(text), [])

    def test_every_other_script_parses_at_the_supported_floor(self) -> None:
        """Grammar only: a newer standard library or typing name parses."""
        others = sorted({f'util/{path.name}' for path in (ROOT / 'util').glob('*.py')} - set(UTIL_FLOOR_SCRIPTS))
        self.assertTrue(others)
        for name in others:
            with self.subTest(script=name):
                path = ROOT / name
                ast.parse(path.read_text(encoding='utf-8'), filename=str(path), feature_version=SUPPORTED_FLOOR)

    def test_only_absolute_imports_are_read(self) -> None:
        tree = ast.parse('from .json import loads\nfrom util import _actions\n')
        self.assertEqual(util_imports(tree), {'util/_actions.py'})

    def test_the_floor_scripts_import_only_floor_scripts_and_the_floors_standard_library(self) -> None:
        """The running Python's :data:`sys.stdlib_module_names`, less :data:`NEWER_THAN_FLOOR`, each of which it
        holds."""
        self.assertEqual(sorted(name for name, since in NEWER_THAN_FLOOR.items()
                                if since <= sys.version_info[:2] and name not in sys.stdlib_module_names), [])
        allowed = (set(UTIL_FLOOR_SCRIPTS) | set(sys.stdlib_module_names)) - set(NEWER_THAN_FLOOR)
        for name in sorted(UTIL_FLOOR_SCRIPTS):
            with self.subTest(script=name):
                path = ROOT / name
                self.assertTrue(path.is_file(), f'{name} is no util/ script')
                imported = util_imports(ast.parse(path.read_text(encoding='utf-8'), filename=str(path)))
                self.assertEqual(sorted(imported - allowed), [])

    def test_each_module_every_leg_imports_naming_another_script_skips_or_reads_it(self) -> None:
        """A module :func:`tests._tiers.every_leg` lists, naming a script off the floor set other than in a docstring,
        skips below the Python it needs, :data:`GUARDED`, or only reads it, :data:`READS_ONLY`. A ``LATEST`` module
        runs on ``latest`` alone, so it may load any."""
        others = {path.stem for path in (ROOT / 'util').glob('*.py')} - {
            pathlib.PurePosixPath(name).stem for name in UTIL_FLOOR_SCRIPTS}
        unguarded, guarded, readers = [], set(), set()
        for shown in _tiers.every_leg():
            path = ROOT / shown
            named = named_scripts(path, others)
            branches = _tiers.branches_on_interpreter(str(path))
            if named and shown in READS_ONLY:
                readers.add(shown)
                self.assertFalse(branches, f'{shown} skips, so it is no reader only')
            elif named and shown in GUARDED:
                guarded.add(shown)
                self.assertTrue(branches, f'{shown} loads {", ".join(sorted(named))} on every leg')
            elif named:
                unguarded.append(f'{shown}: {", ".join(sorted(named))}')
        self.assertEqual(unguarded, [])
        self.assertEqual(sorted(READS_ONLY), sorted(readers), 'a reader listed names no such script')
        self.assertEqual(sorted(GUARDED), sorted(guarded), 'a guarded module listed names no such script')


class UtilFloorSetTests(unittest.TestCase):
    """#182: :data:`UTIL_FLOOR_SCRIPTS` is what the workflows run on a KTLO leg's Python."""

    def setUp(self) -> None:
        if not _workflows.WORKFLOWS.is_dir():
            self.skipTest('.github/ is not shipped in the source distribution')
        self.latest = live_outputs()['latest']
        self.documents = workflows()
        self.runs = list(script_runs(self.documents, self.latest))

    def test_the_floor_set_is_what_the_workflows_run_on_such_a_python(self) -> None:
        where: dict[str, list[str]] = {}
        for place, script, pythons in self.runs:
            where.setdefault(script, []).append(f'{place} on {"/".join(sorted(pythons))}')
        found = floor_set(self.documents, self.latest)
        extra = {script: where.get(script, ['imported']) for script in sorted(found - set(UTIL_FLOOR_SCRIPTS))}
        self.assertEqual(extra, {}, 'runs on a floor Python, so it is held to the floor')
        self.assertEqual(sorted(set(UTIL_FLOOR_SCRIPTS) - found), [], 'runs on no floor Python, so it leaves the list')

    def test_every_python_a_script_runs_on_is_known(self) -> None:
        unknown = [f'{place}: {script} on {python}' for place, script, pythons in self.runs
                   for python in sorted(pythons - KNOWN_PYTHONS)]
        self.assertEqual(unknown, [])

    def test_each_latest_is_the_version_files(self) -> None:
        """Each setup-python :data:`LATEST_VERSION` reads as ``latest`` resolves to the script's ``latest``."""
        resolved = [(name, job_id, resolve(name, job_id, version))
                    for name, document in self.documents.items() for job_id, job in document['jobs'].items()
                    for step in job.get('steps') or []
                    for version in [str((step.get('with') or {}).get('python-version'))]
                    if str(step.get('uses', '')).startswith('actions/setup-python@')
                    and LATEST_VERSION.fullmatch(version)]
        self.assertTrue(resolved)
        for name, job_id, version in resolved:
            with self.subTest(workflow=name, job=job_id):
                self.assertEqual(version, self.latest)

    def test_every_other_script_runs_on_latest_the_image_or_conda_alone(self) -> None:
        """No leg's own Python, which may be older than ubuntu-latest's ``python3``; and :data:`OFF_LATEST`, exact."""
        others = {f'util/{path.name}' for path in (ROOT / 'util').glob('*.py')} - set(UTIL_FLOOR_SCRIPTS)
        found: dict[str, set[str]] = {}
        for _, script, pythons in self.runs:
            if script in others and pythons - {'latest'}:
                found.setdefault(script, set()).update(pythons - {'latest'})
        self.assertEqual(found, OFF_LATEST)
        self.assertTrue([script for _, script, _ in self.runs if script in others])

    def test_read_the_docs_runs_no_util_script(self) -> None:
        """Neither :file:`.readthedocs.yaml`'s commands nor :file:`docs/source/conf.py`'s imports."""
        config = (ROOT / '.readthedocs.yaml').read_text(encoding='utf-8')
        self.assertEqual([match.group(0) for match in RUN.finditer(config)], [])
        conf = ROOT / 'docs' / 'source' / 'conf.py'
        found = util_imports(ast.parse(conf.read_text(encoding='utf-8'), filename=str(conf)))
        self.assertEqual(sorted(name for name in found if name.startswith('util/')), [])

    def test_the_derivation_sees_each_python(self) -> None:
        """The fault cases: a step on each Python, or reaching a script each way, is read as it runs."""
        latest = {'uses': 'actions/setup-python@x', 'with': {'python-version': '${{ steps.v.outputs.latest }}'}}
        leg = {'uses': 'actions/setup-python@x', 'with': {'python-version': '${{ matrix.python-version }}'}}
        conda = {'uses': 'conda-incubator/setup-miniconda@x'}
        run = {'run': 'python util/bump_version.py'}
        legs_of = {'strategy': {'matrix': {'python-version': ['3.11', '3.15']}}}
        ktlo_legs = {'strategy': {'matrix': {'python-version': ['3.5', 'pypy3.8', '3.15']}}}
        covered = {'strategy': {'matrix': {'python-version': ['3.11', '3.15'],
                                           'include': [{'python-version': '3.15', 'coverage': True}]}}}
        placed = {'runs-on': "${{ matrix.os || 'ubuntu-latest' }}", 'container': '${{ matrix.container }}',
                  'strategy': {'matrix': {'python-version': ['3.11'], 'include': [
                      {'python-version': '3.5', 'ktlo': True, 'container': 'python:3.5'},
                      {'python-version': '3.7', 'ktlo': True, 'os': 'ubuntu-22.04'}]}}}
        aside = dict(latest, **{'with': dict(latest['with'], **{'update-environment': False})})
        watcher = dict(aside, id='w')
        by_path = {'run': '"$W" util/bump_version.py', 'env': {'W': '${{ steps.w.outputs.python-path }}'}}
        for steps, job, expected in (
                ([{'run': 'python3 util/bump_version.py'}], {}, {'image'}),
                ([latest, {'run': 'python util/bump_version.py --print-version'}], {}, {'latest'}),
                ([leg, {'run': 'version="$(python util/bump_version.py)"'}], {},
                 {'setup-python ${{ matrix.python-version }}'}),
                ([leg, run], legs_of, {'leg', 'latest'}),
                ([leg, run], ktlo_legs, {'ktlo', 'latest'}),
                ([leg, dict(run, **{'if': "${{ matrix.python-version == '3.15' }}"})], legs_of, {'latest'}),
                ([leg, dict(run, **{'if': '${{ !cancelled() && matrix.coverage }}'})], covered, {'latest'}),
                ([dict(leg, **{'if': '${{ !matrix.container }}'}), run], placed, {'leg', 'ktlo'}),
                ([{'run': 'python3 util/bump_version.py'}], placed, {'image', 'ktlo'}),
                ([latest, {'run': '/usr/bin/python3 util/bump_version.py'}], placed, {'image', 'ktlo'}),
                ([{'run': 'python3 util/bump_version.py'}], {'runs-on': 'ubuntu-22.04'}, {'image ubuntu-22.04'}),
                ([latest, {'run': '/usr/bin/python3 util/bump_version.py'}], {}, {'image'}),
                ([latest, conda, dict(run, shell='bash -el {0}')], {}, {'conda'}),
                ([latest, dict(conda, **{'if': "${{ steps.p.outcome == 'success' }}"}),
                  dict(run, shell='bash -el {0}')], {}, {'conda', 'latest'}),
                ([latest, conda, run], {}, {'latest'}),
                ([latest, conda, run], {'defaults': {'run': {'shell': 'bash -l {0}'}}}, {'conda'}),
                ([latest, conda, {'run': '"${pythonLocation}/bin/python" util/bump_version.py',
                                  'shell': 'bash -el {0}'}], {}, {'latest'}),
                ([{'run': '"${pythonLocation}/bin/python" util/bump_version.py'}], {}, {'unset pythonLocation'}),
                ([dict(latest, **{'if': "${{ steps.c.outcome == 'success' }}"}),
                  {'run': '"${pythonLocation}/bin/python" util/bump_version.py'}], {},
                 {'latest', 'unset pythonLocation'}),
                ([{'run': '"$(command -v python || command -v python3)" util/bump_version.py'}], {}, {'image'}),
                ([watcher, by_path], {}, {'latest'}),
                ([dict(leg, id='w', **{'with': dict(leg['with'], **{'update-environment': False})}), by_path],
                 legs_of, {'leg', 'latest'}),
                ([latest, dict(by_path, env={'W': '${{ steps.x.outputs.python-path }}'})], {}, {'unplaced W'}),
                ([leg, run], {'strategy': {'matrix': {'python-version': ['']}}}, {'image'}),
                ([aside, {'run': 'python3 util/bump_version.py'}], {}, {'image'}),
                ([{'run': '"$W" util/bump_version.py'}], {}, {'unplaced W'}),
                ([latest, {'run': '"$(command -v python3)" util/bump_version.py'}], {},
                 {'unplaced "$(command -v python3)"'}),
                ([{'run': 'python3 "${RUNNER_TEMP}/bump_version.py" --item 1'}], {}, {'image'}),
                ([{'run': 'python -I -X dev -m util.bump_version'}], {}, {'image'}),
                ([latest, {'run': 'python util/cap_file_size.py python util/bump_version.py'}], {}, {'latest'}),
                ([dict(latest, **{'if': 'false'}), run], {}, {'image'}),
                ([dict(latest, **{'if': "${{ steps.c.outcome == 'success' }}"}), run], {}, {'image', 'latest'}),
                ([{'uses': 'actions/setup-python@x', 'with': {'python-version': '3.13'}}, run], {},
                 {'setup-python 3.13'}),
                ([run], {'container': 'python:3.11'}, {'container python:3.11'}),
                ([{'run': '# python3 util/bump_version.py\npython3 -m compileall -q util/bump_version.py'}], {}, None),
                ([{'run': 'python3 util/missing.py; cat util/bump_version.py'}], {}, None)):
            with self.subTest(steps=steps, job=job):
                documents = {'probe.yml': {'jobs': {'probe': dict({'runs-on': IMAGE}, **job, steps=steps)}}}
                found = {script: set(pythons) for _, script, pythons in script_runs(documents, '3.15')
                         if script == 'util/bump_version.py'}
                self.assertEqual(found, {} if expected is None else {'util/bump_version.py': expected})
        documents = {'probe.yml': {'defaults': {'run': {'shell': 'bash -el {0}'}}, 'jobs': {'probe': {
            'runs-on': IMAGE, 'steps': [latest, conda, run]}}}}
        self.assertEqual([pythons for _, _, pythons in script_runs(documents, '3.15')], [frozenset({'conda'})])
        for job, expected in (({}, set()),
                              (ktlo_legs, {'util/stable_branch.py', 'util/sync_develop.py', 'util/_actions.py'})):
            with self.subTest(job=job):
                documents = {'probe.yml': {'jobs': {'probe': dict({'runs-on': IMAGE}, **job, steps=[
                    leg, {'run': 'python3 util/stable_branch.py'}])}}}
                self.assertEqual(floor_set(documents, '3.15'), expected)


class ScriptNameTests(unittest.TestCase):
    """:data:`RUN` and :data:`SCRIPT_NAME` read a script's name whole, from text alone, so in the sdist too."""

    def test_a_hyphenated_script_name_is_read_whole(self) -> None:
        """No :file:`util/` script has a hyphen, so the patterns are read on the text alone."""
        self.assertEqual([match['name'] for match in RUN.finditer('python util/conda-build.py')], ['conda-build'])
        self.assertEqual([match['stem'] for match in SCRIPT_NAME.finditer("'util/conda-build.py'")], ['conda-build'])


class ConditionTests(unittest.TestCase):
    """:func:`outcomes` reads a step's ``if:`` through :func:`~tests._workflows.parse_condition`, function calls
    included, and refuses a form outside its subset."""

    def test_each_form_reads_as_it_can_hold(self) -> None:
        leg = {'python-version': '3.11', 'os': 'ubuntu-latest'}
        for condition, expected in ((None, {True}), (True, {True}), (False, {False}), ('false', {False}),
                                    ("${{ matrix.python-version == '3.11' }}", {True}),
                                    ("matrix.python-version != '3.11'", {False}),
                                    ('${{ steps.v.outputs.version == matrix.python-version }}', {True, False}),
                                    ('${{ always() }}', {True}), ('${{ !cancelled() }}', {True, False}),
                                    ('${{ success() }}', {True, False}),
                                    ("${{ failure() && steps.r.outcome == 'failure' }}", {True, False}),
                                    ('${{ fromJSON(steps.v.outputs.ok) }}', {True, False}),
                                    ("${{ startsWith(github.ref, 'refs/tags/') }}", {True, False}),
                                    ("${{ contains(matrix.os, 'UBUNTU') }}", {True}),
                                    ("${{ contains(fromJSON('[1, 2]'), 3) || !(matrix.os) }}", {False}),
                                    ("${{ case(matrix.coverage, 'yes', '') == '' && 0 == '' }}", {True})):
            with self.subTest(condition=condition):
                self.assertEqual(outcomes(condition, leg), expected)

    def test_each_function_and_comparison_reads_as_actions_does(self) -> None:
        """PyPCAPKit's rows: strings compare without case, in ``==``, ``startsWith`` and ``contains``; ``contains``
        over an array is membership; ``case`` returns the first true predicate's value, else its default; ``0`` is
        false; ``&&`` binds tighter than ``||``; ``||`` reads no operand past the one that decides it. And what the
        evaluator states besides: ``!`` binds tighter than ``==``, ``||`` returns an operand, not a boolean, ``''`` is
        false, ``null`` compares as ``0`` and reads as ``''``, ``true`` compares as ``1`` and an array as no number,
        and ``${{true}}`` needs no spaces."""
        context = {'a': {'b-c': 'X'}, 'needs': {'v': {'result': 'skipped'}}}
        for condition, expected in (("${{ 'SUCCESS' == 'success' }}", True), ("${{ 'it''s' == 'IT''S' }}", True),
                                    ("${{ startsWith('V1.5.0', 'v') }}", True),
                                    ("${{ startsWith('v1.5.0', 'V') }}", True),
                                    ("${{ contains('conda-1.5.0+0', 'CONDA-') }}", True),
                                    ('${{ contains(fromJSON(\'["success","skipped"]\'), needs.v.result) }}', True),
                                    ('${{ contains(fromJSON(\'["success","skipped"]\'), \'failure\') }}', False),
                                    ('${{ contains(fromJSON(\'["success"]\'), \'succ\') }}', False),
                                    ("${{ case(a.b-c != '', 'yes', 'no') == 'yes' }}", True),
                                    ("${{ case(a.d == 'x', 'yes', a.b-c == 'x', 'it''s', 'no') == 'it''s' }}", True),
                                    ("${{ case(true, 'first', true, 'second', 'no') == 'first' }}", True),
                                    ("${{ case(a.d == 'x', 'yes', 'no') == 'no' }}", True),
                                    ("${{ false || true && false }}", False), ("${{ true || false && false }}", True),
                                    ("${{ !a.b-c == 'other' }}", False), ("${{ (a.d || 'x') == 'x' }}", True),
                                    ("${{ '' }}", False), ("${{ a.d == 0 }}", True),
                                    ("${{ true || steps.nope.outputs.x == 'y' }}", True),
                                    ('${{ 0 }}', False), ("${{ 25 == '25' }}", True), ("${{ 'true' == true }}", False),
                                    ("${{ contains(null, 'l') }}", False), ("${{ contains('', null) }}", True),
                                    ('${{ 0 == a.d }}', True),
                                    ('${{ true == true }}', True), ('${{ true == 1 }}', True),
                                    ('${{ 1 == true }}', True), ("${{ fromJSON('[1]') == 1 }}", False),
                                    ("${{ startsWith('a-v1', 'v') }}", False), ('${{true}}', True),
                                    ("${{ case(false, 'a', true, '', 'c') == '' }}", True)):
            with self.subTest(condition=condition):
                self.assertIs(evaluate_condition(condition, context), expected)

    def test_a_path_can_read_as_a_value_the_condition_does_not_name(self) -> None:
        self.assertEqual(outcomes("${{ steps.a.outputs.v == '' || steps.a.outputs.v == 'x' }}", {}), {True, False})

    def test_a_form_outside_the_subset_raises(self) -> None:
        for condition in ('${{ toJSON(github) }}', '${{ case(true) }}', '${{ case(true, 1) }}',
                          "${{ case(true, 'a', false, 'b') }}", '${{ always(1) }}', '${{ github.ref == }}',
                          '${{ (github.ref }}', "${{ github.ref 'x' }}", '${{ a ~ b }}', '${{ && }}',
                          "${{ github.ref }} == ${{ 'x' }}", '${{ == true) }}'):
            with self.subTest(condition=condition), self.assertRaises(UnsupportedExpression):
                outcomes(condition, {})
        for status in ('cancelled', 'success', 'failure'):
            with self.subTest(status=status), self.assertRaises(UnsupportedExpression):
                evaluate_condition(f'{status}()', {})
        with self.assertRaises(UnsupportedExpression):
            evaluate_condition('steps.x.outcome', {'matrix': {}})
        # Half a template is no expression, whatever the rest would read as.
        for condition in ('${{ github.ref', 'github.ref }}'):
            with self.subTest(condition=condition), self.assertRaises(UnsupportedExpression):
                parse_condition(condition)

    def test_an_array_or_an_object_is_true_and_has_no_property(self) -> None:
        """An array or an object reads as true, and a path past an array reads as ``null``, as Actions reads them."""
        context = {'a': {'l': ['x'], 'o': {}}}
        for condition in ("${{ fromJSON('[]') }}", "${{ fromJSON('{}') }}", '${{ a.l }}', '${{ a.o }}',
                          '${{ a.l.x == null }}'):
            with self.subTest(condition=condition):
                self.assertIs(evaluate_condition(condition, context), True)


if __name__ == '__main__':
    unittest.main()
