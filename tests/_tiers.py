# -*- coding: utf-8 -*-
"""The test tiers (#172): which test modules every CI leg runs, read from their source.

Each test module, a file discovery loads under :file:`tests/`, is in one of two tiers, after PyPCAPKit's:

* ``ALL`` runs on every leg. A module joins it with a module-level ``__tier__ = 'ALL'``, under a
  ``#: Test tier (#172): <reason>`` comment.
* ``LATEST`` runs on ``latest`` alone, with the whole suite. A module stating no tier is ``LATEST``, and
  ``__tier__ = 'LATEST'`` records why one someone might expect on every leg is not.

The marker is read by AST, or by the module's text where the running Python cannot parse it, and never by
importing the module, so a ``LATEST`` module may use syntax the oldest leg cannot parse. Where :data:`VARIABLE`
is ``ALL``, the ``load_tests`` hook of each test package loads the ``ALL`` modules alone (:func:`load`); unset or
empty, discovery runs as it would without the hook.

Run as a script, it prints :func:`every_leg`, the files the Makefile's vermin targets check. Every leg runs this
module, so it keeps to Python 3.11.

"""

import ast
import fnmatch
import importlib
import os
import re
import sys
import traceback
import unittest

#: The repository root, or the extracted sdist's.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
#: The test package.
TESTS = os.path.join(ROOT, 'tests')
#: The tier every leg runs, and the one ``latest`` alone adds.
TIER_ALL = 'ALL'
TIER_LATEST = 'LATEST'
TIERS = (TIER_ALL, TIER_LATEST)
#: The tier of a module that states none.
DEFAULT_TIER = TIER_LATEST
#: The module-level name a test module states its tier with, and the comment it sits under.
MARKER = '__tier__'
REASON = '#: Test tier (#172): '
#: The environment variable a leg off ``latest`` sets to ``ALL``, to run that tier alone.
VARIABLE = 'LOREM_TEST_TIER'
#: Discovery's default pattern, and the file names it imports, as :mod:`unittest.loader` has them.
PATTERN = 'test*.py'
VALID_MODULE_NAME = re.compile(r'[_a-z]\w*\.py$', re.IGNORECASE)
#: A line opening with the marker, and one stating a tier, for a module the running Python cannot parse.
_MARKER_START = re.compile(r'__tier__(?!\w)')
_MARKER_LINE = re.compile(r'''__tier__\s*(?::[^=]*)?=\s*(?P<quote>['"])(?P<tier>\w*)(?P=quote)\s*(?:#.*)?$''')
#: What a module asks of the running interpreter when it compares it, and the names it may import bare.
_INTERPRETER_FACTS = frozenset({'version_info', 'hexversion', 'implementation', 'python_implementation',
                                'python_version', 'python_version_tuple'})
_INTERPRETER_NAMES = frozenset({'version_info', 'hexversion'})
#: Attributes of :mod:`sys` whose use alone asks which build is running, and the builtins that probe it.
_BUILD_FACTS = frozenset({'flags', '_is_gil_enabled'})
_PROBES = frozenset({'hasattr', 'getattr'})


class InvalidTierError(ValueError):
    """A test module's ``__tier__`` is not one module-level string literal naming a tier."""


def _inside(path, directory):
    """``path`` relative to ``directory``, or None where it is not inside it: outside it, or on another drive, where
    :func:`os.path.relpath` raises :exc:`ValueError` on Windows."""
    try:
        found = os.path.relpath(os.path.abspath(path), os.path.abspath(directory))
    except ValueError:
        return None
    return None if found == os.pardir or found.startswith(os.pardir + os.sep) else found


def relative(path):
    """``path`` relative to :data:`ROOT`, with ``/`` separators, or None where it is not under :data:`ROOT`."""
    found = _inside(path, ROOT)
    return None if found is None else found.replace(os.sep, '/')


def shown(path):
    """``path`` as a message names it: :func:`relative` where it is under :data:`ROOT`, else absolute, with ``/``
    separators either way."""
    found = relative(path)
    return os.path.abspath(path).replace(os.sep, '/') if found is None else found


def _read(path):
    with open(path, encoding='utf-8') as file:
        return file.read()


def _string(node):
    """The value of the string literal ``node``, or None: an ``ast.Str`` before Python 3.8, an ``ast.Constant``
    since."""
    kind = type(node).__name__
    value = getattr(node, 'value', None) if kind == 'Constant' else getattr(node, 's', None) if kind == 'Str' else None
    return value if isinstance(value, str) else None


def _assigns_marker(node):
    """Whether the statement ``node`` assigns :data:`MARKER` by name."""
    if isinstance(node, ast.Assign):
        return any(isinstance(target, ast.Name) and target.id == MARKER for target in node.targets)
    return (isinstance(node, getattr(ast, 'AnnAssign', ())) and isinstance(node.target, ast.Name)
            and node.target.id == MARKER)


def _tier_by_text(where, source):
    """The tier ``source`` states on a line of its own, for a module the running Python cannot parse."""
    lines = [(number, line) for number, line in enumerate(source.splitlines(), 1) if _MARKER_START.match(line)]
    if not lines:
        return None
    if len(lines) > 1:
        raise InvalidTierError('{} assigns {} on {} lines; state the tier once'.format(where, MARKER, len(lines)))
    number, line = lines[0]
    found = _MARKER_LINE.match(line)
    if found is None or found.group('tier') not in TIERS:
        raise InvalidTierError('{}:{}: {!r} does not set {} to one of the string literals {}'.format(
            where, number, line, MARKER, ', '.join(map(repr, TIERS))))
    return found.group('tier')


def declared_tier(path):
    """The tier the test module at ``path`` states with :data:`MARKER`, or None where it states none.

    Raises:
        InvalidTierError: The marker is not one of :data:`TIERS` as a string literal, is assigned more than
            once, or is assigned anywhere but at the module's top level.

    """
    source = _read(path)
    if MARKER not in source:
        return None
    where = shown(path)
    try:
        tree = ast.parse(source, filename=path)
    except (SyntaxError, ValueError):
        return _tier_by_text(where, source)
    top = [node for node in tree.body if _assigns_marker(node)]
    stores = [node for node in ast.walk(tree)
              if isinstance(node, ast.Name) and node.id == MARKER and isinstance(node.ctx, ast.Store)]
    if len(top) > 1 or len(stores) != len(top):
        raise InvalidTierError('{} assigns {} {} times, {} of them at module level; state the tier once, at '
                               'module level'.format(where, MARKER, len(stores), len(top)))
    if not top:
        return None
    node = top[0].value
    value = _string(node) if node is not None else None
    if value not in TIERS:
        given = 'nothing' if node is None else repr(value) if value is not None else 'a ' + type(node).__name__
        raise InvalidTierError('{}:{}: {} is set to {}, not one of the string literals {}'.format(
            where, top[0].lineno, MARKER, given, ', '.join(map(repr, TIERS))))
    return value


def _marker_line(source):
    """The 1-based line of ``source``'s module-level marker, or None: by AST, or by text where it does not
    parse."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        lines = [number for number, line in enumerate(source.splitlines(), 1) if _MARKER_START.match(line)]
        return lines[0] if len(lines) == 1 else None
    top = [node.lineno for node in tree.body if _assigns_marker(node)]
    return top[0] if len(top) == 1 else None


def reason(path):
    """The reason the module at ``path`` gives for its tier, or None: the ``#:`` comment lines directly above its
    marker, the first opening with :data:`REASON`, joined, past that prefix. None too where it states no tier."""
    source = _read(path)
    number = _marker_line(source) if MARKER in source else None
    if number is None:
        return None
    comment = []
    for line in reversed(source.splitlines()[:number - 1]):
        if not line.startswith('#: '):
            break
        comment.insert(0, line)
    if not comment or not comment[0].startswith(REASON):
        return None
    found = ' '.join([comment[0][len(REASON):]] + [line[len('#: '):] for line in comment[1:]]).strip()
    return found or None


def module_tier(path):
    """The tier of the test module at ``path``: its :func:`declared_tier`, or :data:`DEFAULT_TIER`."""
    return declared_tier(path) or DEFAULT_TIER


def _compares_interpreter(node):
    """Whether ``node`` compares the running interpreter, as ``sys.version_info < (3, 8)`` does."""
    if not isinstance(node, ast.Compare):
        return False
    for operand in [node.left] + list(node.comparators):
        for part in ast.walk(operand):
            if isinstance(part, ast.Name) and part.id in _INTERPRETER_NAMES:
                return True
            if (isinstance(part, ast.Attribute) and part.attr in _INTERPRETER_FACTS
                    and isinstance(part.value, ast.Name) and part.value.id in ('sys', 'platform')):
                return True
            if (isinstance(part, ast.Attribute) and part.attr == 'maxsize' and isinstance(part.value, ast.Name)
                    and part.value.id == 'sys'):
                return True
    return False


def _probes_interpreter(node):
    """Whether ``node`` asks which build is running outside a comparison: ``sys.flags``,
    ``sys._is_gil_enabled``, ``sysconfig.get_config_var()``, or ``hasattr``/``getattr`` on :mod:`sys`."""
    if isinstance(node, ast.Attribute):
        return node.attr in _BUILD_FACTS and isinstance(node.value, ast.Name) and node.value.id == 'sys'
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Attribute) and func.attr == 'get_config_var':
        return isinstance(func.value, ast.Name) and func.value.id == 'sysconfig'
    if isinstance(func, ast.Name) and func.id == 'get_config_var':
        return True
    return (isinstance(func, ast.Name) and func.id in _PROBES and bool(node.args)
            and isinstance(node.args[0], ast.Name) and node.args[0].id == 'sys')


def branches_on_interpreter(path):
    """Whether the module at ``path`` itself asks which interpreter runs it, so it must state its tier.

    Syntactic and best-effort: :mod:`sys` under an alias, or a gate in a helper the module calls, is not seen,
    and a module the running Python cannot parse asks nothing here.

    """
    try:
        tree = ast.parse(_read(path), filename=path)
    except (SyntaxError, ValueError):
        return False
    return any(_compares_interpreter(node) or _probes_interpreter(node) for node in ast.walk(tree))


def test_modules(start=None, pattern=PATTERN):
    """The test modules discovery finds under ``start``, :data:`TESTS` by default, as absolute paths in its order:
    each directory's entries sorted, a package, a directory holding an ``__init__.py``, where its name sorts."""
    start = TESTS if start is None else start
    found = []
    for name in sorted(os.listdir(start)):
        path = os.path.join(start, name)
        if os.path.isfile(path):
            if VALID_MODULE_NAME.match(name) and fnmatch.fnmatch(name, pattern):
                found.append(path)
        elif os.path.isfile(os.path.join(path, '__init__.py')):
            found.extend(test_modules(path, pattern))
    return found


def tier_modules(tier, start=None):
    """The test modules of ``tier`` under ``start``, as :func:`test_modules` lists them."""
    return [path for path in test_modules(start) if module_tier(path) == tier]


def _module_files(base, parts):
    """The file of each module on the way to the dotted name ``parts`` under the directory ``base``, ``base``'s own
    ``__init__.py`` first."""
    found = []
    for end in range(len(parts) + 1):
        stem = os.path.join(base, *parts[:end])
        for path in ((stem + '.py',) if end else ()) + (os.path.join(stem, '__init__.py'),):
            if os.path.isfile(path):
                found.append(os.path.abspath(path))
                break
    return found


def _module_name(path):
    """The dotted name the module at ``path`` imports as: from :data:`ROOT`, discovery's top-level directory, where
    it is under it, and otherwise from the top of its own packages."""
    found = relative(path)
    if found is None:
        directory, found = os.path.split(os.path.abspath(path))
        while os.path.isfile(os.path.join(directory, '__init__.py')):
            directory, package = os.path.split(directory)
            if not package:  # a drive's or the file system's root
                break
            found = package + '/' + found
    name = os.path.splitext(found)[0].replace('/', '.')
    return name[:-len('.__init__')] if name.endswith('.__init__') else name


def imported(path):
    """The files under :data:`TESTS` the module at ``path`` imports, by an ``import`` or ``from`` anywhere in it,
    with the ``__init__.py`` of each package on the way: an absolute import from :data:`ROOT`, as the suite imports
    it, and a relative one from the module's own package."""
    tree = ast.parse(_read(path), filename=path)
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.update(_module_files(ROOT, alias.name.split('.')))
        elif isinstance(node, ast.ImportFrom):
            base, parts = ROOT, node.module.split('.') if node.module else []
            if node.level:
                base = os.path.dirname(os.path.abspath(path))
                for _ in range(node.level - 1):
                    base = os.path.dirname(base)
            found.update(_module_files(base, parts))
            for alias in node.names:
                if alias.name != '*':
                    found.update(_module_files(base, parts + [alias.name]))
    return {module for module in found if _inside(module, TESTS) is not None}


def every_leg():
    """What a leg running the ``ALL`` tier alone imports from :file:`tests/`, sorted, each as :func:`shown` names it:
    each ``ALL`` module, the hook and this module, and what they import, transitively, with the ``__init__.py`` of
    each package on the way."""
    todo = [os.path.join(TESTS, '__init__.py'), os.path.join(TESTS, '_tiers.py')] + tier_modules(TIER_ALL)
    seen = set()
    while todo:
        path = os.path.abspath(todo.pop())
        if path not in seen:
            seen.add(path)
            todo.extend(imported(path))
            directory = os.path.dirname(path)
            while _inside(directory, TESTS) is not None and os.path.isfile(os.path.join(directory, '__init__.py')):
                todo.append(os.path.join(directory, '__init__.py'))
                directory = os.path.dirname(directory)
    return sorted(shown(path) for path in seen)


def selected(environ=None):
    """The tier :data:`VARIABLE` selects: :data:`TIER_ALL`, or None, unset or empty, for every module.

    Raises:
        ValueError: It is set to anything else.

    """
    value = (os.environ if environ is None else environ).get(VARIABLE, '')
    if value not in ('', TIER_ALL):
        raise ValueError('{}={!r}: set it to {!r} to run that tier alone, or leave it empty to run every '
                         'test module'.format(VARIABLE, value, TIER_ALL))
    return value or None


def _failed(loader, name, message, skip=False):
    """A test standing for the module ``name``, which fails with ``message``, or skips, as discovery reports a
    module it cannot import."""
    def test(self):
        if skip:
            raise unittest.SkipTest(message)
        raise ImportError(message)
    if not skip:
        loader.errors.append(message)
    return type('ModuleImportFailure', (unittest.TestCase,), {name: test})(name)


def load(loader, tests, pattern, start):
    """A test package's ``load_tests``: what discovery loads under ``start``, every module or, where
    :data:`VARIABLE` is ``ALL``, the ``ALL`` modules alone, importing no other."""
    pattern = pattern or PATTERN
    if selected() is None:
        tests.addTests(loader.discover(start, pattern, ROOT))
        return tests
    for path in test_modules(start, pattern):
        name = _module_name(path)
        try:
            if module_tier(path) != TIER_ALL:
                continue
            module = importlib.import_module(name)
        except unittest.SkipTest as error:
            tests.addTest(_failed(loader, name, str(error), skip=True))
        except Exception:
            tests.addTest(_failed(loader, name, 'Failed to load test module: {}\n{}'.format(
                name, traceback.format_exc())))
        else:
            tests.addTests(loader.loadTestsFromModule(module, pattern=pattern))
    return tests


if __name__ == '__main__':
    sys.stdout.write(''.join(path + '\n' for path in every_leg()))
