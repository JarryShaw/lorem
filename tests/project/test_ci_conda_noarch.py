# -*- coding: utf-8 -*-
"""One ``noarch: python`` conda package (#132), installed on every platform before it is published (#138).

* :class:`TestTheNoarchRecipe`: :file:`conda/lorem/meta.yaml` builds ``noarch: python`` on the host Python
  ``LOREM_PYTHON_VERSION`` names, which ``conda-build`` sets to ``latest``, and runs on ``requires-python``'s floor.
* :class:`TestTheNoarchJobs`: in :file:`.github/workflows/create-release.yml`, ``conda-build`` runs once, on the
  runner :file:`util/release_conda.py`'s ``PLATFORMS`` maps to ``noarch``, and hands its package on as the artifact,
  named by attempt, that ``conda-test`` installs and ``conda`` publishes, each the latest attempt's; every install
  leg holds the upload back, installs conda-forge's Python, and on Intel macOS Miniforge.

The source distribution ships neither :file:`conda/` nor :file:`.github/`, so each skips there.

"""

import os
import re
import unittest

from tests.project import test_ci_release as workflows
from tests.project.test_ci_release_scripts import script

ROOT = workflows.ROOT
RECIPE = os.path.join(ROOT, 'conda', 'lorem', 'meta.yaml')
#: The artifact ``conda-build`` uploads, by attempt, and ``conda-test`` and ``conda`` download.
ARTIFACT = 'conda-package'
PICK = "Pick the latest attempt's package"


def recipe():
    if not os.path.isfile(RECIPE):
        raise unittest.SkipTest('conda/lorem/meta.yaml is not shipped in the source distribution')
    with open(RECIPE, encoding='utf-8') as file:
        return file.read()


def requirements(section):
    """The recipe's ``requirements: <section>:`` entries, its comments left out."""
    block = re.search(r'(?ms)^requirements:\n(.*?)^\S', recipe()).group(1)
    entries = re.search(r'(?m)^  {}:\n((?:    .*\n|  #.*\n)*)'.format(section), block).group(1)
    return [line.strip()[2:] for line in entries.splitlines() if line.strip().startswith('- ')]


def jobs():
    return workflows.load(workflows.NAME)['jobs']


def uses(job, action):
    return [entry for entry in job.get('steps', []) if str(entry.get('uses', '')).startswith(action + '@')]


class TestTheNoarchRecipe(unittest.TestCase):
    """:file:`conda/lorem/meta.yaml`."""

    def test_the_recipe_is_noarch_python(self):
        self.assertRegex(recipe(), r'(?m)^build:\n(?:  .*\n)*?  noarch: python$')

    def test_the_host_python_is_the_one_conda_build_names(self):
        """A noarch build otherwise resolves any Python, so its host is ``latest``."""
        self.assertIn("{% set python = environ['LOREM_PYTHON_VERSION'] %}\n", recipe())
        self.assertEqual([entry for entry in requirements('host') if entry.split()[0] == 'python'],
                         ['python {{ python }}.*'])
        env = workflows.step(jobs()['conda-build'], 'Build the conda package')['env']
        self.assertEqual(env['LOREM_PYTHON_VERSION'], '${{ needs.python-versions.outputs.latest }}')

    def test_the_package_runs_on_the_python_floor(self):
        """A noarch package keeps its ``run`` floor as written, so the one build installs on every Python from it."""
        with open(os.path.join(ROOT, 'pyproject.toml'), encoding='utf-8') as file:
            floor = re.search(r'(?m)^requires-python = "(>=[\d.]+)"$', file.read()).group(1)
        self.assertEqual([entry for entry in requirements('run') if entry.split()[0] == 'python'],
                         ['python ' + floor])


class TestTheNoarchJobs(unittest.TestCase):
    """``conda-build``, ``conda-test`` and ``conda`` in :file:`.github/workflows/create-release.yml`."""

    def test_one_job_builds_the_package_every_platform_installs(self):
        spec = jobs()
        self.assertNotIn('strategy', spec['conda-build'])
        self.assertEqual(script('release_conda').PLATFORMS, {spec['conda-build']['runs-on']: 'noarch'})
        found = set()
        for job_id in ('conda-build', 'conda'):
            for entry in spec[job_id]['steps']:
                command = re.match(r'python3? util/release_conda\.py (leg|build)$', str(entry.get('run', '')))
                if command:
                    found.add((job_id, command.group(1)))
                    with self.subTest(job=job_id, step=entry['name']):
                        self.assertEqual(entry['env']['LOREM_CONDA_OS'], spec[job_id]['runs-on'])
        self.assertEqual(found, {('conda-build', 'build'), ('conda', 'leg')})

    def test_the_package_is_handed_on_as_one_artifact(self):
        spec = jobs()
        (upload,) = uses(spec['conda-build'], 'actions/upload-artifact')
        self.assertEqual(upload['with'], {'name': ARTIFACT + '-${{ github.run_attempt }}',
                                          'path': '${{ steps.conda_build.outputs.packages }}',
                                          'if-no-files-found': 'error'})
        downloads = {job_id: [entry['with'] for entry in uses(job, 'actions/download-artifact')]
                     for job_id, job in spec.items() if uses(job, 'actions/download-artifact')}
        self.assertEqual(downloads, {
            'conda-test': [{'pattern': ARTIFACT + '-*', 'path': 'conda-download'}],
            'conda': [{'pattern': ARTIFACT + '-*', 'path': '${{ runner.temp }}/conda-package'}],
            'pypi-ktlo': [{'pattern': 'pypi-wheel-*', 'path': '${{ runner.temp }}/wheels'}],
        })
        # conda-test copies the latest attempt's package into a local channel, indexes it, and installs from it.
        test = spec['conda-test']
        names = [entry.get('name') for entry in test['steps']]
        self.assertEqual(names[names.index('Download the conda package') + 1], PICK)
        self.assertIn('cp "$dir"/* "$RUNNER_TEMP/conda-channel/noarch/"', workflows.step(test, PICK)['run'])
        for name in ('Index the local channel', 'Install the conda package'):
            with self.subTest(step=name):
                self.assertIn('"$RUNNER_TEMP/conda-channel"', workflows.step(test, name)['run'])
        conda = spec['conda']
        names = [entry.get('name') for entry in conda['steps']]
        self.assertEqual(names[names.index('Download the conda package') + 1:][:2], [PICK, 'Find the conda package'])
        self.assertEqual(workflows.step(conda, PICK)['id'], 'package_dir')
        found = workflows.step(conda, 'Find the conda package')
        self.assertEqual(found['env'], {'LOREM_PACKAGE_DIR': '${{ steps.package_dir.outputs.dir }}'})
        for name in ('Upload conda packages to Anaconda', 'Upload package to GitHub Release'):
            with self.subTest(step=name):
                self.assertIn('${{ steps.conda_package.outputs.packages }}', str(workflows.step(conda, name)))

    def test_every_install_leg_holds_the_upload_back(self):
        """``conda`` needs ``conda-test``, whose legs all run, and none of which may fail and pass: only the first
        checkout attempt continues on error, which its retry backs."""
        spec = jobs()
        test = spec['conda-test']
        self.assertIn('conda-test', spec['conda']['needs'])
        self.assertIs(test['strategy']['fail-fast'], False)
        self.assertNotIn('continue-on-error', test)
        self.assertEqual([entry.get('name') or entry.get('id') for entry in test['steps']
                          if 'continue-on-error' in entry], ['checkout'])

    def test_each_leg_tests_conda_forges_python_and_the_installed_package(self):
        """No setup-python, so util/update_python_versions.py waits on no build of one for these runners, and no
        lorem/ checked out, whose tree would shadow the installed package in ``Test the conda package``: the
        checkout is the floor check's files alone (#225)."""
        test = jobs()['conda-test']
        self.assertEqual(uses(test, 'actions/setup-python'), [])
        checkouts = uses(test, 'actions/checkout')
        self.assertTrue(checkouts)
        for entry in checkouts:
            with self.subTest(step=entry.get('name') or entry.get('id')):
                self.assertIs(entry['with']['sparse-checkout-cone-mode'], False)
                self.assertEqual(entry['with']['sparse-checkout'].split(),
                                 ['pyproject.toml', 'util/_actions.py', 'util/python_floor.py'])
        install = workflows.step(test, 'Install the conda package')
        self.assertEqual(install['env'], {'LOREM_PYTHON_VERSION': '${{ matrix.python-version }}'})
        self.assertIn('"python=$LOREM_PYTHON_VERSION" lorem\n', install['run'])

    def test_the_intel_macos_leg_installs_miniforge(self):
        """The Intel runner's Miniconda is too old for conda-forge's conda-content-trust."""
        test = jobs()['conda-test']
        self.assertIn('macos-26-intel', test['strategy']['matrix']['os'])
        (setup,) = uses(test, 'conda-incubator/setup-miniconda')
        self.assertEqual(setup['with']['miniforge-version'], "${{ matrix.os == 'macos-26-intel' && 'latest' || '' }}")


if __name__ == '__main__':
    unittest.main()
