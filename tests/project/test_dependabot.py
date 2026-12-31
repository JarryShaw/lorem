# -*- coding: utf-8 -*-
"""Dependabot opens the dependency updates, and PyUp opens none (#133).

* :class:`TestTheEcosystems`: :file:`.github/dependabot.yml` watches ``pip`` over the root and :file:`docs`, each
  holding a manifest, and ``github-actions`` from the root, each weekly and into ``develop``, and no other
  ecosystem. No entry sets ``labels``, which would replace Dependabot's defaults: ``dependencies``, the label
  :file:`.github/release.yml` files the updates under, and the ecosystem's.
* :class:`TestTheCodeQLGroup`: the ``github-actions`` entry groups the ``github/codeql-action`` steps, which have to
  be on one version, and the group claims no other action. :class:`TestTheMatcher` checks the pattern matching it
  relies on.
* :class:`TestDependabotCanBuildTheEditable`: the ``pip`` job's Pipfile installs this checkout editable, which
  builds from :file:`pyproject.toml` alone: no :file:`setup.py`, and a static ``readme``.
* :class:`TestPyUpOpensNoUpdates`: :file:`.pyup.yml` turns PyUp's update pull requests off, and lists no
  requirements file that turns them back on.

The YAML is read with PyYAML, which the test legs do not install, and :file:`pyproject.toml` with :mod:`tomllib`,
from Python 3.11. The source distribution ships none of :file:`.github/`, :file:`.pyup.yml` and the Pipfile, so
the tests reading them skip there.

"""

import glob
import os
import re
import tempfile
import unittest

from tests.project import test_ci_workflows as workflows

try:
    import yaml
except ImportError:  # the test legs install nothing
    yaml = None

try:
    import tomllib  # novermin: guarded, and the tests needing it skip without it
except ImportError:  # pragma: no cover
    tomllib = None

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GITHUB = os.path.join(ROOT, '.github')
DEPENDABOT = os.path.join(GITHUB, 'dependabot.yml')
#: PyUp's configuration.
PYUP = os.path.join(ROOT, '.pyup.yml')
#: Every ecosystem configured.
ECOSYSTEMS = ['github-actions', 'pip']
#: What the ``pip`` entry watches: :file:`pyproject.toml` and the Pipfile, and the docs build's pins.
PIP_DIRECTORIES = ['/', '/docs']
#: The branch every update targets, which carries the next minor or major release.
TARGET = 'develop'
#: The ecosystem whose dependencies are the ``uses:`` references.
ACTIONS = 'github-actions'
#: The group holding the CodeQL Action's steps, under :data:`ACTIONS`.
CODEQL_GROUP = 'codeql-action'
#: The action whose steps that group holds, without the step's sub-path.
CODEQL = 'github/codeql-action'
#: The Pipfile entry installing this checkout editable, which the ``pip`` job resolves.
EDITABLE = re.compile(r'(?m)^python-lorem\s*=\s*\{\s*editable\s*=\s*true\s*,\s*path\s*=\s*"\."\s*\}\s*$')
#: The ``readme`` of :file:`pyproject.toml`, a file named statically.
README = {'file': 'README.md', 'content-type': 'text/markdown'}


def checkout(needs_yaml=True):
    """Skip the caller where :file:`.github/` is missing, as in the source distribution, or PyYAML is."""
    if not os.path.isdir(GITHUB):
        raise unittest.SkipTest('.github/ is not shipped in the source distribution')
    if needs_yaml and yaml is None:
        raise unittest.SkipTest('reading the YAML needs PyYAML')


def read(path):
    with open(path, encoding='utf-8') as file:
        return file.read()


def updates():
    """The entries of :file:`.github/dependabot.yml`, by ecosystem."""
    return {entry['package-ecosystem']: entry for entry in yaml.safe_load(read(DEPENDABOT))['updates']}


def directories(entry):
    """What an entry watches, whichever of ``directory`` and ``directories`` it uses."""
    return list(entry['directories']) if 'directories' in entry else [entry['directory']]


def references():
    """Every non-local action a workflow's ``uses:`` names, without its commit.

    These are the names a group's ``patterns`` are matched against, the step's sub-path included:
    ``github/codeql-action/init``.

    """
    found = set()
    for name in workflows.names():
        for line in workflows.text(name).splitlines():
            match = workflows.USES.match(line)
            ref = match.group('ref').strip('\'"') if match else './'
            if not ref.startswith(('./', 'docker://')):
                found.add(ref.partition('@')[0])
    return found


def grouped(name, patterns):
    """Which of ``patterns`` claim the dependency ``name``.

    dependabot-core's ``WildcardMatcher`` folds case on both sides and reads ``*`` as its only wildcard, every other
    character literally.

    """
    return [pattern for pattern in patterns
            if re.fullmatch('.*'.join(re.escape(part) for part in pattern.lower().split('*')), name.lower(), re.S)]


def editable_build_faults(root):
    """What in ``root`` keeps Dependabot from building the Pipfile's editable package."""
    faults = []
    if EDITABLE.search(read(os.path.join(root, 'Pipfile'))) is None:
        faults.append('the Pipfile does not install the checkout editable, so the rest checks nothing')
    project = tomllib.loads(read(os.path.join(root, 'pyproject.toml')))['project']
    if 'readme' in project.get('dynamic', []):
        faults.append('pyproject.toml reads the readme dynamically')
    if project.get('readme') != README:
        faults.append("pyproject.toml's readme is {!r}, not {!r}".format(project.get('readme'), README))
    if os.path.exists(os.path.join(root, 'setup.py')):
        faults.append('setup.py exists, so Dependabot fetches and stubs it rather than pyproject.toml')
    return faults


class _Config(unittest.TestCase):
    """Loads :file:`.github/dependabot.yml`, or skips outside a checkout."""

    def setUp(self):
        checkout()
        self.assertTrue(os.path.isfile(DEPENDABOT), 'dependabot.yml is missing, so Dependabot opens no update')
        self.updates = updates()


class TestTheEcosystems(_Config):

    def test_it_is_version_2_with_one_entry_per_ecosystem(self):
        document = yaml.safe_load(read(DEPENDABOT))
        self.assertEqual(document['version'], 2)
        self.assertEqual(len(document['updates']), len(self.updates))

    def test_only_pip_and_github_actions_are_watched(self):
        self.assertEqual(sorted(self.updates), ECOSYSTEMS)

    def test_pip_watches_the_root_and_the_docs(self):
        self.assertEqual(directories(self.updates['pip']), PIP_DIRECTORIES)

    def test_each_pip_directory_holds_a_manifest(self):
        for directory in PIP_DIRECTORIES:
            with self.subTest(directory=directory):
                here = os.path.join(ROOT, directory.lstrip('/'))
                self.assertTrue(glob.glob(os.path.join(here, '*requirements*.txt'))
                                or os.path.isfile(os.path.join(here, 'pyproject.toml'))
                                or os.path.isfile(os.path.join(here, 'Pipfile')))

    def test_github_actions_reads_the_workflows_from_the_root(self):
        self.assertEqual(directories(self.updates[ACTIONS]), ['/'])
        self.assertTrue(workflows.names())

    def test_every_entry_is_weekly_into_develop(self):
        """The schema takes ``directory`` or ``directories``."""
        for ecosystem, entry in sorted(self.updates.items()):
            with self.subTest(ecosystem=ecosystem):
                self.assertEqual(entry['schedule'], {'interval': 'weekly'})
                self.assertEqual(entry.get('target-branch'), TARGET)
                self.assertEqual(len({'directory', 'directories'} & set(entry)), 1)

    def test_no_entry_replaces_the_default_labels(self):
        """``labels`` would replace ``dependencies``, which a release-notes category keys on, as
        :class:`tests.project.test_ci_release.TestReleaseNotes` pins."""
        for ecosystem, entry in sorted(self.updates.items()):
            with self.subTest(ecosystem=ecosystem):
                self.assertNotIn('labels', entry)


class TestTheCodeQLGroup(_Config):

    def setUp(self):
        super().setUp()
        self.groups = self.updates[ACTIONS].get('groups') or {}
        self.patterns = (self.groups.get(CODEQL_GROUP) or {}).get('patterns') or []

    def test_the_actions_entry_declares_the_group(self):
        self.assertIn(CODEQL_GROUP, self.groups)
        self.assertTrue(self.patterns)

    def test_no_other_ecosystem_declares_it(self):
        """``pip`` reads a manifest, never a ``uses:``, so a group there groups nothing."""
        for ecosystem, entry in sorted(self.updates.items()):
            if ecosystem != ACTIONS:
                with self.subTest(ecosystem=ecosystem):
                    self.assertNotIn(CODEQL_GROUP, entry.get('groups') or {})

    def test_the_patterns_claim_every_step_the_workflows_use(self):
        steps = sorted(name for name in references() if name.startswith(CODEQL + '/'))
        self.assertTrue(steps, 'no workflow uses {}, so the group holds nothing'.format(CODEQL))
        for name in steps:
            with self.subTest(action=name):
                self.assertTrue(grouped(name, self.patterns))

    def test_the_patterns_claim_nothing_else(self):
        """A wider pattern would batch unrelated bumps into the CodeQL pull request."""
        for name in sorted(references()):
            if not name.startswith(CODEQL + '/'):
                with self.subTest(action=name):
                    self.assertEqual(grouped(name, self.patterns), [])


class TestTheMatcher(unittest.TestCase):

    def test_it_reads_only_the_star(self):
        pattern = CODEQL + '/*'
        self.assertEqual(grouped('GitHub/CodeQL-Action/init', [pattern]), [pattern])
        self.assertEqual(grouped('actions/checkout', ['*']), ['*'])
        self.assertEqual(grouped(CODEQL, [pattern]), [])
        self.assertEqual(grouped(CODEQL + '/init', [CODEQL + '/[a-z]*']), [])


@unittest.skipIf(tomllib is None, 'tomllib needs Python 3.11')
class TestDependabotCanBuildTheEditable(unittest.TestCase):
    """The Pipfile's editable ``python-lorem`` reads its readme from :file:`pyproject.toml`.

    With no :file:`setup.py`, ``fetch_project_file`` in Dependabot's Python file fetcher fetches
    :file:`pyproject.toml` in its place, and the Pipfile updater writes it unstubbed, since ``SetupFileSanitizer``
    runs only on a :file:`setup.py`. A static ``readme`` does not depend on what a stub would supply.

    """

    def test_the_checkout_builds_unstubbed_with_a_static_readme(self):
        checkout(needs_yaml=False)
        self.assertEqual(editable_build_faults(ROOT), [])

    def test_each_fault_is_caught(self):
        pipfile = '[dev-packages]\npython-lorem = {editable = true, path = "."}\n'
        pyproject = ('[project]\nname = "python-lorem"\ndynamic = ["version"]\n'
                     'readme = { file = "README.md", content-type = "text/markdown" }\n')
        cases = [
            ({'Pipfile': '[dev-packages]\npython-lorem = "*"\n'},
             ['the Pipfile does not install the checkout editable, so the rest checks nothing']),
            ({'pyproject.toml': '[project]\nname = "python-lorem"\ndynamic = ["version", "readme"]\n'},
             ['pyproject.toml reads the readme dynamically',
              "pyproject.toml's readme is None, not {!r}".format(README)]),
            ({'pyproject.toml': pyproject.replace('{ file = "README.md", content-type = "text/markdown" }',
                                                  '"README.md"')},
             ["pyproject.toml's readme is 'README.md', not {!r}".format(README)]),
            ({'setup.py': 'import setuptools\nsetuptools.setup()\n'},
             ['setup.py exists, so Dependabot fetches and stubs it rather than pyproject.toml']),
        ]
        for files, faults in cases:
            with self.subTest(files=sorted(files)), tempfile.TemporaryDirectory(prefix='lorem-170-') as root:
                tree = {'Pipfile': pipfile, 'pyproject.toml': pyproject}
                tree.update(files)
                for name, text in tree.items():
                    with open(os.path.join(root, name), 'w', encoding='utf-8') as file:
                        file.write(text)
                self.assertEqual(editable_build_faults(root), faults)


class TestPyUpOpensNoUpdates(unittest.TestCase):
    """PyUp's update pull requests are off, and nothing in its file turns one back on."""

    def setUp(self):
        checkout()
        self.assertTrue(os.path.isfile(PYUP), '.pyup.yml is missing, so PyUp runs on its defaults')
        self.config = yaml.safe_load(read(PYUP))

    def test_the_global_update_is_off(self):
        self.assertIs(self.config.get('update'), False)

    def test_no_requirements_file_overrides_it(self):
        """A listed file takes its own ``update``, which defaults to ``all``."""
        for item in self.config.get('requirements') or []:
            with self.subTest(item=item):
                self.assertIsInstance(item, dict)
                (options,) = item.values()
                self.assertIs(options.get('update'), False)


if __name__ == '__main__':
    unittest.main()
