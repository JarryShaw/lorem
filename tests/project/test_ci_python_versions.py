# -*- coding: utf-8 -*-
"""The Python version tiers of #137: the tier file, its reader, and its weekly updater.

The tier file is read with a line pattern, as the file is laid out one version a
line, so the tiers are pinned on every leg. Its reader and updater need
:mod:`tomllib`, so their tests run from 3.11, and the ones reading the workflows
need PyYAML. An sdist ships no ``.github/``, so every test here skips there.

"""

import copy
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

try:
    import yaml
except ImportError:  # the test legs install nothing
    yaml = None

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TIER_FILE = os.path.join(ROOT, '.github', 'python-versions.toml')
UTIL = os.path.join(ROOT, 'util')

ENTRY = re.compile(r'^"(?P<version>[^"]+)" = \{ (?P<fields>[^{}]*) \}')
FIELD = re.compile(r'(\w+) = "([^"]*)"')
SECTION = re.compile(r'^\[versions\.(\w+)\]$')

#: The owner's ruling on #132, as #137 states it.
SUPPORTED = {'cpython': ['3.11', '3.12', '3.13', '3.14', '3.15'], 'pypy': ['pypy3.12']}
KTLO = {'cpython': ['3.5', '3.6', '3.7', '3.8', '3.9', '3.10'],
        'pypy': ['pypy3.8', 'pypy3.9', 'pypy3.10', 'pypy3.11']}
PLACES = {'3.5': {'container': 'python:3.5'}, '3.6': {'container': 'python:3.6'},
          '3.7': {'runner': 'ubuntu-22.04'}, '3.8': {'runner': 'ubuntu-24.04'}, '3.9': {'runner': 'ubuntu-24.04'}}
REQUIRED = ['Required checks passed', 'Compat Python 3.11', 'Compat Python 3.12', 'Compat Python 3.13',
            'Compat Python 3.14', 'Compat Python 3.15']

needs_tree = unittest.skipUnless(os.path.isdir(os.path.dirname(TIER_FILE)), 'the sdist ships no .github/')
needs_tomllib = unittest.skipUnless(sys.version_info >= (3, 11), 'util/python_versions.py needs tomllib (3.11)')
needs_yaml = unittest.skipUnless(yaml is not None, 'reading the workflows needs PyYAML')


def read_tiers():
    """The tier file as ``(latest, {impl: {version: entry}})``, by its lines."""
    latest, versions, impl = None, {}, None
    with open(TIER_FILE, encoding='utf-8') as file:
        for line in file:
            line = line.rstrip('\n')
            if line.startswith('latest = '):
                latest = line.split('"')[1]
            section = SECTION.match(line)
            if section:
                impl = section.group(1)
                versions[impl] = {}
            entry = ENTRY.match(line)
            if entry and impl:
                versions[impl][entry.group('version')] = dict(FIELD.findall(entry.group('fields')))
    return latest, versions


def load(name):
    """The script :file:`util/<name>.py`, loaded by path."""
    spec = importlib.util.spec_from_file_location(name, os.path.join(UTIL, name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@needs_tree
class TierFileTest(unittest.TestCase):
    """The tiers, runners and containers are the ruling's."""

    def test_tiers(self):
        latest, versions = read_tiers()
        self.assertEqual(latest, '3.15')
        for impl in ('cpython', 'pypy'):
            tiers = {}
            for version, entry in versions[impl].items():
                tiers.setdefault(entry['tier'], []).append(version)
            self.assertEqual(tiers.get('supported'), SUPPORTED[impl], impl)
            self.assertEqual(tiers.get('ktlo'), KTLO[impl], impl)

    def test_places(self):
        _, versions = read_tiers()
        for impl, entries in versions.items():
            for version, entry in entries.items():
                place = {key: value for key, value in entry.items() if key != 'tier'}
                self.assertEqual(place, PLACES.get(version, {}), version)


@needs_tree
@needs_tomllib
class ReaderTest(unittest.TestCase):
    """util/python_versions.py: what it accepts, and the matrices it writes."""

    def setUp(self):
        self.pv = load('python_versions')
        with open(TIER_FILE, encoding='utf-8') as file:
            self.text = file.read()

    def check_refused(self, old, new, message):
        self.assertIn(old, self.text)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'python-versions.toml')
            with open(path, 'w', encoding='utf-8') as file:
                file.write(self.text.replace(old, new))
            with self.assertRaisesRegex(ValueError, message):
                self.pv.load(path)

    def test_load(self):
        data = self.pv.load()
        self.assertEqual(self.pv.tier(data, 'cpython', 'ktlo'), KTLO['cpython'])

    def test_refusals(self):
        self.check_refused('"3.11" = { tier = "supported" }',
                           '"3.11" = { tier = "supported", container = "python:3.11" }', 'takes no runner')
        self.check_refused('container = "python:3.5"', 'container = "python:3.5-slim"', 'is not')
        self.check_refused('"3.5" = { tier = "ktlo", container = "python:3.5" }',
                           '"3.5" = { tier = "ktlo", container = "python:3.5", runner = "ubuntu-22.04" }',
                           'not both')
        self.check_refused('"pypy3.8" = { tier = "ktlo" }', '"pypy3.8" = { tier = "ktlo", container = "pypy:3.8" }',
                           'only CPython')
        self.check_refused('runner = "ubuntu-22.04"', 'runner = "ubuntu-latest"', 'not an ubuntu-YY.04 image')
        self.check_refused('latest = "3.15"', 'latest = "3.14"', 'newest supported')

    def test_outputs(self):
        values = {name: json.loads(value) if value.startswith('{') else value
                  for name, value in self.pv.outputs(self.pv.load()).items()}
        self.assertEqual(values['latest'], '3.15')
        self.assertEqual(values['test'], {'python-version': SUPPORTED['cpython'] + SUPPORTED['pypy'],
                                          'include': [{'python-version': '3.15', 'coverage': True}]})
        self.assertEqual(values['test-latest'], {'python-version': ['3.15'],
                                                 'include': [{'python-version': '3.15', 'coverage': True}]})
        legs = []
        for version in KTLO['cpython'] + KTLO['pypy']:
            leg = {'python-version': version, 'ktlo': True}
            place = PLACES.get(version, {})
            if 'runner' in place:
                leg['os'] = place['runner']
            if 'container' in place:
                leg['container'] = place['container']
            legs.append(leg)
        self.assertEqual(values['test-ktlo'], {'python-version': KTLO['cpython'] + KTLO['pypy'], 'include': legs})
        self.assertEqual(values['compatibility'], {'python-version': SUPPORTED['cpython'],
                                                   'include': legs[:len(KTLO['cpython'])]})
        self.assertEqual(values['compatibility-supported'], {'python-version': SUPPORTED['cpython'], 'include': []})


#: The sources a week with no change would read: the tier file's own tiers.
README = '''| Image | Architecture | YAML Label | Included Software |
| --- | --- | --- | --- |
| Ubuntu 26.04 | x64 | `ubuntu-26.04` | [ubuntu-26.04] |
| Ubuntu 24.04 | x64 | `ubuntu-latest` or `ubuntu-24.04` | [ubuntu-24.04] |
| Ubuntu 22.04 | x64 | `ubuntu-22.04` | [ubuntu-22.04] |
| macOS 15 Arm64 | arm64 | `macos-latest` or `macos-15` | [macOS-15-arm64] |
| Windows Server 2025 | x64 | `windows-latest` or `windows-2025` | [windows-2025] |
'''
LINUX = {'24.04', '26.04'}
EVERYWHERE = [{'platform': 'linux', 'platform_version': image, 'arch': 'x64'} for image in sorted(LINUX)] + \
    [{'platform': 'darwin', 'arch': 'arm64'}, {'platform': 'win32', 'arch': 'x64'}]


def sources():
    cycle = {'3.16': {'status': 'feature'}, '3.15': {'status': 'bugfix'}, '3.14': {'status': 'bugfix'},
             '2.7': {'status': 'end-of-life'}}
    cycle.update(('3.{}'.format(minor), {'status': 'security'}) for minor in (11, 12, 13))
    cycle.update(('3.{}'.format(minor), {'status': 'end-of-life'}) for minor in range(0, 11))
    builds = {'3.10': EVERYWHERE[:2], '3.9': EVERYWHERE[:1], '3.8': EVERYWHERE[:1],
              '3.7': [{'platform': 'linux', 'platform_version': '22.04', 'arch': 'x64'}]}
    builds.update(('3.{}'.format(minor), EVERYWHERE) for minor in range(11, 16))
    manifest = [{'version': version + '.1', 'stable': True, 'files': files} for version, files in builds.items()]
    manifest.append({'version': '3.16.0a1', 'stable': False, 'files': EVERYWHERE})
    pypy = [{'pypy_version': release, 'python_version': python, 'stable': True,
             'files': [{'platform': 'linux', 'arch': 'x64'}]}
            for release, python in (('7.3.21', '3.12.12'), ('7.3.20', '3.11.13'), ('7.3.19', '3.10.16'),
                                    ('7.3.16', '3.9.19'), ('7.3.11', '3.8.16'))]
    return {'release-cycle': cycle, 'pypy': pypy, 'manifest': manifest, 'runner-images': README}


@needs_tree
@needs_tomllib
@needs_yaml
class UpdaterTest(unittest.TestCase):
    """util/update_python_versions.py, on a copy of the tree and the sources above."""

    def setUp(self):
        self.up = load('update_python_versions')
        self.tmp = tempfile.mkdtemp(prefix='lorem-tiers-')
        self.addCleanup(shutil.rmtree, self.tmp)
        shutil.copytree(os.path.join(ROOT, '.github'), os.path.join(self.tmp, '.github'))
        classifiers = ''.join('    "Programming Language :: Python :: {}",\n'.format(version)
                              for version in KTLO['cpython'] + SUPPORTED['cpython'])
        with open(os.path.join(self.tmp, 'pyproject.toml'), 'w', encoding='utf-8') as file:
            file.write('[project]\nclassifiers = [\n' + classifiers + ']\n')
        self.root = self.up.pathlib.Path(self.tmp)

    def test_required_contexts(self):
        workflows = self.up.load_workflows(self.root)
        values = self.up.pv.outputs(self.up.pv.load(self.root / self.up.TIER_FILE))
        self.assertEqual(self.up.required_contexts(workflows, values), REQUIRED)
        names = self.up.leg_names(workflows, values)
        self.assertEqual(names[('python-compatibility.yml', 'compatibility')]['3.5'], 'Compat Python 3.5 (KTLO)')
        self.assertEqual(names[('unit-tests.yml', 'test')]['3.5'], 'Python 3.5 (KTLO)')
        self.assertEqual(names[('unit-tests.yml', 'test')]['pypy3.12'], 'Python pypy3.12')

    def test_labels(self):
        labels = self.up.workflow_labels(self.up.load_workflows(self.root))
        self.assertEqual(labels['default'], ['ubuntu-latest'])
        self.assertEqual(labels['latest'], ['ubuntu-latest'])

    def test_render_keeps_the_file(self):
        with open(TIER_FILE, encoding='utf-8') as file:
            text = file.read()
        data = self.up.pv.load()
        self.assertEqual(self.up.render_tier_file(text, data['latest'], data['versions']), text)

    def test_no_change(self):
        plan, texts = self.up.compute_plan(self.root, sources())
        self.assertEqual((plan['changes'], plan['changed_files'], texts), ([], [], {}))
        self.assertEqual(plan['required'], {'remove': [], 'add': []})
        self.assertEqual([note['kind'] for note in plan['notes']], ['held'])  # 3.16, a feature branch

    def test_supported_moves_to_ktlo(self):
        found = sources()
        found['release-cycle']['3.11'] = {'status': 'end-of-life'}
        plan, texts = self.up.compute_plan(self.root, found)
        self.assertEqual([(change['version'], change['after']) for change in plan['changes']],
                         [('3.11', {'tier': 'ktlo'})])
        self.assertEqual(plan['required'], {'remove': ['Compat Python 3.11'], 'add': []})
        self.assertIn(['Compat Python 3.11', 'Compat Python 3.11 (KTLO)'], plan['renamed'])
        self.assertIn(['Python 3.11', 'Python 3.11 (KTLO)'], plan['renamed'])
        self.assertIn('"3.11" = { tier = "ktlo" }\n', texts[self.up.TIER_FILE])
        self.assertIn('Python Version: [e.g. 3.15, 3.14, 3.12]', texts['.github/ISSUE_TEMPLATE/bug_report.md'])
        self.assertNotIn('pyproject.toml', texts)  # every CPython version keeps its classifier
        self.assertEqual(plan['title'], 'ci(python): 3.11 moves to KTLO (#137)')

    def test_retired_image_moves_to_a_container(self):
        found = sources()
        found['runner-images'] = README.replace('| Ubuntu 22.04 | x64 | `ubuntu-22.04` | [ubuntu-22.04] |\n', '')
        plan, texts = self.up.compute_plan(self.root, found)
        self.assertEqual([(change['version'], change['after']) for change in plan['changes']],
                         [('3.7', {'tier': 'ktlo', 'container': 'python:3.7'})])
        self.assertIn('"3.7" = { tier = "ktlo", container = "python:3.7" }\n', texts[self.up.TIER_FILE])
        self.assertEqual(plan['required'], {'remove': [], 'add': []})

    def test_new_version_held_without_builds(self):
        found = sources()
        found['release-cycle']['3.16'] = {'status': 'bugfix'}
        plan, _ = self.up.compute_plan(self.root, found)
        self.assertEqual(plan['changes'], [])
        found = copy.deepcopy(found)
        found['manifest'].append({'version': '3.16.0', 'stable': True, 'files': EVERYWHERE})
        plan, texts = self.up.compute_plan(self.root, found)
        self.assertEqual([change['version'] for change in plan['changes']], ['3.16'])
        self.assertEqual(plan['latest'], ['3.15', '3.16'])
        self.assertEqual(plan['required']['add'], ['Compat Python 3.16'])
        self.assertIn('latest = "3.16"', texts[self.up.TIER_FILE])

    def test_fill_template(self):
        with open(os.path.join(ROOT, '.github', 'PULL_REQUEST_TEMPLATE.md'), encoding='utf-8') as file:
            body = self.up.fill_template(file.read(), 'DESCRIPTION', 'success')
        self.assertIn('- [x] `ci`', body)
        self.assertIn('passes, and a test case covers the change -- not run; the audit passed (below)', body)
        self.assertIn('\nDESCRIPTION\n', body)

    def test_audit_is_the_workflows(self):
        workflow = self.up.load_workflows(self.root)['cron-python-versions.yml']
        step = next(step for step in workflow['jobs']['detect']['steps'] if step.get('id') == 'audit')
        self.assertEqual(step['run'].split()[:4], ['python', '-m', 'unittest', '-v'])
        self.assertEqual(tuple(word for word in step['run'].split() if word.startswith('tests.')), self.up.AUDIT)


if __name__ == '__main__':
    unittest.main()
