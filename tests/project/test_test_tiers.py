# -*- coding: utf-8 -*-
"""#181: the test tiers of #172, read from each module's source, and the hook that runs a leg's.

* :class:`TestTheMarker` -- a module states its tier with one module-level ``__tier__``, ``'ALL'`` or ``'LATEST'``,
  under a ``#: Test tier (#172):`` reason, read by AST or, where this Python cannot parse the module, by its
  text. Anything else fails, no marker is ``LATEST``, and a module comparing the interpreter states its tier.
* :class:`TestAPathOffTheRoot` -- a module outside :data:`ROOT`, or on another drive, as a Windows runner's
  temporary directory is: :func:`~tests._tiers.relative` is None, a message names it whole, and its module name
  and imports are its own.
* :class:`TestTheSuite` -- the tiers partition the suite: the package tests are ``ALL``, those under
  :file:`tests/project/` ``LATEST`` but :data:`PROJECT_ALL`, and an ``ALL`` module imports no ``LATEST`` one.
* :class:`TestTheHook` -- ``unittest discover -s tests -t .`` calls each package's hook, which loads every module
  where :data:`~tests._tiers.VARIABLE` is unset and, where it is ``ALL``, the ``ALL`` modules alone, importing no
  other: run with a copy of the hook in a scratch tree, and over this tree in-process.
* :class:`TestTheLegs` -- each Unit Tests leg off ``latest`` sets the variable on its tests step, and no other
  step running the suite sets it.
* :class:`TestVermin` -- the Makefile's vermin targets check :mod:`lorem` and exactly
  :func:`~tests._tiers.every_leg`.

The tier reader runs in every leg's hook, so this module runs on every leg and keeps to Python 3.5. The workflow
tests need PyYAML, and the sdist ships neither :file:`.github/` nor the Makefile, so those skip there.

"""

#: Test tier (#172): the tier reader runs in every leg's hook, on that leg's own parser.
__tier__ = 'ALL'

import ast
import importlib.util
import ntpath
import os
import re
import shutil
import subprocess  # nosec B404
import sys
import tempfile
import unittest
from unittest import mock

from tests import _tiers
from tests._workflow_files import names, needs_tree, needs_yaml, steps, workflow

ROOT = _tiers.ROOT
MAKEFILE = os.path.join(ROOT, 'Makefile')
#: The modules under :file:`tests/project/` that run on every leg, each for the reason its marker gives.
PROJECT_ALL = frozenset({'tests/project/test_ci_scripts.py', 'tests/project/test_file_size_caps.py',
                         'tests/project/test_readme_examples.py', 'tests/project/test_test_tiers.py'})
#: A command that runs the suite: :mod:`unittest`, directly or under coverage, or the base's.
SUITE = re.compile(r'-m\s+unittest\b|\butil/coverage_report\.py\b[^\n]*--base\b')
#: Each Unit Tests job running the suite off ``latest``, with what its tests step sets the variable to.
OFF_LATEST = {
    ('unit-tests.yml', 'test'): "${{ matrix.python-version != needs.python-versions.outputs.latest && 'ALL' || '' }}",
    ('unit-tests.yml', 'test-ktlo'): 'ALL',
}
#: A setup-python on a matrix leg's version, and one on ``latest``.
MATRIX = '${{ matrix.python-version }}'
LATEST = re.compile(r'^\$\{\{ (?:needs|steps)\.python-versions\.outputs\.latest \}\}$')
#: The Makefile's list of what vermin checks under tests/.
VERMIN_TESTS = 'VERMIN_TESTS = $(or $(shell python3 tests/_tiers.py),$(error tests/_tiers.py listed no file))'
#: A scratch test module: it writes its name to ``$LOREM_181_RECORD`` when imported, and has one test.
MODULE = '''import os
import unittest

{marker}
with open(os.environ['LOREM_181_RECORD'], 'a') as record:
    record.write(__name__ + '\\n')


class Test(unittest.TestCase):

    def test_it(self):
        {body}
'''
#: A line no Python parses.
BROKEN = 'def broken(:\n'

needs_makefile = unittest.skipUnless(os.path.isfile(MAKEFILE), 'the sdist ships no Makefile')
#: :func:`os.path.relpath` and :func:`os.path.commonpath` themselves, before a test patches them.
RELPATH, COMMONPATH = os.path.relpath, os.path.commonpath


def under_root(path):
    """Whether ``path`` is :data:`ROOT` or inside it, by its text: :func:`os.path.commonpath` raises on two drives."""
    full, root = os.path.normcase(os.path.abspath(path)), os.path.normcase(ROOT)
    return full == root or full.startswith(root + os.sep)


def drive(path):
    """The drive ``path`` is on as a Windows runner has it: ``D:``, the checkout's, under :data:`ROOT`, and ``C:``,
    the temporary directory's, anywhere else."""
    return 'D:' if under_root(path) else 'C:'


def on_another_drive(path, start=os.curdir):
    """:func:`os.path.relpath` as a Windows runner has it, where ntpath raises for two drives."""
    drives = [drive(name) for name in (path, start)]
    if drives[0] != drives[1]:
        raise ValueError('path is on mount {!r}, start on mount {!r}'.format(*drives))
    return RELPATH(path, start)


def common_on_one_drive(paths):
    """:func:`os.path.commonpath` as a Windows runner has it, where ntpath raises for two drives."""
    if len({drive(path) for path in paths}) > 1:
        raise ValueError("Paths don't have the same drive")
    return COMMONPATH(paths)


class WindowsOs(object):
    """:mod:`os` as Windows has it, for the path functions of :mod:`tests._tiers`: :mod:`ntpath` and its
    separators, and :mod:`os` for the rest."""

    path = ntpath
    sep, altsep, pardir, curdir = ntpath.sep, ntpath.altsep, ntpath.pardir, ntpath.curdir

    def __getattr__(self, name):
        return getattr(os, name)


def write(root, name, text):
    """Write ``text`` to ``root``/``name``, making its directories, and return its path."""
    path = os.path.join(root, *name.split('/'))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as file:
        file.write(text)
    return path


def suite_modules():
    """Every test module of this tree, relative to :data:`ROOT`."""
    return [_tiers.relative(path) for path in _tiers.test_modules()]


def parses(path):
    """Whether this Python parses the module at ``path``."""
    try:
        ast.parse(_tiers._read(path), filename=path)
    except (SyntaxError, ValueError):
        return False
    return True


class TestTheMarker(unittest.TestCase):
    """One module-level ``__tier__``, read from the source; no marker is ``LATEST``."""

    def tier_of(self, source):
        with tempfile.TemporaryDirectory(prefix='lorem-181-') as tmp:
            return _tiers.module_tier(write(tmp, 'tests/test_probe.py', source))

    def test_all_is_opt_in(self):
        for label, source, tier in (
                ('no marker', 'import lorem\n', 'LATEST'),
                ('opted in', "import lorem\n__tier__ = 'ALL'\n", 'ALL'),
                ('marked latest', "__tier__ = 'LATEST'\n", 'LATEST'),
                ('double quotes and a comment', '__tier__ = "ALL"  # every leg\n', 'ALL'),
                ('annotated', "__tier__: str = 'ALL'\n", 'ALL'),
                ('in a string alone', '"""\n__tier__ = \'ALL\'\n"""\n', 'LATEST'),
                ('unparseable, opted in', "__tier__ = 'ALL'\n" + BROKEN, 'ALL'),
                ('unparseable, no marker', BROKEN, 'LATEST')):
            with self.subTest(case=label):
                self.assertEqual(self.tier_of(source), tier)

    def test_an_invalid_marker_fails(self):
        for label, source in (
                ('not a tier', "__tier__ = 'PERIODIC'\n"),
                ('lower case', "__tier__ = 'all'\n"),
                ('not a string', '__tier__ = 1\n'),
                ('not a literal', "TIER = 'ALL'\n__tier__ = TIER\n"),
                ('assigned twice', "__tier__ = 'ALL'\n__tier__ = 'LATEST'\n"),
                ('assigned conditionally', "import sys\nif sys.version_info < (3, 8):\n    __tier__ = 'ALL'\n"),
                ('assigned in a function', "def test():\n    __tier__ = 'ALL'\n"),
                ('unpacked', "__tier__, other = 'ALL', 1\n"),
                ('annotated without a value', '__tier__: str\n'),
                ('unparseable, not a tier', "__tier__ = 'all'\n" + BROKEN),
                ('unparseable, assigned twice', "__tier__ = 'ALL'\n__tier__ = 'ALL'\n" + BROKEN)):
            with self.subTest(case=label):
                with self.assertRaises(_tiers.InvalidTierError) as caught:
                    self.tier_of(source)
                self.assertIn('test_probe.py', str(caught.exception))
                self.assertIn(_tiers.MARKER, str(caught.exception))

    def test_the_text_reads_as_the_ast_does(self):
        """The fallback for a module this Python cannot parse gives each module's own tier."""
        for module in suite_modules():
            path = os.path.join(ROOT, module)
            if parses(path):
                with self.subTest(module=module):
                    self.assertEqual(_tiers._tier_by_text(module, _tiers._read(path)), _tiers.declared_tier(path))

    def test_a_reason_is_the_comment_directly_above_the_marker(self):
        for label, source, expected in (
                ('one line', "#: Test tier (#172): runs on every leg.\n__tier__ = 'ALL'\n", 'runs on every leg.'),
                ('two lines', "#: Test tier (#172): runs on\n#: every leg.\n__tier__ = 'ALL'\n", 'runs on every leg.'),
                ('unparseable', "#: Test tier (#172): a reason.\n__tier__ = 'ALL'\n" + BROKEN, 'a reason.'),
                ('none', "__tier__ = 'ALL'\n", None),
                ('a blank line between', "#: Test tier (#172): a reason.\n\n__tier__ = 'ALL'\n", None),
                ('a plain comment', "# Test tier (#172): a reason.\n__tier__ = 'ALL'\n", None),
                ('another issue', "#: Test tier (#1958): a reason.\n__tier__ = 'ALL'\n", None),
                ('the prefix alone', "#: Test tier (#172): \n__tier__ = 'ALL'\n", None),
                ('below the marker', "__tier__ = 'ALL'\n#: Test tier (#172): a reason.\n", None),
                ('no marker', '#: Test tier (#172): a reason.\n', None)):
            with self.subTest(case=label), tempfile.TemporaryDirectory(prefix='lorem-181-') as tmp:
                self.assertEqual(_tiers.reason(write(tmp, 'tests/test_probe.py', source)), expected)

    def test_every_marker_states_a_reason(self):
        for module in suite_modules():
            path = os.path.join(ROOT, module)
            if _tiers.declared_tier(path) is not None:
                with self.subTest(module=module):
                    self.assertIsNotNone(_tiers.reason(path), '{} states its tier without a "{}<reason>" comment '
                                                              'directly above it'.format(module, _tiers.REASON))

    def test_a_module_that_branches_on_the_interpreter_states_its_tier(self):
        """Syntactic and best-effort: :mod:`sys` under an alias, or a gate in a helper, is not seen."""
        for label, source, expected in (
                ('a version gate', 'import sys\nNEW = sys.version_info >= (3, 8)\n', True),
                ('an implementation gate', 'import sys\nPYPY = sys.implementation.name == "pypy"\n', True),
                ('a bare import', 'from sys import version_info\nOLD = version_info < (3, 6)\n', True),
                ('a platform gate', 'import platform\nCP = platform.python_implementation() == "CPython"\n', True),
                ('a build flag', 'import sys\nOPT = sys.flags.optimize\n', True),
                ('a config var', 'import sysconfig\nFT = sysconfig.get_config_var("Py_GIL_DISABLED")\n', True),
                ('hasattr on sys', 'import sys\nSET = hasattr(sys, "pypy_version_info")\n', True),
                ('a size limit', 'import sys\nBIG = 1 << 40 > sys.maxsize\n', True),
                ('lorem alone', 'import lorem\n', False),
                ('a version only read', 'import sys\nprint(sys.version_info)\n', False),
                ('getattr on another object', 'import os\nSEP = getattr(os, "sep")\n', False),
                ('an alias', 'import sys as s\nNEW = s.version_info >= (3, 8)\n', False)):
            with self.subTest(case=label), tempfile.TemporaryDirectory(prefix='lorem-181-') as tmp:
                self.assertIs(_tiers.branches_on_interpreter(write(tmp, 'tests/test_probe.py', source)), expected)
        for module in suite_modules():
            path = os.path.join(ROOT, module)
            if _tiers.branches_on_interpreter(path):
                with self.subTest(module=module):
                    self.assertIsNotNone(_tiers.declared_tier(path), '{} compares the interpreter; state its tier '
                                                                     'with __tier__'.format(module))


class TestAPathOffTheRoot(unittest.TestCase):
    """A module outside :data:`ROOT`, checked as this file system has it and as on another drive (#181)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='lorem-181-')
        self.addCleanup(tmp.cleanup)
        self.tmp = os.path.realpath(tmp.name)
        if under_root(self.tmp):
            self.skipTest('the temporary directory is under the checkout')

    def each_drive(self, check):
        for label, relpath, commonpath in (('outside the root', RELPATH, COMMONPATH),
                                           ('on another drive', on_another_drive, common_on_one_drive)):
            with self.subTest(drive=label), mock.patch.multiple('os.path', relpath=relpath, commonpath=commonpath):
                check()

    def test_it_has_no_relative_path_and_shows_whole(self):
        probe = write(self.tmp, 'tests/test_probe.py', '')
        inside = os.path.join(ROOT, 'tests', '_tiers.py')

        def check():
            self.assertIsNone(_tiers.relative(probe))
            self.assertIsNone(_tiers.relative(ROOT + '-other' + os.sep + 'test_probe.py'))
            self.assertEqual(_tiers.shown(probe), os.path.abspath(probe).replace(os.sep, '/'))
            self.assertEqual((_tiers.relative(inside), _tiers.shown(inside)), ('tests/_tiers.py', 'tests/_tiers.py'))
        self.each_drive(check)

    def test_its_marker_reads_and_a_bad_one_names_it(self):
        good = write(self.tmp, 'tests/test_good.py', "#: Test tier (#172): a probe.\n__tier__ = 'ALL'\n")
        bad = write(self.tmp, 'tests/test_bad.py', "__tier__ = 'PERIODIC'\n")
        unparsed = write(self.tmp, 'tests/test_unparsed.py', "__tier__ = 'all'\n" + BROKEN)

        def check():
            self.assertEqual((_tiers.module_tier(good), _tiers.reason(good)), ('ALL', 'a probe.'))
            for path in (bad, unparsed):
                with self.assertRaises(_tiers.InvalidTierError) as caught:
                    _tiers.declared_tier(path)
                self.assertIn(os.path.abspath(path).replace(os.sep, '/') + ':1: ', str(caught.exception))
        self.each_drive(check)

    def test_its_module_name_is_its_own(self):
        init = write(self.tmp, 'tests/__init__.py', '')
        probe = write(self.tmp, 'tests/test_probe.py', '')
        alone = write(self.tmp, 'test_alone.py', '')

        def check():
            self.assertEqual([_tiers._module_name(path) for path in (probe, init, alone)],
                             ['tests.test_probe', 'tests', 'test_alone'])
            self.assertEqual(_tiers._module_name(os.path.join(ROOT, 'tests', 'project', 'test_test_tiers.py')),
                             'tests.project.test_test_tiers')
        self.each_drive(check)

    def test_its_relative_import_is_its_own_package(self):
        """``from . import _tiers`` there is its own ``tests/_tiers.py``, outside :data:`~tests._tiers.TESTS`, not
        this tree's."""
        write(self.tmp, 'tests/__init__.py', '')
        write(self.tmp, 'tests/_tiers.py', '')
        probe = write(self.tmp, 'tests/test_probe.py', 'from . import _tiers\nimport tests.project\n')

        def check():
            self.assertEqual(_tiers.imported(probe), {os.path.join(_tiers.TESTS, '__init__.py'),
                                                      os.path.join(_tiers.TESTS, 'project', '__init__.py')})
        self.each_drive(check)


class TestWindowsPaths(unittest.TestCase):
    """The path functions of :mod:`tests._tiers` with :mod:`os.path` swapped for :mod:`ntpath`, on a virtual ``C:``
    and ``D:``: no stand-in for one call, so a call that raises on two drives cannot hide behind it (#181)."""

    ROOT = 'D:\\lorem-181-virtual\\lorem'

    def setUp(self):
        for name, value in (('os', WindowsOs()), ('ROOT', self.ROOT), ('TESTS', ntpath.join(self.ROOT, 'tests'))):
            patcher = mock.patch.object(_tiers, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_a_path_under_the_root_is_relative_to_it(self):
        # Windows compares a path without case, and takes either separator.
        for path in (self.ROOT + '\\tests\\project\\test_probe.py',
                     'd:\\LOREM-181-virtual\\Lorem\\tests/project\\test_probe.py'):
            with self.subTest(path=path):
                self.assertEqual((_tiers.relative(path), _tiers.shown(path)), ('tests/project/test_probe.py',) * 2)
                self.assertEqual(_tiers._module_name(path), 'tests.project.test_probe')
        self.assertEqual(_tiers._inside(_tiers.TESTS, _tiers.TESTS), '.')

    def test_a_path_on_another_drive_or_beside_the_root_is_not(self):
        other = 'C:\\lorem-181-virtual\\Temp\\tests\\test_probe.py'
        with self.assertRaises(ValueError):  # what the runner hit
            ntpath.relpath(other, self.ROOT)
        for path in (other, self.ROOT + '-other\\tests\\test_probe.py'):
            with self.subTest(path=path):
                self.assertIsNone(_tiers.relative(path))
                self.assertIsNone(_tiers._inside(path, _tiers.TESTS))
                self.assertEqual(_tiers.shown(path), path.replace('\\', '/'))
                self.assertEqual(_tiers._module_name(path), 'test_probe')

    def test_the_drive_model_reads_a_drive_by_text(self):
        """:class:`TestAPathOffTheRoot`'s stand-ins tell the drives apart without a call that raises on two."""
        with mock.patch.multiple(sys.modules[__name__], os=WindowsOs(), ROOT=self.ROOT):
            self.assertEqual([drive(path) for path in (self.ROOT, self.ROOT + '\\tests\\test_probe.py',
                                                       'C:\\lorem-181-virtual\\Temp', self.ROOT + '-other')],
                             ['D:', 'D:', 'C:', 'C:'])


class TestTheSuite(unittest.TestCase):
    """Each module of this tree has one tier, and what every leg imports is ``ALL``."""

    def test_the_tiers_partition_the_suite(self):
        modules = _tiers.test_modules()
        self.assertTrue(modules)
        tiers = {}
        for path in modules:
            tiers.setdefault(_tiers.module_tier(path), []).append(path)
        self.assertEqual(sorted(tiers), sorted(_tiers.TIERS))
        for tier in _tiers.TIERS:
            self.assertEqual(_tiers.tier_modules(tier), tiers[tier])

    def test_the_modules_are_the_test_files_of_each_package(self):
        found = []
        for directory, folders, files in os.walk(_tiers.TESTS):
            folders[:] = [name for name in folders if os.path.isfile(os.path.join(directory, name, '__init__.py'))]
            found.extend(os.path.join(directory, name) for name in files
                         if name.startswith('test') and name.endswith('.py'))
        self.assertEqual(sorted(_tiers.test_modules()), sorted(found))

    def test_the_package_tests_run_on_every_leg(self):
        for module in suite_modules():
            if not module.startswith('tests/project/'):
                with self.subTest(module=module):
                    self.assertEqual(_tiers.module_tier(os.path.join(ROOT, module)), _tiers.TIER_ALL)

    def test_the_project_modules_are_latest_but_their_exceptions(self):
        """Their answer is the same on every interpreter, but for those testing what runs on the old Pythons."""
        found = {_tiers.relative(path) for path in _tiers.tier_modules(_tiers.TIER_ALL)
                 if _tiers.relative(path).startswith('tests/project/')}
        self.assertEqual(found, PROJECT_ALL)

    def test_an_all_module_imports_no_latest_one(self):
        """Directly or through a helper, read by AST: an ``ALL`` leg would import it."""
        latest = {_tiers.relative(path) for path in _tiers.tier_modules(_tiers.TIER_LATEST)}
        self.assertEqual(sorted(set(_tiers.every_leg()) & latest), [])

    def test_every_leg_follows_each_import_form(self):
        """What scratch ``ALL`` modules import, by each form and through a helper, ``LATEST`` modules among it,
        with their packages."""
        with tempfile.TemporaryDirectory(prefix='lorem-181-') as tmp:
            root = os.path.realpath(tmp)
            for name in ('tests/__init__.py', 'tests/_tiers.py', 'tests/_other.py', 'tests/sub/__init__.py',
                         'tests/sub/test_shared.py', 'tests/sub/_near.py', 'tests/test_latest.py',
                         'tests/test_via_helper.py', 'tests/test_unused.py'):
                write(root, name, '')
            write(root, 'tests/_helper.py', 'from tests import test_via_helper\n')
            write(root, 'tests/deep/__init__.py', '')
            write(root, 'tests/deep/test_alone.py', "__tier__ = 'ALL'\n")
            write(root, 'tests/sub/test_all.py', '\n'.join([
                "__tier__ = 'ALL'", 'import os', 'import tests._helper', 'from tests.sub import test_shared as shared',
                'from . import _near', 'from .. import test_latest', 'def later():', '    from tests import _other',
                '']))
            with mock.patch.object(_tiers, 'ROOT', root), \
                    mock.patch.object(_tiers, 'TESTS', os.path.join(root, 'tests')):
                found = _tiers.every_leg()
        self.assertEqual(found, ['tests/__init__.py', 'tests/_helper.py', 'tests/_other.py', 'tests/_tiers.py',
                                 'tests/deep/__init__.py', 'tests/deep/test_alone.py', 'tests/sub/__init__.py',
                                 'tests/sub/_near.py', 'tests/sub/test_all.py', 'tests/sub/test_shared.py',
                                 'tests/test_latest.py', 'tests/test_via_helper.py'])

    def test_the_variable_selects_all_or_nothing(self):
        self.assertIsNone(_tiers.selected({}))
        self.assertIsNone(_tiers.selected({_tiers.VARIABLE: ''}))
        self.assertEqual(_tiers.selected({_tiers.VARIABLE: 'ALL'}), _tiers.TIER_ALL)
        for value in ('all', 'LATEST', ' ALL', '1'):
            with self.subTest(value=value), self.assertRaises(ValueError) as caught:
                _tiers.selected({_tiers.VARIABLE: value})
            self.assertIn(_tiers.VARIABLE, str(caught.exception))


class TestTheHook(unittest.TestCase):
    """Discovery over a scratch tree holding a copy of this tree's hook and tier reader."""

    MODULES = (
        ('tests/test_a_unit.py', "__tier__ = 'ALL'"),
        ('tests/test_b_unit.py', ''),
        ('tests/project/test_c.py', "__tier__ = 'ALL'"),
        ('tests/project/test_d.py', "__tier__ = 'LATEST'"),
        ('tests/fixtures/test_e.py', "__tier__ = 'ALL'"),
    )

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='lorem-181-')
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        for name in ('tests/__init__.py', 'tests/_tiers.py', 'tests/project/__init__.py'):
            write(self.root, name, _tiers._read(os.path.join(ROOT, *name.split('/'))))
        for name, marker in self.MODULES:
            self.module(name, marker)
        self.record = os.path.join(self.root, 'record')

    def module(self, name, marker, body='pass'):
        write(self.root, name, MODULE.format(marker=marker, body=body))

    def discover(self, start='tests', tier=None):
        """Discovery's exit status, output, ``Ran`` count and the modules it imported, in order."""
        with open(self.record, 'w', encoding='utf-8'):
            pass
        env = {key: value for key, value in os.environ.items() if key not in (_tiers.VARIABLE, 'PYTHONPATH')}
        env['LOREM_181_RECORD'] = self.record
        if tier is not None:
            env[_tiers.VARIABLE] = tier
        result = subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', start, '-t', '.', '-v'],
                                cwd=self.root, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                universal_newlines=True, timeout=120, check=False)  # nosec B603
        ran = re.search(r'(?m)^Ran (\d+) tests? in ', result.stdout)
        self.assertIsNotNone(ran, result.stdout)
        with open(self.record, encoding='utf-8') as file:
            imported = file.read().split()
        return result.returncode, result.stdout, int(ran.group(1)), imported

    def test_unset_it_runs_every_module_in_discoverys_order(self):
        status, output, ran, imported = self.discover()
        self.assertEqual((status, ran), (0, 4), output)
        self.assertEqual(imported, ['tests.project.test_c', 'tests.project.test_d', 'tests.test_a_unit',
                                    'tests.test_b_unit'])
        status, output, ran, imported = self.discover(tier='')
        self.assertEqual((status, ran, len(imported)), (0, 4, 4), output)

    def test_all_runs_the_all_modules_alone_and_imports_no_other(self):
        """A ``LATEST`` module that no Python parses does not stop the run, as nothing imports it."""
        self.module('tests/test_f_unit.py', "__tier__ = 'LATEST'\n" + BROKEN)
        self.module('tests/project/test_g.py', BROKEN)
        status, output, ran, imported = self.discover(tier='ALL')
        self.assertEqual((status, ran), (0, 2), output)
        self.assertEqual(imported, ['tests.project.test_c', 'tests.test_a_unit'])

    def test_each_package_selects_where_discovery_starts_there(self):
        for tier, count, imported in ((None, 2, ['tests.project.test_c', 'tests.project.test_d']),
                                      ('ALL', 1, ['tests.project.test_c'])):
            with self.subTest(tier=tier):
                status, output, ran, found = self.discover('tests/project', tier)
                self.assertEqual((status, ran, found), (0, count, imported), output)

    def test_a_module_that_fails_fails_alone(self):
        """As discovery reports a module it cannot import or load, the other modules still running."""
        self.module('tests/test_h_unit.py', "__tier__ = 'ALL'\nraise RuntimeError('cannot import h')")
        self.module('tests/test_i_unit.py', "__tier__ = 'PERIODIC'")
        self.module('tests/test_j_unit.py', "__tier__ = 'ALL'\nraise unittest.SkipTest('j skips')")
        self.module('tests/test_k_unit.py', "__tier__ = 'ALL'", body="self.fail('k fails')")
        status, output, ran, imported = self.discover(tier='ALL')
        self.assertNotEqual(status, 0, output)
        self.assertEqual(ran, 6, output)
        self.assertEqual(imported, ['tests.project.test_c', 'tests.test_a_unit', 'tests.test_k_unit'])
        for text in ('cannot import h', 'tests.test_h_unit', 'test_i_unit.py', 'PERIODIC', 'j skips', 'k fails'):
            self.assertIn(text, output)
        self.assertRegex(output, r'(?m)^FAILED \((?:failures|errors)=')

    def test_any_other_value_fails_the_run(self):
        status, output, ran, imported = self.discover(tier='all')
        self.assertNotEqual(status, 0, output)
        self.assertIn("{}='all'".format(_tiers.VARIABLE), output)
        self.assertEqual(imported, [])

    def test_this_tree_loads_the_all_modules_alone(self):
        """In-process, over this tree's own packages: discovery under ``ALL`` loads the ``ALL`` tier's tests."""
        loader = unittest.TestLoader()
        with mock.patch.dict(os.environ, {_tiers.VARIABLE: 'ALL'}):
            suite = loader.discover(_tiers.TESTS, top_level_dir=ROOT)
        found = set()
        todo = [suite]
        while todo:
            test = todo.pop()
            if isinstance(test, unittest.TestSuite):
                todo.extend(test)
            else:
                found.add(type(test).__module__)
        self.assertEqual(loader.errors, [])
        self.assertEqual(found, {_tiers._module_name(path) for path in _tiers.tier_modules(_tiers.TIER_ALL)})


@needs_tree
@needs_yaml
class TestTheLegs(unittest.TestCase):
    """The workflows set the variable on each leg off ``latest`` alone."""

    def suite_steps(self):
        """Each step running the suite, as ``(workflow, job id, job, step)``."""
        for name in names():
            for job_id, job in (workflow(name).get('jobs') or {}).items():
                for step in steps(job):
                    if SUITE.search(str(step.get('run', ''))):
                        yield name, job_id, job, step

    def test_each_leg_off_latest_runs_the_all_tier(self):
        found = {}
        for name, job_id, _, step in self.suite_steps():
            if (name, job_id) in OFF_LATEST:
                found.setdefault((name, job_id), set()).add((step.get('env') or {}).get(_tiers.VARIABLE))
        self.assertEqual(found, {key: {value} for key, value in OFF_LATEST.items()})

    def test_no_other_step_running_the_suite_sets_it(self):
        for name, job_id, job, step in self.suite_steps():
            if (name, job_id) not in OFF_LATEST:
                with self.subTest(workflow=name, job=job_id, step=step.get('name')):
                    for env in (workflow(name).get('env'), job.get('env'), step.get('env')):
                        self.assertNotIn(_tiers.VARIABLE, env or {})

    def test_the_jobs_off_latest_are_those_on_a_matrix_version(self):
        for name, job_id, job, _ in self.suite_steps():
            versions = [str(step['with'].get('python-version')) for step in steps(job)
                        if str(step.get('uses', '')).startswith('actions/setup-python@')]
            with self.subTest(workflow=name, job=job_id):
                self.assertEqual(len(set(versions)), 1, versions)
                if (name, job_id) in OFF_LATEST:
                    self.assertEqual(versions[0], MATRIX)
                else:
                    self.assertRegex(versions[0], LATEST)

    @unittest.skipIf(sys.version_info < (3, 11), 'util/python_versions.py needs tomllib (3.11)')
    def test_no_ktlo_leg_is_latest_and_a_test_leg_is(self):
        spec = importlib.util.spec_from_file_location('python_versions', os.path.join(ROOT, 'util',
                                                                                      'python_versions.py'))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        data = module.load()
        self.assertNotIn(data['latest'], module.ktlo_matrix(data)['python-version'])
        self.assertIn(data['latest'], module.test_matrix(data)['python-version'])


@needs_makefile
class TestVermin(unittest.TestCase):
    """Lint's vermin step checks :mod:`lorem` and what every test leg imports, and no ``LATEST`` module."""

    def recipe(self, target):
        lines = _tiers._read(MAKEFILE).splitlines()
        start = lines.index('{}:'.format(target)) + 1
        found = []
        for line in lines[start:]:
            if not line.startswith('\t'):
                break
            found.append(line[1:])
        return found

    def test_the_targets_check_lorem_and_the_list(self):
        self.assertIn(VERMIN_TESTS, _tiers._read(MAKEFILE).splitlines())
        self.assertEqual(self.recipe('vermin-ci'), ['$(RUN) vermin $(VERMIN_FLAGS) lorem $(VERMIN_TESTS)'])
        self.assertIn('$(RUN) vermin $(VERMIN_FLAGS) lorem $(VERMIN_TESTS) > temp/vermin.txt', self.recipe('vermin'))

    @unittest.skipIf(os.name == 'nt' or shutil.which('make') is None or shutil.which('python3') is None,
                     'the targets run under make, and list with python3')
    def test_make_expands_it_to_every_leg(self):
        env = {key: value for key, value in os.environ.items() if key not in ('MAKEFLAGS', 'MAKELEVEL', 'MFLAGS')}
        result = subprocess.run(['make', '-n', 'RUN=', 'vermin-ci'], cwd=ROOT, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, universal_newlines=True, timeout=120,
                                check=False)  # nosec B603 B607
        self.assertEqual(result.returncode, 0, result.stdout)
        lines = [line for line in result.stdout.splitlines() if line.startswith('vermin ')]
        self.assertEqual(lines, ['vermin --eval-annotations -vv lorem ' + ' '.join(_tiers.every_leg())])

    def test_the_script_prints_every_leg(self):
        result = subprocess.run([sys.executable, os.path.join('tests', '_tiers.py')], cwd=ROOT,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
                                timeout=120, check=False)  # nosec B603
        self.assertEqual((result.returncode, result.stderr), (0, ''))
        self.assertEqual(result.stdout.splitlines(), _tiers.every_leg())

    def test_the_list_is_the_hook_and_the_all_tier(self):
        found = _tiers.every_leg()
        for path in ['tests/__init__.py', 'tests/_tiers.py', 'tests/project/__init__.py'] + [
                _tiers.relative(path) for path in _tiers.tier_modules(_tiers.TIER_ALL)]:
            self.assertIn(path, found)
        for path in found:
            self.assertTrue(os.path.isfile(os.path.join(ROOT, path)), path)


if __name__ == '__main__':
    unittest.main()
