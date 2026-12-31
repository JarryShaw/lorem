# -*- coding: utf-8 -*-
"""The Python version tiers of #137: the tier file, its reader, its weekly updater, and the prose restating them.

The tier file is read with a line pattern, as the file is laid out one version a
line, so the tiers are pinned without :mod:`tomllib`. Its reader and updater need
:mod:`tomllib`, so their tests run from 3.11, and the ones reading the workflows
need PyYAML. Every file is read with LF line ends, as the updater's ubuntu runner
checks it out, whatever this checkout's are. An sdist ships no ``.github/``, so
every test here skips there.

"""

#: Test tier (#172): reads the tier file and drives its reader and updater, which run on one interpreter.
__tier__ = 'LATEST'

import collections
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
#: The files holding sentences that restate the tiers (#168).
SECURITY = 'SECURITY.md'
PROCESS = 'docs/source/contributing/conventions/process.rst'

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
                versions[impl] = collections.OrderedDict()  # Python 3.5's dict keeps no order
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


def checked_out(path):
    """The text file at ``path`` as the updater reads it on its ubuntu runner.

    The updater reads bytes, keeping line ends, and the runner checks them out as
    the LF that git holds. A Windows checkout writes them as CRLF (``* text=auto``
    in :file:`.gitattributes`), so CRLF is read as LF here.

    """
    with open(path, 'rb') as file:
        return file.read().decode('utf-8').replace('\r\n', '\n')


def read(root, path):
    """The file at ``path`` under ``root``, as :func:`checked_out` reads it."""
    return checked_out(os.path.join(root, path))


def copy_checked_out(source, target):
    """Copy ``source`` to ``target`` as :func:`checked_out` reads it, LF line ends and all."""
    with open(target, 'wb') as file:
        file.write(checked_out(source).encode('utf-8'))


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
        # The runner's checkout, which has LF line ends whatever this one has.
        shutil.copytree(os.path.join(ROOT, '.github'), os.path.join(self.tmp, '.github'),
                        copy_function=copy_checked_out)
        for path in (SECURITY, PROCESS):
            os.makedirs(os.path.dirname(os.path.join(self.tmp, path)), exist_ok=True)
            copy_checked_out(os.path.join(ROOT, path), os.path.join(self.tmp, path))
        classifiers = ''.join('    "Programming Language :: Python :: {}",\n'.format(version)
                              for version in KTLO['cpython'] + SUPPORTED['cpython'])
        with open(os.path.join(self.tmp, 'pyproject.toml'), 'w', encoding='utf-8', newline='') as file:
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
        self.assertEqual(texts[SECURITY], read(ROOT, SECURITY).replace(
            'CPython 3.11 through 3.15', 'CPython 3.12 through 3.15').replace(
            'CPython 3.5 through 3.10', 'CPython 3.5 through 3.11'))
        self.assertEqual(texts[PROCESS], read(ROOT, PROCESS).replace(
            'CPython 3.11 to 3.15', 'CPython 3.12 to 3.15').replace('3.5 to 3.10', '3.5 to 3.11'))
        self.assertEqual([note for note in plan['notes'] if note['kind'] == 'manual'], [])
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


@needs_tree
@needs_tomllib
class ProseTest(unittest.TestCase):
    """The sentences and lists util/update_python_versions.py rewrites state the tier file (#168).

    Regenerating them from the file as it stands changes nothing and leaves nothing
    to edit by hand, so an edit to either side that the other does not follow fails
    :meth:`test_the_prose_states_the_tiers`. The weekly job runs it on the tree it
    rewrote, in its audit. The other tests prove each fault fails it.

    """

    def setUp(self):
        self.up = load('update_python_versions')
        self.facts = self.up.make_facts(self.up.pv.load())

    def check(self, root):
        """Regenerating each file under ``root`` from the tier file changes nothing and leaves nothing by hand."""
        for path in self.up.TARGETS:
            if path != self.up.TIER_FILE:
                text = read(root, path)
                with self.subTest(root=root, path=path):
                    self.assertEqual(self.up.regenerate(path, text, self.facts), (text, []))

    def test_the_prose_states_the_tiers(self):
        self.assertEqual(sorted(self.up.CLAIMS), [SECURITY, PROCESS])
        self.check(ROOT)

    def test_a_crlf_checkout_states_the_tiers(self):
        """A Windows checkout, simulated: each file the updater writes, with CRLF line ends, passes as the LF one does.

        The CRLF text itself would not, which is why :func:`checked_out` reads it as LF.

        """
        tmp = tempfile.mkdtemp(prefix='lorem-crlf-')
        self.addCleanup(shutil.rmtree, tmp)
        for path in self.up.TARGETS:
            os.makedirs(os.path.dirname(os.path.join(tmp, path)), exist_ok=True)
            with open(os.path.join(tmp, path), 'wb') as file:
                file.write(read(ROOT, path).replace('\n', '\r\n').encode('utf-8'))
        self.assertEqual(self.up.make_facts(self.up.pv.load(os.path.join(tmp, self.up.TIER_FILE))), self.facts)
        with open(os.path.join(tmp, SECURITY), encoding='utf-8', newline='') as file:
            crlf = file.read()
        self.assertNotEqual(self.up.regenerate(SECURITY, crlf, self.facts), (crlf, []))
        self.check(tmp)

    def sentences(self):
        """Each claim, its file's text, and where its sentence and first group sit in that text."""
        for path, claims in sorted(self.up.CLAIMS.items()):
            text = read(ROOT, path)
            view, origin = self.up.prose_view(text)
            for claim in claims:
                match = re.search(claim.pattern, view)
                self.assertIsNotNone(match, claim.pattern)
                yield (path, claim, text, (origin[match.start()], origin[match.end() - 1] + 1),
                       (origin[match.start(1)], origin[match.end(1) - 1] + 1))

    def test_a_stale_sentence_fails(self):
        """It is rewritten to the tiers, so the check compares a different text."""
        for path, claim, text, _, (start, end) in self.sentences():
            stale = text[:start] + '3.4' + text[end:]
            with self.subTest(path=path, claim=claim.pattern):
                self.assertEqual(self.up.regenerate(path, stale, self.facts), (text, []))

    def test_a_missing_sentence_fails(self):
        for path, claim, text, (start, end), _ in self.sentences():
            missing = text[:start] + text[end:]
            with self.subTest(path=path, claim=claim.pattern):
                self.assertEqual(self.up.regenerate(path, missing, self.facts),
                                 (missing, ['`{}` matches 0 times'.format(claim.pattern)]))

    def test_a_sentence_matched_twice_fails(self):
        for path, claim, text, (start, end), _ in self.sentences():
            doubled = text[:end] + ' ' + text[start:end] + text[end:]
            with self.subTest(path=path, claim=claim.pattern):
                self.assertEqual(self.up.regenerate(path, doubled, self.facts),
                                 (doubled, ['`{}` matches 2 times'.format(claim.pattern)]))

    def test_a_sentence_it_cannot_rewrite_fails(self):
        """A tier with a gap or none has no span to name, and a span wrapped over a line break is left whole."""
        (claim,) = self.up.CLAIMS[SECURITY]
        text = read(ROOT, SECURITY)
        unstated = '`{}` cannot state a tier that is empty or has a gap'.format(claim.pattern)
        moved = dict(self.facts, supported=self.facts['supported'][1:],
                     ktlo=self.facts['ktlo'] + self.facts['supported'][:1])
        for facts in (dict(self.facts, supported=['3.11', '3.13']), dict(self.facts, **{'pypy-ktlo': []})):
            with self.subTest(facts=facts):
                self.assertEqual(self.up.apply_claims(text, [claim], facts), (text, [unstated]))
        span = 'CPython ' + self.up.stretch(self.facts['ktlo'], ' through ')
        wrapped = text.replace(span, span.replace(' through ', ' through\n'))
        self.assertNotEqual(wrapped, text)
        self.assertEqual(self.up.apply_claims(wrapped, [claim], moved),
                         (wrapped, ['`{}` group 3 spans a line break'.format(claim.pattern)]))

    def test_a_tier_is_named_by_its_ends(self):
        for tier, named in ((['pypy3.12'], '3.12'), (['pypy3.12', 'pypy3.13'], '3.12 to 3.13'),
                            (KTLO['cpython'], '3.5 to 3.10'), (['3.11', '3.13'], None), ([], None)):
            with self.subTest(tier=tier):
                self.assertEqual(self.up.stretch(tier, ' to '), named)


if __name__ == '__main__':
    unittest.main()
