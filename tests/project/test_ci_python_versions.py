# -*- coding: utf-8 -*-
"""The Python version tiers of #137: the tier file, its reader, its weekly updater, and the prose restating them.

The tier file is read with a line pattern, as the file is laid out one version a
line, so the tiers are pinned without :mod:`tomllib`. The tests reading the
workflows need PyYAML. Every file is read with LF line ends, as the updater's ubuntu runner
checks it out, whatever this checkout's are. An sdist ships neither ``.github/``
nor ``docs/``, so every test reading them skips there.

Beside the tiers, ported from DictDumper's:

* :class:`ScriptTest` runs the reader on :data:`FIXTURE`, which holds a KTLO
  version in a container, one on an older image and a KTLO PyPy, and as a
  workflow runs it.
* :class:`MatrixExpansionTest` holds :func:`expand`, which the workflow tests expand
  a matrix by, to GitHub's documented examples.
* :class:`FromTheFileTest`: each matrix and each setup-python of every workflow read
  the tier file, the KTLO legs included, and the classifiers its supported tier.
* :class:`VersionsJobTest`: each ``python-versions`` job reads the tier file alone.
* :class:`FloorTest`: the docs index names the ``requires-python`` floor, as
  :mod:`tests.project.test_readme` holds the README to.

"""

from __future__ import annotations

#: Test tier (#172): reads the tier file and drives its reader and updater, which run on one interpreter.
__tier__ = 'LATEST'

import ast
import contextlib
import copy
import importlib.util
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from tests import _workflows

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
#: Each end-of-life version at or above the floor, KTLO until 3.0.0 (#185, #226).
KTLO = {'cpython': ['3.7', '3.8', '3.9', '3.10'], 'pypy': ['pypy3.8', 'pypy3.9', 'pypy3.10', 'pypy3.11']}
#: The image each KTLO version needs, as setup-python builds it for no newer one.
PLACES = {'3.7': {'runner': 'ubuntu-22.04'}, '3.8': {'runner': 'ubuntu-24.04'}, '3.9': {'runner': 'ubuntu-24.04'}}
REQUIRED = ['Required checks passed', 'Compat Python 3.11', 'Compat Python 3.12', 'Compat Python 3.13',
            'Compat Python 3.14', 'Compat Python 3.15']
#: The files holding sentences that restate the tiers (#168).
SECURITY = 'SECURITY.md'
PROCESS = 'docs/source/contributing/conventions/process.rst'
#: How every workflow runs the reader.
SCRIPT_STEP = 'python3 util/python_versions.py --github-output'
#: The runner every job running :data:`SCRIPT_STEP` is on, whose ``python3`` has :mod:`tomllib`.
RUNNER = 'ubuntu-latest'
#: A tier file to build cases from, unlike the live one in every version.
FIXTURE = {
    'latest': '3.13',
    'versions': {
        'cpython': {'3.10': {'tier': 'ktlo', 'container': 'python:3.10'},
                    '3.11': {'tier': 'ktlo', 'runner': 'ubuntu-24.04'},
                    '3.12': {'tier': 'supported'}, '3.13': {'tier': 'supported'}},
        'pypy': {'pypy3.10': {'tier': 'ktlo'}, 'pypy3.11': {'tier': 'supported'}},
    },
}
#: ``${{ needs.J.outputs.O }}`` or ``${{ steps.S.outputs.O }}``, optionally in ``fromJSON()`` and a property of it.
READ = re.compile(r'\$\{\{\s*(fromJSON\(\s*)?((?:needs|steps)\.[\w-]+\.outputs\.[\w-]+)\s*(?(1)\)((?:\.[\w-]+)*))'
                  r'\s*\}\}')
REF = re.compile(r'(needs|steps)\.([\w-]+)\.outputs\.([\w-]+)')
#: A matrix a light pull request cuts, ``fromJSON(<flag> == 'true' && <its matrix> || <the full one>)``.
LIGHT = re.compile(r"\$\{\{ fromJSON\(needs\.changes\.outputs\.(?P<flag>[\w-]+) == 'true' && "
                   r'(?P<cut>needs\.[\w-]+\.outputs\.[\w-]+) \|\| (?P<full>needs\.[\w-]+\.outputs\.[\w-]+)\) \}\}')
#: The ``changes`` output each light matrix is cut on.
LIGHT_FLAGS = {'unit-tests.yml': 'test-only', 'python-compatibility.yml': 'light'}
#: The docs index's sentence stating the ``requires-python`` floor, the version it names as its group.
FLOOR_SENTENCE = re.compile(r'supports\s+\*\*Python\s+(\d+(?:\.\d+)*)\*\*\s+or\s+later')

needs_tree = unittest.skipUnless(os.path.isdir(os.path.dirname(TIER_FILE)), 'the sdist ships no .github/')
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


def writable_copy(source, target, **options):
    """:func:`shutil.copytree`, each file by :func:`shutil.copyfile` unless ``copy_function`` is given, and each
    directory left writable, so a copy of a read-only checkout can be written and removed."""
    options.setdefault('copy_function', shutil.copyfile)
    shutil.copytree(source, target, **options)
    for directory, _, _ in os.walk(target):
        os.chmod(directory, os.stat(directory).st_mode | stat.S_IWUSR)


def need_tree():
    """Skip the caller partway, where the sdist leaves the tier file and the workflows out."""
    if not os.path.isdir(os.path.dirname(TIER_FILE)):
        raise unittest.SkipTest('the sdist ships no .github/')


def toml(value):
    """``value`` as a TOML value, every table inline; JSON's string escapes are TOML's."""
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, dict):
        return '{%s}' % ', '.join('{} = {}'.format(json.dumps(key), toml(item)) for key, item in value.items())
    if isinstance(value, list):
        return '[%s]' % ', '.join(map(toml, value))
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    raise TypeError('no TOML for {!r}'.format(value))


def live_outputs():
    """Every output the reader writes for the tier file as it stands."""
    need_tree()
    pv = load('python_versions')
    return pv.outputs(pv.load())


def script_output(name, job_id, ref):
    """The reader's output that ``ref``, read in job ``job_id`` of workflow ``name``, ends at.

    A ``needs`` reference is followed through the job it names, which must be in
    ``job_id``'s ``needs``, to that job's own ``outputs``; a ``steps`` one must
    name a step of the job that runs :data:`SCRIPT_STEP`.

    """
    jobs = _workflows.load(name)['jobs']
    found = REF.fullmatch(ref)
    assert found is not None, ref
    kind, target, output = found.groups()
    if kind == 'needs':
        needs = jobs[job_id].get('needs', [])
        assert target in ([needs] if isinstance(needs, str) else needs), '{} {} does not need {}'.format(
            name, job_id, target)
        outputs = jobs[target].get('outputs') or {}
        assert output in outputs, '{} {} hands on no output {!r}'.format(name, target, output)
        value = outputs[output]
        inner = READ.fullmatch(value)
        assert inner is not None and not inner.group(1), '{} {}.outputs.{} is {!r}'.format(name, target, output, value)
        return script_output(name, target, inner.group(2))
    step = next(step for step in jobs[job_id]['steps'] if step.get('id') == target)
    assert step['run'].strip() == SCRIPT_STEP, '{} {} step {} runs {!r}'.format(name, job_id, target, step['run'])
    return output


def resolve(name, job_id, text):
    """What ``text`` reads from the reader's outputs, or None if it reads none."""
    match = READ.fullmatch(str(text).strip())
    if match is None:
        return None
    output = script_output(name, job_id, match.group(2))
    values = live_outputs()
    assert output in values, '{} {} reads {!r}, which the reader does not write'.format(name, job_id, output)
    if not match.group(1):
        return values[output]
    found = json.loads(values[output])
    for key in filter(None, match.group(3).split('.')):
        found = found[key]
    return found


def matrix(name, job_id, light=False):
    """Job ``job_id``'s ``strategy.matrix``, each expression read from the reader.

    A :data:`LIGHT` matrix is read as a push expands it, or with ``light`` as a
    light pull request does.

    """
    raw = _workflows.load(name)['jobs'][job_id]['strategy']['matrix']
    cut = LIGHT.fullmatch(raw) if isinstance(raw, str) else None
    if cut is not None:
        assert cut.group('flag') == LIGHT_FLAGS.get(name), '{} {} cuts on {!r}'.format(name, job_id, cut.group('flag'))
        raw = '${{ fromJSON(%s) }}' % cut.group('cut' if light else 'full')
    elif light:
        raise AssertionError('{} {} has no light matrix'.format(name, job_id))
    if isinstance(raw, str):
        found = resolve(name, job_id, raw)
        assert isinstance(found, dict), '{} {} matrix is {!r}'.format(name, job_id, raw)
        return found
    return {key: resolve(name, job_id, value) if isinstance(value, str) else value for key, value in raw.items()}


def expand(spec):
    """The matrix combinations GitHub expands ``spec`` to, in its order.

    The original combinations are the base axes' product, less each one an
    ``exclude`` entry matches, in part or whole; a matrix with no axis has none.
    Then each ``include`` entry, by GitHub's documented rule, is merged into every
    original combination whose axes' values it matches, overwriting a value an
    earlier entry added, or, matching none, added as a combination of its own after
    the originals, into which no later entry merges.

    """
    spec = dict(spec)
    include, exclude = spec.pop('include', []), spec.pop('exclude', [])
    originals = [{}] if spec else []
    for key, values in spec.items():
        originals = [dict(combo, **{key: str(value)}) for combo in originals for value in values]
    originals = [combo for combo in originals
                 if not any(all(combo.get(key) == str(value) for key, value in entry.items()) for entry in exclude)]
    added = []
    for entry in include:
        entry = {key: str(value) if key in spec else value for key, value in entry.items()}
        matched = [combo for combo in originals
                   if all(combo[key] == value for key, value in entry.items() if key in spec)]
        for combo in matched:
            combo.update(entry)
        if not matched:
            added.append(dict(entry))
    return originals + added


def setups(job):
    """A job's setup-python steps."""
    return [step for step in job.get('steps', []) if str(step.get('uses', '')).startswith('actions/setup-python@')]


def ktlo_legs(data, impl):
    """Each KTLO version of ``impl`` in ``data`` as its leg: its ``runner`` as ``os``, and its ``container``."""
    found = []
    for version, entry in data['versions'][impl].items():
        if entry['tier'] == 'ktlo':
            leg = {'python-version': version, 'ktlo': True}
            if 'runner' in entry:
                leg['os'] = entry['runner']
            if 'container' in entry:
                leg['container'] = entry['container']
            found.append(leg)
    return found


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
            self.assertEqual(tiers.get('ktlo', []), KTLO[impl], impl)

    def test_places(self):
        _, versions = read_tiers()
        for impl, entries in versions.items():
            for version, entry in entries.items():
                place = {key: value for key, value in entry.items() if key != 'tier'}
                self.assertEqual(place, PLACES.get(version, {}), version)


@needs_tree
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
        """Each refusal, on an entry of the file as it stands, made KTLO where the refusal needs a KTLO CPython."""
        old = '"3.11" = { tier = "supported" }'
        self.check_refused(old, '"3.11" = { tier = "supported", container = "python:3.11" }', 'takes no runner')
        self.check_refused(old, '"3.11" = { tier = "ktlo", container = "python:3.11-slim" }', 'is not')
        self.check_refused(old, '"3.11" = { tier = "ktlo", container = "python:3.11", runner = "ubuntu-22.04" }',
                           'not both')
        self.check_refused('"pypy3.11" = { tier = "ktlo" }',
                           '"pypy3.11" = { tier = "ktlo", container = "pypy:3.11" }', 'only CPython')
        self.check_refused(old, '"3.11" = { tier = "ktlo", runner = "ubuntu-latest" }', 'not an ubuntu-YY.04 image')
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


class ScriptTest(unittest.TestCase):
    """util/python_versions.py on :data:`FIXTURE`, in the sdist too, and as a workflow runs it."""

    def setUp(self):
        self.pv = load('python_versions')
        self.tmp = tempfile.mkdtemp(prefix='lorem-137-')
        self.addCleanup(shutil.rmtree, self.tmp)

    def write(self, data):
        """``data`` written as a tier file, one top-level key per line."""
        path = os.path.join(self.tmp, 'python-versions.toml')
        with open(path, 'w', encoding='utf-8') as file:
            file.write(''.join('{} = {}\n'.format(json.dumps(key), toml(value)) for key, value in data.items()))
        return path

    def main(self, *argv, github_output=None):
        """The reader's ``main`` run in this process, with its status and stdout."""
        environ = {key: value for key, value in os.environ.items() if key != 'GITHUB_OUTPUT'}
        if github_output is not None:
            environ['GITHUB_OUTPUT'] = github_output
        stdout = io.StringIO()
        with mock.patch.dict(os.environ, environ, clear=True), contextlib.redirect_stdout(stdout):
            status = self.pv.main(list(argv))
        return status, stdout.getvalue()

    @staticmethod
    def parse_github_output(text):
        """``$GITHUB_OUTPUT`` as the runner reads it: ``name=value`` lines."""
        return dict(line.split('=', 1) for line in text.splitlines())

    def test_the_file_loads_and_latest_is_the_newest_supported_cpython(self):
        need_tree()
        data = self.pv.load()
        self.assertEqual(data['latest'], max(self.pv.tier(data, 'cpython', 'supported'), key=self.pv.key))
        self.assertTrue(self.pv.tier(data, 'pypy', 'supported'))
        self.assertTrue(os.path.samefile(str(self.pv.FILE), TIER_FILE), self.pv.FILE)

    def test_the_fixture_round_trips(self):
        self.assertEqual(self.pv.load(self.write(FIXTURE)), FIXTURE)

    def test_a_malformed_file_is_refused_with_its_reason(self):
        """Each case is refused for its first problem, which :func:`load` names; :class:`ReaderTest` holds the
        runner and container refusals."""
        cpython = FIXTURE['versions']['cpython']
        versions = FIXTURE['versions']
        shape = 'cpython 3.13: an entry is {"tier": ...}, with an optional "runner" or "container"'
        reasons = {
            # The updater holds a pre-release out of the file; KTLO, the end-of-life tier, loads.
            'a pre-release tier': "cpython 3.14: tier 'pre-release' is not one of",
            'an unknown tier': "cpython 3.14: tier 'blocking' is not one of",
            'a misspelt version': 'cpython 3.14.0: not spelt as',
            'a free-threaded build': 'cpython 3.14t: not spelt as',
            'an unknown key': shape,
            'an entry that is no table': shape,
            'a supported version on a runner': 'cpython 3.13: a supported version runs on ubuntu-latest, so it takes '
                                               'no runner or container',
            'out of order': 'cpython: list the versions oldest first',
            'latest is KTLO': "latest '3.11' is not a supported CPython version",
            'latest is not the newest': "latest '3.12' is not the newest supported CPython version",
            'latest is PyPy': "latest 'pypy3.11' is not a supported CPython version",
            'an unknown top-level key': 'the top level holds "latest" and "versions", and nothing else',
            'no latest': 'the top level holds "latest" and "versions", and nothing else',
            'no PyPy': '"versions" maps each of',
            'PyPy lists nothing': 'pypy lists no versions',
            'versions is an array': '"versions" maps each of',
            'PyPy is an array': 'pypy lists no versions',
            'GraalPy': '"versions" maps each of',
        }
        cases = {
            'a pre-release tier': dict(cpython, **{'3.14': {'tier': 'pre-release'}}),
            'an unknown tier': dict(cpython, **{'3.14': {'tier': 'blocking'}}),
            'a misspelt version': dict(cpython, **{'3.14.0': {'tier': 'supported'}}),
            'a free-threaded build': dict(cpython, **{'3.14t': {'tier': 'supported'}}),
            'an unknown key': dict(cpython, **{'3.13': {'tier': 'supported', 'os': 'ubuntu-24.04'}}),
            'an entry that is no table': dict(cpython, **{'3.13': 1}),
            'a supported version on a runner': dict(cpython, **{'3.13': {'tier': 'supported',
                                                                         'runner': 'ubuntu-24.04'}}),
            'out of order': dict(reversed(list(cpython.items()))),
        }
        for label, entries in cases.items():
            with self.subTest(case=label), self.assertRaisesRegex(ValueError, re.escape(reasons[label])):
                self.pv.load(self.write(dict(FIXTURE, versions=dict(versions, cpython=entries))))
        for label, data in (('latest is KTLO', dict(FIXTURE, latest='3.11')),
                            ('latest is not the newest', dict(FIXTURE, latest='3.12')),
                            ('latest is PyPy', dict(FIXTURE, latest='pypy3.11')),
                            ('an unknown top-level key', dict(FIXTURE, exemptions={})),
                            ('no latest', {'versions': versions}),
                            ('no PyPy', dict(FIXTURE, versions={'cpython': cpython})),
                            ('PyPy lists nothing', dict(FIXTURE, versions=dict(versions, pypy={}))),
                            ('versions is an array', dict(FIXTURE, versions=['cpython', 'pypy'])),
                            ('PyPy is an array', dict(FIXTURE, versions=dict(versions, pypy=['pypy3.11']))),
                            ('GraalPy', dict(FIXTURE, versions=dict(versions, graalpy={
                                'graalpy-25.0': {'tier': 'supported'}})))):
            with self.subTest(case=label), self.assertRaisesRegex(ValueError, re.escape(reasons[label])):
                self.pv.load(self.write(data))
        invalid = os.path.join(self.tmp, 'invalid.toml')
        with open(invalid, 'w', encoding='utf-8') as file:
            file.write('latest = 3.15\nlatest = "3.15"\n')
        with self.subTest(case='not TOML'), self.assertRaises(ValueError):
            self.pv.load(invalid)

    def test_a_version_that_is_not_a_python_version_is_refused_a_key(self):
        """:func:`load` checks each spelling before it orders the versions; a direct call with any other is
        refused."""
        self.assertEqual((self.pv.key('3.5'), self.pv.key('pypy3.12')), ((3, 5), (3, 12)))
        for version in ('2.7', '3.14t', 'pypy-3.12', 'graalpy3.12', '3.x'):
            with self.subTest(version=version), self.assertRaisesRegex(
                    ValueError, '^{}$'.format(re.escape('not a Python version: {!r}'.format(version)))):
                self.pv.key(version)

    def test_each_output_has_its_documented_shape(self):
        """The KTLO legs carry ``ktlo``, and ``os`` or ``container`` where the file names a place."""
        self.assertEqual(self.pv.outputs(self.pv.load(self.write(FIXTURE))), {
            'latest': '3.13',
            'test': '{"python-version":["3.12","3.13","pypy3.11"],'
                    '"include":[{"python-version":"3.13","coverage":true}]}',
            'test-latest': '{"python-version":["3.13"],"include":[{"python-version":"3.13","coverage":true}]}',
            'test-ktlo': '{"python-version":["3.10","3.11","pypy3.10"],"include":['
                         '{"python-version":"3.10","ktlo":true,"container":"python:3.10"},'
                         '{"python-version":"3.11","ktlo":true,"os":"ubuntu-24.04"},'
                         '{"python-version":"pypy3.10","ktlo":true}]}',
            'compatibility': '{"python-version":["3.12","3.13"],"include":['
                             '{"python-version":"3.10","ktlo":true,"container":"python:3.10"},'
                             '{"python-version":"3.11","ktlo":true,"os":"ubuntu-24.04"}]}',
            'compatibility-supported': '{"python-version":["3.12","3.13"],"include":[]}',
        })

    def test_the_command_line_writes_each_output_as_the_runner_reads_it(self):
        values = live_outputs()
        output = os.path.join(self.tmp, 'github-output')
        status, printed = self.main('--github-output', github_output=output)
        self.assertEqual(status, 0, printed)
        with open(output, encoding='utf-8') as file:
            self.assertEqual(self.parse_github_output(file.read()), values)
        self.assertEqual(self.main('latest', 'test-ktlo'),
                         (0, '{}\n{}\n'.format(values['latest'], values['test-ktlo'])))
        # Without names, every output, a line each.
        self.assertEqual(self.main(), (0, ''.join('{}: {}\n'.format(name, value) for name, value in values.items())))
        stale = self.write(dict(FIXTURE, latest='3.11'))
        for argv, env, title in ((('nope',), None, 'Cannot read the Python version tiers'),
                                 (('--github-output',), None, 'GITHUB_OUTPUT is not set'),
                                 (('--github-output',), '', 'GITHUB_OUTPUT is not set'),
                                 (('--file', stale), None, 'Cannot read the Python version tiers')):
            with self.subTest(argv=argv, github_output=env):
                status, printed = self.main(*argv, github_output=env)
                self.assertEqual(status, 1)
                self.assertRegex(printed, '^::error title={}::'.format(re.escape(title)))
        # And as a workflow runs it, by path, with nothing but the runner's environment.
        os.remove(output)
        result = subprocess.run([sys.executable, '-B', os.path.join(UTIL, 'python_versions.py'), '--github-output'],
                                cwd=ROOT, env={'GITHUB_OUTPUT': output, 'PATH': ''}, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, universal_newlines=True, check=False, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        with open(output, encoding='utf-8') as file:
            self.assertEqual(self.parse_github_output(file.read()), values)

    def test_the_script_runs_on_the_runners_own_python3(self):
        """Standard library only, and every job runs it on :data:`RUNNER` before any setup-python."""
        with open(os.path.join(UTIL, 'python_versions.py'), encoding='utf-8') as file:
            tree = ast.parse(file.read())
        imported = {alias.name.split('.')[0] for node in ast.walk(tree) if isinstance(node, ast.Import)
                    for alias in node.names}
        imported |= {node.module.split('.')[0] for node in ast.walk(tree)
                     if isinstance(node, ast.ImportFrom) and node.module and not node.level}
        self.assertLessEqual(imported, {'__future__', '_actions', 'argparse', 'collections', 'json', 'os', 'pathlib',
                                        're', 'sys', 'tomllib', 'typing', 'util'})
        need_tree()
        found = []
        for path in sorted(_workflows.WORKFLOWS.glob('*.yml')):
            for job_id, job in (_workflows.load(path).get('jobs') or {}).items():
                steps = job.get('steps', [])
                for index, step in enumerate(steps):
                    if str(step.get('run', '')).strip() != SCRIPT_STEP:
                        continue
                    found.append((path.name, job_id))
                    with self.subTest(workflow=path.name, job=job_id):
                        self.assertEqual(setups({'steps': steps[:index]}), [])
                        self.assertEqual(job.get('runs-on'), RUNNER)
        for job in (('create-release.yml', 'python-versions'), ('unit-tests.yml', 'python-versions'),
                    ('unit-tests.yml', 'coverage')):
            self.assertIn(job, found)


class MatrixExpansionTest(unittest.TestCase):
    """:func:`expand` expands a matrix as GitHub's *Running variations of jobs in a workflow* documents it."""

    def test_include_merges_into_the_original_combinations_only(self):
        """GitHub's example: ``pink`` overwrites the ``green`` an earlier entry added on both ``cat`` combinations,
        and each ``banana`` entry, matching no original combination, is one of its own."""
        self.assertEqual(expand({'fruit': ['apple', 'pear'], 'animal': ['cat', 'dog'], 'include': [
            {'color': 'green'}, {'color': 'pink', 'animal': 'cat'}, {'fruit': 'apple', 'shape': 'circle'},
            {'fruit': 'banana'}, {'fruit': 'banana', 'animal': 'cat'},
        ]}), [
            {'fruit': 'apple', 'animal': 'cat', 'color': 'pink', 'shape': 'circle'},
            {'fruit': 'apple', 'animal': 'dog', 'color': 'green', 'shape': 'circle'},
            {'fruit': 'pear', 'animal': 'cat', 'color': 'pink'},
            {'fruit': 'pear', 'animal': 'dog', 'color': 'green'},
            {'fruit': 'banana'},
            {'fruit': 'banana', 'animal': 'cat'},
        ])

    def test_include_never_merges_into_an_added_combination(self):
        """An entry matching only a combination an earlier entry added is one of its own, though the added one
        lacks its key."""
        found = expand({'fruit': ['apple'], 'include': [{'fruit': 'banana'}, {'fruit': 'banana', 'animal': 'cat'}]})
        self.assertEqual(found, [{'fruit': 'apple'}, {'fruit': 'banana'}, {'fruit': 'banana', 'animal': 'cat'}])

    def test_exclude_drops_each_combination_it_matches_in_part(self):
        """GitHub's example: twelve combinations, less the one matching the whole first entry and the two matching
        the second in part, run nine jobs."""
        found = expand({'os': ['macos-latest', 'windows-latest'], 'version': [12, 14, 16],
                        'environment': ['staging', 'production'], 'exclude': [
                            {'os': 'macos-latest', 'version': 12, 'environment': 'production'},
                            {'os': 'windows-latest', 'version': 16}]})
        self.assertEqual(len(found), 9)
        for gone in ({'os': 'macos-latest', 'version': '12', 'environment': 'production'},
                     {'os': 'windows-latest', 'version': '16', 'environment': 'staging'},
                     {'os': 'windows-latest', 'version': '16', 'environment': 'production'}):
            self.assertNotIn(gone, found)

    def test_an_include_value_matches_an_axis_value_of_another_type(self):
        """GitHub's example: ``node: 16`` in an entry matches the ``16`` axis value, and the combination reads it
        as the string the axis holds."""
        self.assertEqual(expand({'os': ['windows-latest', 'ubuntu-latest'], 'node': [14, 16], 'include': [
            {'os': 'windows-latest', 'node': 16, 'npm': 6}]}), [
            {'os': 'windows-latest', 'node': '14'}, {'os': 'windows-latest', 'node': '16', 'npm': 6},
            {'os': 'ubuntu-latest', 'node': '14'}, {'os': 'ubuntu-latest', 'node': '16'}])

    def test_a_matrix_of_include_alone_runs_each_entry(self):
        """With no axis there is no original combination, so no entry merges into another."""
        self.assertEqual(expand({'include': [{'site': 'production'}, {'datacenter': 'site-b'}]}),
                         [{'site': 'production'}, {'datacenter': 'site-b'}])


@needs_tree
class FromTheFileTest(unittest.TestCase):
    """Each matrix, and each setup-python of every workflow, reads the tier file, the KTLO legs included."""

    def setUp(self):
        self.pv = load('python_versions')
        self.data = self.pv.load()
        self.supported = self.pv.tier(self.data, 'cpython', 'supported')
        self.pypy = self.pv.tier(self.data, 'pypy', 'supported')
        self.cpython = list(self.data['versions']['cpython'])
        self.latest = self.data['latest']

    def test_unit_tests_runs_cpython_then_pypy_with_coverage_on_latest(self):
        found = expand(matrix('unit-tests.yml', 'test'))
        self.assertEqual([leg['python-version'] for leg in found], self.supported + self.pypy)
        self.assertEqual([leg['python-version'] for leg in found if leg.get('coverage')], [self.latest])
        self.assertEqual([leg for leg in found if 'ktlo' in leg], [])

    def test_a_test_only_pull_request_runs_the_latest_leg_alone(self):
        self.assertEqual(expand(matrix('unit-tests.yml', 'test', light=True)),
                         [{'python-version': self.latest, 'coverage': True}])

    def test_the_ktlo_job_runs_each_ktlo_version_where_the_file_places_it(self):
        """CPython's then PyPy's, each on its ``runner`` as ``os`` or in its ``container``."""
        self.assertEqual(expand(matrix('unit-tests.yml', 'test-ktlo')),
                         ktlo_legs(self.data, 'cpython') + ktlo_legs(self.data, 'pypy'))

    def test_the_release_installs_its_wheel_on_each_ktlo_leg(self):
        """Create Release's ``pypi-ktlo`` runs on each KTLO leg, as unit-tests.yml's ``test-ktlo`` does (#225)."""
        self.assertEqual(expand(matrix('create-release.yml', 'pypi-ktlo')),
                         ktlo_legs(self.data, 'cpython') + ktlo_legs(self.data, 'pypy'))

    def test_the_compat_legs_are_cpythons_versions(self):
        """The supported ones by their plain names, the rulesets' required contexts, then the KTLO ones."""
        job = _workflows.load('python-compatibility.yml')['jobs']['compatibility']
        found = expand(matrix('python-compatibility.yml', 'compatibility'))
        self.assertEqual(found, [{'python-version': version} for version in self.supported]
                         + ktlo_legs(self.data, 'cpython'))
        self.assertEqual(sorted((leg['python-version'] for leg in found), key=self.pv.key), self.cpython)
        self.assertEqual(job['name'], "Compat Python ${{ matrix.python-version }}${{ matrix.ktlo && ' (KTLO)' || '' }}")

    def test_a_light_pull_request_runs_the_supported_compat_legs_alone(self):
        """A docs-only or test-only pull request still runs each required context, and no KTLO leg."""
        self.assertEqual(expand(matrix('python-compatibility.yml', 'compatibility', light=True)),
                         [{'python-version': version} for version in self.supported])

    def test_the_conda_package_is_installed_on_each_supported_cpython(self):
        """The one noarch package (#132), installed on linux-64, linux-aarch64, osx-64, osx-arm64 and win-64 for
        each supported CPython (#138), by Create Release and its dry run alike."""
        for name in ('create-release.yml', 'conda-dry-run.yml'):
            conda = matrix(name, 'conda-test')
            with self.subTest(workflow=name):
                self.assertEqual(conda['python-version'], self.supported)
                self.assertEqual(conda['os'], ['ubuntu-latest', 'ubuntu-24.04-arm', 'macos-26-intel', 'macos-latest',
                                               'windows-latest'])
                self.assertEqual(sorted((leg['os'], leg['python-version']) for leg in expand(conda)),
                                 sorted((runner, version) for runner in conda['os'] for version in self.supported))

    def test_every_setup_python_reads_the_matrix_or_latest(self):
        """In every workflow, as the reader's docstring says."""
        found = []
        for path in sorted(_workflows.WORKFLOWS.glob('*.yml')):
            for job_id, job in _workflows.load(path)['jobs'].items():
                for step in setups(job):
                    found.append((path.name, job_id))
                    text = str(step.get('with', {}).get('python-version', ''))
                    with self.subTest(workflow=path.name, job=job_id):
                        if text == '${{ matrix.python-version }}':
                            self.assertIn('matrix', job['strategy'])
                        else:
                            self.assertEqual(resolve(path.name, job_id, text), self.latest)
        for job in (('unit-tests.yml', 'test'), ('unit-tests.yml', 'test-ktlo'),
                    ('python-compatibility.yml', 'compatibility'), ('create-release.yml', 'pypi')):
            self.assertIn(job, found)

    def test_the_classifiers_name_each_supported_cpython_version(self):
        """The supported tier alone, as lorem claims no KTLO version (#226)."""
        import tomllib  # pylint: disable=import-outside-toplevel
        with open(os.path.join(ROOT, 'pyproject.toml'), 'rb') as file:
            project = tomllib.load(file)['project']
        found = [text.rpartition(' :: ')[2] for text in project['classifiers']
                 if re.fullmatch(r'Programming Language :: Python :: \d+\.\d+', text)]
        self.assertEqual(found, self.supported)


@needs_tree
class VersionsJobTest(unittest.TestCase):
    """Each ``python-versions`` job reads the tier file alone, and writes nothing."""

    WORKFLOWS = ('unit-tests.yml', 'python-compatibility.yml', 'create-release.yml', 'conda-dry-run.yml')

    def test_each_reads_the_three_files_it_needs(self):
        """Each runs on every path but Create Release's, whose ``if:`` skips a ``workflow_run`` of Unit Tests that
        releases nothing, and every job with it."""
        for name in self.WORKFLOWS:
            spec = _workflows.load(name)
            job = spec['jobs']['python-versions']
            with self.subTest(workflow=name):
                self.assertEqual(job['name'], 'Read the Python versions')
                if name == 'create-release.yml':
                    self.assertTrue(job['if'].startswith("${{ github.event_name != 'workflow_run' || ("), job['if'])
                else:
                    self.assertNotIn('if', job)
                self.assertNotIn('needs', job)
                permissions = job.get('permissions', spec.get('permissions'))
                self.assertEqual(permissions, {'contents': 'read'})
                # The checkout, its second attempt and the read.
                first, _, read_step = job['steps']
                self.assertTrue(_workflows.pinned(first['uses'], 'actions/checkout'))
                self.assertEqual(first['with']['sparse-checkout'].split(),
                                 ['.github/python-versions.toml', 'util/_actions.py', 'util/python_versions.py'])
                self.assertIs(first['with']['sparse-checkout-cone-mode'], False)
                self.assertEqual(read_step['run'].strip(), SCRIPT_STEP)
                for output, text in job['outputs'].items():
                    self.assertEqual(text, '${{ steps.%s.outputs.%s }}' % (read_step['id'], output))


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
@needs_yaml
class UpdaterTest(unittest.TestCase):
    """util/update_python_versions.py, on a copy of the tree and the sources above."""

    def setUp(self):
        self.up = load('update_python_versions')
        self.tmp = tempfile.mkdtemp(prefix='lorem-tiers-')
        self.addCleanup(shutil.rmtree, self.tmp)
        # The runner's checkout, which has LF line ends whatever this one has.
        writable_copy(os.path.join(ROOT, '.github'), os.path.join(self.tmp, '.github'), copy_function=copy_checked_out)
        for path in (SECURITY, PROCESS):
            os.makedirs(os.path.dirname(os.path.join(self.tmp, path)), exist_ok=True)
            copy_checked_out(os.path.join(ROOT, path), os.path.join(self.tmp, path))
        # The classifiers name the supported tier alone (#226).
        classifiers = ''.join('    "Programming Language :: Python :: {}",\n'.format(version)
                              for version in SUPPORTED['cpython'])
        with open(os.path.join(self.tmp, 'pyproject.toml'), 'w', encoding='utf-8', newline='') as file:
            file.write('[project]\nclassifiers = [\n' + classifiers + ']\n')
        self.root = self.up.pathlib.Path(self.tmp)

    def test_required_contexts(self):
        workflows = self.up.load_workflows(self.root)
        values = self.up.pv.outputs(self.up.pv.load(self.root / self.up.TIER_FILE))
        self.assertEqual(self.up.required_contexts(workflows, values), REQUIRED)
        names = self.up.leg_names(workflows, values)
        self.assertEqual(names[('python-compatibility.yml', 'compatibility')]['3.11'], 'Compat Python 3.11')
        self.assertEqual(names[('unit-tests.yml', 'test')]['pypy3.11'], 'Python pypy3.11 (KTLO)')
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
        # A KTLO version keeps no classifier.
        self.assertEqual(texts['pyproject.toml'], read(self.tmp, 'pyproject.toml').replace(
            '    "Programming Language :: Python :: 3.11",\n', ''))
        self.assertEqual(texts[SECURITY], read(ROOT, SECURITY).replace(
            'CPython 3.11 through 3.15', 'CPython 3.12 through 3.15').replace(
            'CPython 3.7 through 3.10', 'CPython 3.7 through 3.11'))
        self.assertEqual(texts[PROCESS], read(ROOT, PROCESS).replace(
            'CPython 3.11 to 3.15', 'CPython 3.12 to 3.15').replace(
            'CPython 3.7 to 3.10', 'CPython 3.7 to 3.11'))
        self.assertEqual([note for note in plan['notes'] if note['kind'] == 'manual'], [])
        self.assertEqual(plan['title'], 'ci(python): 3.11 moves to KTLO (#137)')

    def test_retired_image_leaves_ci(self):
        """A KTLO CPython, here 3.11 made one, whose builds leave every hosted image leaves CI (#185)."""
        path = self.root / self.up.TIER_FILE
        path.write_text(path.read_text(encoding='utf-8').replace(
            '"3.11" = { tier = "supported" }', '"3.11" = { tier = "ktlo" }'), encoding='utf-8')
        found = sources()
        found['release-cycle']['3.11'] = {'status': 'end-of-life'}
        found['manifest'] = [entry for entry in found['manifest'] if not entry['version'].startswith('3.11.')]
        plan, texts = self.up.compute_plan(self.root, found)
        self.assertEqual([(change['version'], change['after']) for change in plan['changes']], [('3.11', None)])
        self.assertNotIn('"3.11"', texts[self.up.TIER_FILE])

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
        for facts in (dict(self.facts, supported=['3.11', '3.13']), dict(self.facts, ktlo=['3.9', '3.11']),
                      dict(self.facts, **{'ktlo': [], 'pypy-ktlo': []})):
            with self.subTest(facts=facts):
                self.assertEqual(self.up.apply_claims(text, [claim], facts), (text, [unstated]))
        span = 'CPython ' + self.up.stretch(self.facts['supported'], ' through ')
        wrapped = text.replace(span, span.replace(' through ', ' through\n'))
        self.assertNotEqual(wrapped, text)
        self.assertEqual(self.up.apply_claims(wrapped, [claim], moved),
                         (wrapped, ['`{}` group 1 spans a line break'.format(claim.pattern)]))

    def test_the_ktlo_tier_is_named_by_each_implementation_it_holds(self):
        """An end-of-life version at or above the floor stays KTLO (#185), so either implementation may hold none."""
        values = self.up.implementations(' to ')
        for ktlo, pypy, named in ((['3.11'], ['pypy3.11'], 'CPython 3.11 and PyPy 3.11'),
                                  ([], ['pypy3.11'], 'PyPy 3.11'), (['3.11', '3.12'], [], 'CPython 3.11 to 3.12'),
                                  ([], [], None)):
            with self.subTest(ktlo=ktlo, pypy=pypy):
                self.assertEqual(values(dict(self.facts, **{'ktlo': ktlo, 'pypy-ktlo': pypy})),
                                 None if named is None else (named,))

    def test_a_tier_is_named_by_its_ends(self):
        for tier, named in ((['pypy3.12'], '3.12'), (['pypy3.12', 'pypy3.13'], '3.12 to 3.13'),
                            (SUPPORTED['cpython'], '3.11 to 3.15'), (['3.11', '3.13'], None), ([], None)):
            with self.subTest(tier=tier):
                self.assertEqual(self.up.stretch(tier, ' to '), named)


class FloorTest(unittest.TestCase):
    """The docs index names the ``requires-python`` floor, once, which the updater does not regenerate."""

    def test_the_docs_index_names_the_floor(self):
        index = os.path.join(ROOT, 'docs', 'source', 'index.rst')
        if not os.path.isfile(index):
            self.skipTest('docs/source/index.rst is not shipped in the source distribution')
        with open(os.path.join(ROOT, 'pyproject.toml'), encoding='utf-8') as file:
            requires = re.search(r'(?m)^requires-python = "([^"]*)"$', file.read()).group(1)
        floors = [clause.strip()[2:].strip() for clause in requires.split(',') if clause.strip().startswith('>=')]
        self.assertEqual(len(floors), 1, requires)
        with open(index, encoding='utf-8') as file:
            self.assertEqual(FLOOR_SENTENCE.findall(file.read()), floors,
                             "docs/source/index.rst states a floor other than requires-python's")


if __name__ == '__main__':
    unittest.main()
