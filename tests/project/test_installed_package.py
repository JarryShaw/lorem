# -*- coding: utf-8 -*-
"""#166: Unit Tests imports the installed wheel and sdist from outside the tree.

Ported from DictDumper#395.

* :class:`TestTheScript`: :file:`util/installed_package.py`, run from beside a source
  tree, passes a venv holding a copy of it, and fails, naming what is missing, one
  without ``py.typed``, without a module the package's ``__init__`` imports, without
  one no ``__init__`` imports, or without a subpackage's ``__init__.py``, and one
  whose module imports from a file outside it. It fails a venv holding no package,
  which a probe reading the working directory or the tree would pass, and an install
  of the source tree itself, as an editable one is, and passes a good install with
  ``PYTHONPATH`` naming the tree, which ``-I`` keeps out. Given several interpreters,
  it fails when any one does, whichever comes first.
* :class:`TestTheProbe`: :func:`probe` refuses a stand-in interpreter that outlives
  its timeout, ends on a line that is not JSON, prints JSON that is not an object, or
  exits non-zero after a report, and :func:`problems` reports a package that imported
  as a namespace package as one that did not import.
* :class:`TestTheJob`: ``installed-package`` runs once, on ``latest``, on every path
  but ``gate-only``, builds as Create Release's ``pypi`` job builds, installs the
  sdist and the wheel into a venv each, runs the script on both, and
  ``required-checks`` needs it.

The job runs the script on ``latest``, and it needs Python 3.9, so the first two
skip on an older one. The source distribution does not ship :file:`.github/`, so
:class:`TestTheJob` skips there, as it does without PyYAML.

"""

#: Test tier (#172): drives util/installed_package.py, which runs on one interpreter.
__tier__ = 'LATEST'

import importlib.util
import os
import pathlib
import shlex
import shutil
import subprocess  # nosec B404
import sys
import tempfile
import unittest

from tests.project.test_ci_workflows import ROOT, needs_tree, needs_yaml, steps, workflow

SCRIPT = os.path.join(ROOT, 'util', 'installed_package.py')
WORKFLOW = 'unit-tests.yml'
JOB = 'installed-package'
#: The steps after setup-python, in order.
STEPS = ('Build the sdist and the wheel', 'Install each into a venv of its own',
         'Import each install from outside the checkout')
#: The source tree each test copies into a venv: the package's ``__init__`` imports
#: ``text`` and ``text.pool``, and no ``__init__`` imports ``orphan``.
TREE = {
    '__init__.py': 'from lorem.text import WORDS\n',
    'py.typed': '',
    'text/__init__.py': 'from lorem.text.pool import WORDS\n',
    'text/pool.py': 'WORDS = ()\n',
    'orphan.py': '',
}
#: What the script prints for a complete install of :data:`TREE`, after the interpreter and the package's path.
COMPLETE = '{}: lorem from {}, its 4 modules and py.typed\n'
#: The same for a tree of one module, as lorem's is.
SINGLE = '{}: lorem from {}, its 1 module and py.typed\n'

needs_script = unittest.skipIf(sys.version_info < (3, 9), 'util/installed_package.py needs Python 3.9')


def load_script():
    """:file:`util/installed_package.py`, which is a script and not a package."""
    spec = importlib.util.spec_from_file_location('installed_package', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_launcher(directory, name, source):
    """``directory/name``, a command running ``source`` on this interpreter."""
    script = directory / (name + '.py')
    script.write_text(source, encoding='utf-8')
    launcher = directory / name
    launcher.write_text('#!/bin/sh\nexec {} {} "$@"\n'.format(shlex.quote(sys.executable), shlex.quote(str(script))),
                        encoding='utf-8')
    launcher.chmod(0o755)


@needs_script
class TestTheScript(unittest.TestCase):
    """The script, run from beside the source tree, on venvs holding copies of it."""

    def setUp(self):
        self.installed_package = load_script()
        tmp = tempfile.TemporaryDirectory(prefix='lorem-166-')
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name).resolve()
        self.source = self.root / 'src' / 'lorem'
        for name, text in TREE.items():
            (self.source / name).parent.mkdir(parents=True, exist_ok=True)
            (self.source / name).write_text(text, encoding='utf-8')

    def venv(self, name, install=True):
        """A venv's interpreter, and its copy of the source tree, there only where ``install``."""
        home = self.root / name
        subprocess.run([sys.executable, '-m', 'venv', '--without-pip', str(home)],  # nosec B603
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=120)
        python = str(home / 'Scripts' / 'python.exe' if os.name == 'nt' else home / 'bin' / 'python')
        site = subprocess.run([python, '-I', '-c', 'import sysconfig; print(sysconfig.get_path("purelib"))'],  # nosec
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, check=True,
                              timeout=60).stdout.strip()
        package = pathlib.Path(site).resolve() / 'lorem'
        if install:
            shutil.copytree(str(self.source), str(package))
        return python, package

    def run_script(self, *pythons, source=None, **env):
        """The script's exit status and output, run from the source tree's parent with ``env`` added."""
        command = [sys.executable, '-B', SCRIPT, '--source', str(source or self.source)] + list(pythons)
        done = subprocess.run(command, cwd=str(self.source.parent), env=dict(os.environ, **env),  # nosec B603
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, timeout=300)
        return done.returncode, done.stdout

    def assertFails(self, python, title, message):
        status, output = self.run_script(python)
        self.assertEqual(status, 1, output)
        self.assertIn('::error title={}::{}: {}'.format(title, python, message), output)

    def test_the_modules_are_every_python_file_of_the_tree(self):
        self.assertEqual(self.installed_package.modules(self.source), {
            'lorem': pathlib.Path('__init__.py'),
            'lorem.orphan': pathlib.Path('orphan.py'),
            'lorem.text': pathlib.Path('text', '__init__.py'),
            'lorem.text.pool': pathlib.Path('text', 'pool.py'),
        })

    def test_the_default_source_is_this_repositorys_package(self):
        self.assertEqual(self.installed_package.SOURCE, pathlib.Path(ROOT).resolve() / 'lorem')

    def test_a_complete_install_passes(self):
        python, package = self.venv('complete')
        status, output = self.run_script(python)
        self.assertEqual(status, 0, output)
        self.assertEqual(output, COMPLETE.format(python, package))

    def test_a_complete_install_of_one_module_says_module(self):
        for name in ('orphan.py', 'text/pool.py', 'text/__init__.py'):
            (self.source / name).unlink()
        (self.source / 'text').rmdir()
        (self.source / '__init__.py').write_text('', encoding='utf-8')
        python, package = self.venv('single')
        status, output = self.run_script(python)
        self.assertEqual(status, 0, output)
        self.assertEqual(output, SINGLE.format(python, package))

    def test_an_install_without_py_typed_fails(self):
        python, package = self.venv('untyped')
        (package / 'py.typed').unlink()
        self.assertFails(python, 'The installed package has no py.typed',
                         "importlib.resources.files('lorem') finds no py.typed in {}".format(package))

    def test_an_install_without_a_module_the_package_imports_fails(self):
        python, package = self.venv('no-pool')
        (package / 'text' / 'pool.py').unlink()
        self.assertFails(python, 'lorem did not import', "ModuleNotFoundError: No module named 'lorem.text.pool'")

    def test_an_install_without_a_module_no_init_imports_fails(self):
        python, package = self.venv('no-orphan')
        (package / 'orphan.py').unlink()
        self.assertFails(python, 'An installed module did not import',
                         "lorem.orphan: ModuleNotFoundError: No module named 'lorem.orphan'")

    def test_an_install_without_a_subpackages_init_fails(self):
        """With the package importing nothing, ``text/`` imports as a namespace package, which has no file."""
        python, package = self.venv('namespace')
        (package / '__init__.py').write_text('', encoding='utf-8')
        (package / 'text' / '__init__.py').unlink()
        self.assertFails(python, 'An installed module imported from elsewhere',
                         'lorem.text imported from None, not {}'.format(package / 'text' / '__init__.py'))

    def test_an_install_whose_module_imports_from_elsewhere_fails(self):
        """The package's ``__path__`` reaches past its directory, to an ``orphan`` it does not hold."""
        python, package = self.venv('elsewhere')
        other = self.root / 'other'
        other.mkdir()
        (package / 'orphan.py').rename(other / 'orphan.py')
        (package / '__init__.py').write_text('__path__.append({!r})\n'.format(str(other)) + TREE['__init__.py'],
                                             encoding='utf-8')
        self.assertFails(python, 'An installed module imported from elsewhere',
                         'lorem.orphan imported from {}, not {}'.format(other / 'orphan.py', package / 'orphan.py'))

    def test_pythonpath_naming_the_tree_is_ignored(self):
        """``-I`` keeps ``PYTHONPATH`` out of the probe, which would otherwise import the tree."""
        python, package = self.venv('complete')
        status, output = self.run_script(python, PYTHONPATH=str(self.source.parent))
        self.assertEqual(status, 0, output)
        self.assertEqual(output, COMPLETE.format(python, package))

    def test_a_venv_without_the_package_fails_beside_the_tree(self):
        python, _ = self.venv('empty', install=False)
        self.assertFails(python, 'lorem did not import', "ModuleNotFoundError: No module named 'lorem'")

    def test_an_install_of_the_source_tree_fails(self):
        python, package = self.venv('editable', install=False)
        (package.parent / 'tree.pth').write_text('{}\n'.format(self.source.parent), encoding='utf-8')
        self.assertFails(python, 'lorem imported from the source tree',
                         '{} is the source tree, not an install'.format(self.source))

    def test_each_interpreter_is_reported(self):
        good, package = self.venv('good')
        bad, _ = self.venv('bad', install=False)
        status, output = self.run_script(good, bad)
        self.assertEqual(status, 1, output)
        self.assertIn(COMPLETE.format(good, package), output)
        self.assertIn('::error title=lorem did not import::{}: '.format(bad), output)

    def test_a_failure_before_a_pass_still_fails(self):
        """The last interpreter does not decide: the job's order, wheel then sdist, would pass a broken wheel."""
        bad, _ = self.venv('bad', install=False)
        good, package = self.venv('good')
        status, output = self.run_script(bad, good)
        self.assertEqual(status, 1, output)
        self.assertIn('::error title=lorem did not import::{}: '.format(bad), output)
        self.assertIn(COMPLETE.format(good, package), output)

    def test_an_interpreter_that_does_not_run_fails(self):
        missing = str(self.root / 'missing' / 'python')
        status, output = self.run_script(missing)
        self.assertEqual(status, 1, output)
        self.assertIn('::error title=The probe did not run::{0}: the probe did not run: '.format(missing), output)

    def test_a_source_without_the_package_fails(self):
        python, _ = self.venv('complete')
        status, output = self.run_script(python, source=self.root)
        self.assertEqual(status, 1, output)
        self.assertIn('::error title=No lorem source tree::{} holds no __init__.py'.format(self.root), output)


@needs_script
@unittest.skipIf(os.name == 'nt', 'needs a POSIX shell')
class TestTheProbe(unittest.TestCase):
    """:func:`probe` on stand-in interpreters that run no probe, and :func:`problems` on a report no venv gives."""

    #: A report :func:`probe` would take, as the stand-ins print it.
    REPORT = "print('{\"modules\": {}, \"typed\": true}')\n"

    def setUp(self):
        self.installed_package = load_script()
        tmp = tempfile.TemporaryDirectory(prefix='lorem-166-')
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)

    def assertRefused(self, source, reason, **options):
        """:func:`probe` raises :exc:`ProbeError`, naming ``reason``, on an interpreter running ``source``."""
        write_launcher(self.root, 'python', source)
        with self.assertRaises(self.installed_package.ProbeError) as caught:
            self.installed_package.probe(str(self.root / 'python'), ['lorem'], **options)
        self.assertIn(reason, str(caught.exception))

    def test_an_interpreter_outliving_its_timeout_is_refused(self):
        self.assertRefused('import time\ntime.sleep(60)\n', 'timed out after 0.2 seconds', timeout=0.2)

    def test_a_last_line_that_is_not_json_is_refused(self):
        self.assertRefused(self.REPORT + "print('not JSON')\n", 'the probe exited 0 with no report: ')

    def test_json_that_is_not_an_object_is_refused(self):
        self.assertRefused("print('[]')\n", 'the probe exited 0 with no report: []')

    def test_an_interpreter_that_prints_nothing_is_refused(self):
        self.assertRefused('pass\n', 'the probe exited 0 with no report')

    def test_a_report_from_a_run_that_failed_is_refused(self):
        self.assertRefused(self.REPORT + 'raise SystemExit(1)\n', 'the probe exited 1 with no report: ')

    def test_a_module_the_report_leaves_out_did_not_import(self):
        source, installed = self.root / 'source', (self.root / 'site' / 'lorem').resolve()
        for tree in (source, installed):
            tree.mkdir(parents=True)
            (tree / '__init__.py').write_text('', encoding='utf-8')
        (source / 'extra.py').write_text('', encoding='utf-8')
        report = {'modules': {'lorem': {'file': str(installed / '__init__.py')}}, 'typed': True}
        self.assertEqual(self.installed_package.problems(source, report), (installed, [
            ('An installed module did not import', 'lorem.extra: the probe did not import it')]))

    def test_a_namespace_package_did_not_import(self):
        title, message = 'lorem did not import', 'it imported as a namespace package, with no __init__.py'
        self.assertEqual(self.installed_package.problems(self.root, {'modules': {'lorem': {'file': None}}}),
                         (None, [(title, message)]))


@needs_tree
@needs_yaml
class TestTheJob(unittest.TestCase):
    """Where ``installed-package`` runs, what it runs, and what it gates."""

    def setUp(self):
        self.jobs = workflow(WORKFLOW)['jobs']
        self.job = self.jobs[JOB]
        self.steps = {entry.get('name'): entry for entry in steps(self.job)}

    def test_it_runs_on_every_path_but_gate_only_and_gates(self):
        self.assertEqual(self.job['if'], '${{ inputs.gate-only != true }}')
        self.assertNotIn('needs', self.job)
        self.assertIn(JOB, self.jobs['required-checks']['needs'])

    def test_it_runs_once_on_latest(self):
        self.assertNotIn('strategy', self.job)
        entries = steps(self.job)
        [setup] = [entry for entry in entries if str(entry.get('uses', '')).startswith('actions/setup-python@')]
        self.assertEqual(setup['with'], {'python-version': '${{ steps.python-versions.outputs.latest }}'})
        self.assertEqual(self.steps['Read the Python versions']['run'],
                         'python3 util/python_versions.py --github-output')
        self.assertEqual(tuple(entry.get('name') for entry in entries[entries.index(setup) + 1:]), STEPS)

    def test_it_builds_as_create_release_does(self):
        """``python -m build`` with no ``--sdist`` or ``--wheel`` builds the wheel from the sdist."""
        release = workflow('create-release.yml')['jobs']['pypi']
        [build] = [entry['run'] for entry in steps(release) if entry.get('name') == 'Build Package']
        self.assertEqual(shlex.split(build.splitlines()[0]), ['python', '-m', 'build'])
        lines = self.steps[STEPS[0]]['run'].splitlines()
        self.assertEqual([shlex.split(line) for line in lines], [
            ['python', '-m', 'pip', 'install', 'build'],
            ['python', '-m', 'build', '--outdir', '$RUNNER_TEMP/dist'],
        ])

    def test_it_installs_each_into_its_own_venv_and_imports_both(self):
        lines = self.steps[STEPS[1]]['run'].splitlines()
        self.assertEqual([shlex.split(line) for line in lines], [
            ['python', '-m', 'venv', '$RUNNER_TEMP/wheel'],
            ['$RUNNER_TEMP/wheel/bin/python', '-m', 'pip', 'install', '$RUNNER_TEMP/dist/*.whl'],
            ['python', '-m', 'venv', '$RUNNER_TEMP/sdist'],
            ['$RUNNER_TEMP/sdist/bin/python', '-m', 'pip', 'install', '$RUNNER_TEMP/dist/*.tar.gz'],
        ])
        self.assertEqual(shlex.split(self.steps[STEPS[2]]['run']), [
            'python', 'util/installed_package.py', '$RUNNER_TEMP/wheel/bin/python', '$RUNNER_TEMP/sdist/bin/python'])


if __name__ == '__main__':
    unittest.main()
