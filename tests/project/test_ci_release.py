# -*- coding: utf-8 -*-
"""Create Release (#138): :file:`.github/workflows/create-release.yml` publishes nothing ungated, unapproved or off
its commit, and the release credentials reach only the jobs naming their environment.

* :class:`TestTheGates`: every publisher needs the release test gate, the conda dry run and ``github``, whose
  approval in ``github-release`` is the only one, through jobs whose ``if:`` calls no status-check function, so
  GitHub's implicit ``success()`` holds each until all three have succeeded, and ``github`` asks for its approval
  only once the gate and the dry run have (#203). A ``.devN`` version, the release App's push of the tag
  ``github`` created, and a ``workflow_run`` whose version is tagged already skip the gate, the dry run and
  ``github``, and so every job after them but ``release_status``.
* :class:`TestTheWorkflowRun`: a ``workflow_run`` of Unit Tests goes ahead only for a green push run of ``main``
  that tested ``github.sha``; any other skips every job, ``release_status`` included.
* :class:`TestOneCommit`: every checkout takes ``github.sha``, and each publisher checks that the tags it publishes
  under name it before it publishes; on a dispatch or a ``workflow_run``, ``github`` creates a missing tag at the
  run's commit.
* :class:`TestWhatItShips`: one ``py3-none-any`` wheel and the source distribution, built once on ``latest``, and
  one ``noarch`` conda package, built once, installed on each platform before ``conda`` uploads it.
* :class:`TestRetired`: no step pushes a branch, force-pushes or deletes a tag or a release, and nothing reads the
  ``LOREM`` personal token, imports ``pkg_resources`` or uses a retired action, or any owner's push or changelog
  action.
* :class:`TestHardening`: commit pins, token scopes, caps, no ``run:`` splicing an expression, and one run per tag
  or on ``main``, never cancelled.
* :class:`TestTheSteps` runs the inline steps under ``bash`` on scratch trees, and checks that each script step
  names a command its script takes.
* :class:`TestReleaseNotes`: :file:`.github/release.yml`'s categories, and the notes' base, the newest final release
  below the version (#241).
* :class:`TestSecretEnvironments`: over every workflow, a secret stored in an environment is read only by a job
  naming it, ``github-release`` is named by Create Release's ``github`` alone, and no reusable workflow holds a
  write scope.

The helpers below read a workflow's expressions in GitHub's subset that the ``if:`` and ``concurrency`` keys use,
and find a job's reads of a secret or the run's token; :mod:`tests.project.test_ci_conda_dry_run` uses them too.
Every test reads :file:`.github/` with PyYAML, which the test legs do not install and the source distribution does
not ship, so each skips there.

"""

#: Test tier (#172): reads Create Release and runs its steps' scripts, which run on one interpreter.
__tier__ = 'LATEST'

import copy
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

from tests._bash import bash_argv

try:
    import yaml
except ImportError:  # the test legs install nothing
    yaml = None

try:
    import packaging.version  # noqa: F401  # pylint: disable=unused-import
except ImportError:  # the test legs install nothing
    PACKAGING = False
else:
    PACKAGING = True

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WORKFLOWS = os.path.join(ROOT, '.github', 'workflows')
NAME = 'create-release.yml'
BASH = shutil.which('bash')

###############################################################################
# Reading the workflows
###############################################################################


def tree():
    """Skip the caller where :file:`.github/` is not shipped, or PyYAML is not installed."""
    if not os.path.isdir(WORKFLOWS):
        raise unittest.SkipTest('.github/ is not shipped in the source distribution')
    if yaml is None:
        raise unittest.SkipTest('reading the workflows needs PyYAML')


def text(name):
    with open(os.path.join(WORKFLOWS, name), encoding='utf-8') as file:
        return file.read()


def loads(source):
    """``source`` parsed, the top-level ``on`` key, which YAML 1.1 reads as :data:`True`, spelt ``'on'``."""
    spec = yaml.safe_load(source)
    return {('on' if key is True else key): value for key, value in spec.items()}


def load(name):
    """The workflow ``name`` under :data:`WORKFLOWS`, parsed afresh, so a caller may change it."""
    tree()
    return loads(text(name))


def names():
    """Every workflow file, sorted."""
    tree()
    return sorted(name for name in os.listdir(WORKFLOWS) if name.endswith('.yml'))


def needs(job):
    value = job.get('needs', [])
    return [value] if isinstance(value, str) else list(value)


def closure(spec, name):
    """Every job ``name`` needs, directly or through another, in ``spec``, a workflow's ``jobs``."""
    found, todo = set(), needs(spec[name])
    while todo:
        job = todo.pop()
        if job not in found:
            found.add(job)
            todo.extend(needs(spec[job]))
    return found


#: A ``uses:`` line pinned to a commit with its version comment, read from the raw text.
PINNED = re.compile(r'(?m)^\s*(?:- )?uses: (?P<action>[\w.-]+/[\w.-]+(?:/[^@\s]+)?)'
                    r'@(?P<sha>[0-9a-f]{40}) # (?P<version>v\d[\w.-]*)\s*$')


def pinned(uses, action):
    """Whether ``uses``, a parsed step's ``uses``, is ``action`` pinned to a full commit sha."""
    return re.fullmatch(re.escape(action) + r'@[0-9a-f]{40}', str(uses)) is not None


#: A read of a secret or of the run's token: ``secrets`` by name, by index or whole, as ``secrets.X``,
#: ``secrets['X']``, ``toJSON(secrets)`` or a job's ``secrets:``; the token by name or by index; and ``github``
#: whole, as ``toJSON(github)``, ``github.*``, by a key that is no literal, which may be the token, or bare anywhere
#: in a ``${{ }}`` expression but its strings, since ``||`` and ``&&`` return an operand. In any case, as the runner
#: looks up a context and its keys.
READ = re.compile(r"(?P<secrets>\bsecrets\b)(?:\s*\.\s*(?P<name>\w+)|\s*\[\s*'(?P<index>\w+)'\s*\])?|"
                  r'(?P<token>\bgithub\W+token\b)|[(,]\s*github\s*[,)]|'
                  r"\$\{\{(?=(?:[^'}]|\}(?!\})|'[^']*')*?(?<![\w.-])github(?![\w-])(?!\s*[.\[]))|"
                  r"\bgithub\s*\.\s*\*|\bgithub\s*\[(?!\s*'[^']*'\s*\])", re.IGNORECASE)
#: Each form of :data:`READ`, as a positive control feeds it to a scan: where it goes, ``workflow``, ``job`` or
#: ``step`` for that key's ``env:``, its value, and what :func:`reads` names it.
FORMS = (
    ('workflow', '${{ secrets.LEAKED }}', 'secrets.LEAKED'),
    ('job', '${{ secrets.LEAKED }}', 'secrets.LEAKED'),
    ('step', "${{ secrets['LEAKED'] }}", 'secrets.LEAKED'),
    ('step', '${{ SECRETS.leaked }}', 'secrets.LEAKED'),
    ('step', '${{ toJSON(secrets) }}', 'secrets'),
    ('step', '${{ toJSON(SECRETS) }}', 'secrets'),
    ('step', '${{ secrets[matrix.key] }}', 'secrets'),
    ('step', "${{ github['token'] }}", 'github.token'),
    ('step', '${{ GITHUB.TOKEN }}', 'github.token'),
    ('step', '${{ toJSON(github) }}', 'github'),
    ('step', '${{ github[matrix.key] }}', 'github'),
    ('step', '${{ join(github.*) }}', 'github'),
    ('step', '${{ toJSON(false || github) }}', 'github'),
    ('step', '${{ toJSON(github || false) }}', 'github'),
    ('step', "${{ github || '' }}", 'github'),
)


def strings(value):
    """Each string of ``value``, a parsed workflow or a part of one: each key and each value, at any depth.

    An ``if:`` holding no ``${{`` comes wrapped in ``${{ }}``, as GitHub evaluates a job's or a step's ``if:`` as an
    expression without one.

    """
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from strings(key)
            if key == 'if' and isinstance(item, str) and '${{' not in item:
                item = '${{ ' + item + ' }}'
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


def reads(value):
    """Each :data:`READ` in ``value``: ``secrets.<NAME>`` upper-cased, ``github.token``, or a context's name alone."""
    found = set()
    for string in strings(value):
        for match in READ.finditer(string):
            if match.group('secrets'):
                name = match.group('name') or match.group('index')
                found.add('secrets.' + name.upper() if name else 'secrets')
            else:
                found.add('github.token' if match.group('token') else 'github')
    return found


def job_reads(spec, job_id):
    """What job ``job_id`` of ``spec``, a parsed workflow, :func:`reads`, the workflow's own keys included."""
    return reads({key: value for key, value in spec.items() if key != 'jobs'}) | reads(spec['jobs'][job_id])


class UnsupportedExpression(Exception):
    """An expression outside the subset :func:`parse` reads: a condition left unread is one left unchecked."""


class Null(object):
    """Actions' ``null``, which an unset context property reads as."""

    def __repr__(self):
        return 'null'


#: Actions' ``null``, compared by identity.
NULL = Null()
#: The key of a context holding the status functions' answers, which no path can name.
STATUS = 'status()'
TOKEN = re.compile(r"(?P<space>\s+)|(?P<op>&&|\|\||==|!=|\(|\)|,|!)|(?P<string>'(?:[^']|'')*')|(?P<number>\d+)"
                   r'|(?P<name>[A-Za-z_][A-Za-z0-9_.-]*)')
#: Each function read, lower-cased as Actions matches it, with its argument count.
FUNCTIONS = {'always': 0, 'cancelled': 0, 'success': 0, 'failure': 0, 'startswith': 2, 'contains': 2,
             'fromjson': 1}


class Parser(object):
    """Expression tokens into a tuple tree, binding ``!`` tightest, then ``==`` and ``!=``, ``&&`` and ``||``."""

    def __init__(self, tokens):
        self.tokens = tokens
        self.index = 0

    def accept(self, value):
        if self.index < len(self.tokens) and self.tokens[self.index][1] == value:
            self.index += 1
            return True
        return False

    def expect(self, value):
        if not self.accept(value):
            raise UnsupportedExpression('expected {!r} at token {}'.format(value, self.index))

    def disjunction(self):
        node = self.conjunction()
        while self.accept('||'):
            node = ('or', node, self.conjunction())
        return node

    def conjunction(self):
        node = self.comparison()
        while self.accept('&&'):
            node = ('and', node, self.comparison())
        return node

    def comparison(self):
        node = self.unary()
        for operator, kind in (('==', 'eq'), ('!=', 'ne')):
            if self.accept(operator):
                return kind, node, self.unary()
        return node

    def unary(self):
        if self.accept('!'):
            return 'not', self.unary()
        if self.index == len(self.tokens):
            raise UnsupportedExpression('the expression ends where a term was expected')
        kind, value = self.tokens[self.index]
        self.index += 1
        if kind == 'op' and value == '(':
            node = self.disjunction()
            self.expect(')')
            return node
        if kind == 'string':
            return 'lit', value[1:-1].replace("''", "'")
        if kind == 'number':
            return 'lit', int(value)
        if kind != 'name':
            raise UnsupportedExpression('unexpected {!r} where a term was expected'.format(value))
        name = value.lower()
        if name in ('true', 'false', 'null'):
            return 'lit', NULL if name == 'null' else name == 'true'
        if not self.accept('('):
            return 'path', value
        arguments = []
        if not self.accept(')'):
            arguments.append(self.disjunction())
            while self.accept(','):
                arguments.append(self.disjunction())
            self.expect(')')
        if FUNCTIONS.get(name) != len(arguments):
            raise UnsupportedExpression('{}() with {} argument(s) is outside the subset'.format(value, len(arguments)))
        return 'call', name, arguments


def parse(condition):
    """``condition``, one ``${{ }}`` or a bare ``if:``, as a tree :func:`value` walks."""
    body = condition.strip()
    if body.startswith('${{') and body.endswith('}}'):
        body = body[3:-2]
    if '${{' in body or '}}' in body:
        raise UnsupportedExpression('{!r} is not one whole expression'.format(condition))
    tokens, pos = [], 0
    while pos < len(body):
        match = TOKEN.match(body, pos)
        if match is None:
            raise UnsupportedExpression('cannot read {!r}'.format(body[pos:]))
        if match.lastgroup != 'space':
            tokens.append((match.lastgroup, match.group()))
        pos = match.end()
    parser = Parser(tokens)
    node = parser.disjunction()
    if parser.index != len(tokens):
        raise UnsupportedExpression('{!r} is left over in {!r}'.format(tokens[parser.index][1], condition))
    return node


def truthy(found):
    """Actions' truthiness: ``false``, ``''``, ``0`` and ``null`` are false."""
    if found is NULL or isinstance(found, bool):
        return found is True
    if isinstance(found, (str, int, float)):
        return found not in ('', 0)
    return True


def as_string(found):
    if found is NULL:
        return ''
    return str(found).lower() if isinstance(found, bool) else str(found)


def as_number(found):
    if found is NULL or isinstance(found, bool):
        return float(found is True)
    if isinstance(found, str):
        try:
            return float(found.strip() or 0)
        except ValueError:
            return float('nan')
    return float(found) if isinstance(found, (int, float)) else float('nan')


def equal(left, right):
    """``left == right`` as Actions compares: strings without case, other types mixed as numbers."""
    if isinstance(left, str) and isinstance(right, str):
        return left.lower() == right.lower()
    if isinstance(left, bool) and isinstance(right, bool) or left is NULL and right is NULL:
        return left is right
    return as_number(left) == as_number(right)


def lookup(path, context):
    """The value at ``path`` in ``context``, :data:`NULL` where unset; a root ``context`` lacks raises."""
    parts = path.split('.')
    if parts[0] not in context:
        raise UnsupportedExpression('{} reads the context {}, which is not modelled'.format(path, parts[0]))
    node = context
    for part in parts:
        if not isinstance(node, dict) or part not in node:
            return NULL
        node = node[part]
    return node


def value(node, context):
    """The value of ``node``, not its truthiness: ``&&`` and ``||`` return an operand."""
    kind = node[0]
    if kind == 'lit':
        return node[1]
    if kind == 'path':
        return lookup(node[1], context)
    if kind == 'not':
        return not truthy(value(node[1], context))
    if kind in ('and', 'or'):
        left = value(node[1], context)
        return value(node[2], context) if truthy(left) is (kind == 'and') else left
    if kind in ('eq', 'ne'):
        return equal(value(node[1], context), value(node[2], context)) is (kind == 'eq')
    name, arguments = node[1], node[2]
    if name == 'always':
        return True
    if name in ('cancelled', 'success', 'failure'):
        status = context.get(STATUS) or {}
        if name not in status:
            raise UnsupportedExpression('the context holds no answer for {}()'.format(name))
        return bool(status[name])
    values = [value(argument, context) for argument in arguments]
    if name == 'fromjson':
        return json.loads(as_string(values[0]))
    if name == 'startswith':
        return as_string(values[0]).lower().startswith(as_string(values[1]).lower())
    haystack, needle = values
    if isinstance(haystack, list):
        return any(equal(item, needle) for item in haystack)
    return as_string(needle).lower() in as_string(haystack).lower()


def holds(condition, context):
    """Whether ``condition``, an ``if:`` value, holds in ``context``."""
    return truthy(value(parse(condition), context))


###############################################################################
# Create Release
###############################################################################

#: Each publishing job, and the environment holding its credential.
PUBLISHERS = {'github': 'github-release', 'tag': 'conda-tag', 'pypi': 'pypi', 'conda': 'anaconda'}
VERSION = '${{ needs.version_check.outputs.LOREM_VERSION }}'
#: The tags each job's "Check the release tags name this run's commit" step checks.
CHECKED = {
    'version_check': 'v${{ steps.get_version.outputs.LOREM_VERSION }}',
    'github': 'v' + VERSION,
    'pypi': 'v' + VERSION,
    'conda-build': 'v{0} conda-{0}+0'.format(VERSION),
    'conda': 'v{0} conda-{0}+0'.format(VERSION),
}
CHECK_STEP = "Check the release tags name this run's commit"
#: What the checks before ``github`` creates the tag also pass: the event, by which a dispatch's or a
#: ``workflow_run``'s tag need not exist yet, and the ref, by which a dispatch off ``main`` is refused.
UNTAGGED = {'LOREM_EVENT_NAME': '${{ github.event_name }}', 'LOREM_REF': '${{ github.ref }}'}
#: What ``version_check``'s check alone also passes, by which a ``workflow_run``'s tag at any commit outputs
#: ``LOREM_TAG_EXISTS``.
SKIP_TAGGED = {'LOREM_SKIP_TAGGED': 'true'}
CREATED_STEP = "Check the created tag names this run's commit"
#: ``github``'s step whose output is the base of the generated notes (#241).
PREVIOUS_STEP = 'Find the previous final release'
TARGET = "${{ (github.event_name == 'workflow_dispatch' || github.event_name == 'workflow_run') && github.sha || '' }}"
UNTAGGED_EVENTS = "${{ github.event_name == 'workflow_dispatch' || github.event_name == 'workflow_run' }}"
#: Each job's ``needs``: what it reads, and for a publisher the gate and the approval, which waits for the conda dry
#: run too. ``conda-build`` and ``conda`` check the ``conda-<version>+0`` that ``tag`` pushes; ``conda`` publishes
#: the package ``conda-build`` built once every ``conda-test`` leg installed it; ``pypi-ktlo`` installs the wheel
#: ``pypi`` built, and no job needs it.
NEEDS = {
    'python-versions': set(),
    'version_check': {'python-versions'},
    'unit-tests': {'version_check'},
    'conda-dry-run': {'version_check'},
    'github': {'conda-dry-run', 'unit-tests', 'version_check'},
    'tag': {'github', 'unit-tests', 'version_check'},
    'pypi': {'github', 'python-versions', 'unit-tests', 'version_check'},
    'pypi-ktlo': {'pypi', 'python-versions', 'version_check'},
    'conda-build': {'github', 'python-versions', 'tag', 'unit-tests', 'version_check'},
    'conda-test': {'conda-build', 'python-versions', 'version_check'},
    'conda': {'conda-build', 'conda-test', 'github', 'tag', 'unit-tests', 'version_check'},
    'release_status': {'version_check', 'unit-tests', 'conda-dry-run', 'github', 'tag', 'pypi', 'conda-build',
                       'conda-test', 'conda'},
}
REPORTED = ('version_check', 'unit-tests', 'conda-dry-run') + tuple(PUBLISHERS) + ('conda-build', 'conda-test')
#: The KTLO jobs (#225), which continue on error, as each of their steps does, and which no job needs.
KTLO_JOBS = ('pypi-ktlo',)
#: The jobs sharing the gate's ``if:``: the gate, the conda dry run and ``github``.
GATED_JOBS = ('unit-tests', 'conda-dry-run', 'github')
GATE_IF = ("${{ needs.version_check.outputs.LOREM_DEV_RELEASE != 'true' && "
           "!(github.event_name == 'push' && github.actor_id == vars.RELEASE_APP_BOT_ID) && "
           "(github.event_name != 'workflow_run' || needs.version_check.outputs.LOREM_TAG_EXISTS == 'false') }}")
GO_AHEAD = ("github.event_name != 'workflow_run' || (github.event.workflow_run.conclusion == 'success' && "
            "github.event.workflow_run.event == 'push' && github.event.workflow_run.head_branch == 'main' && "
            "github.event.workflow_run.head_sha == github.sha)")
VERIFIED = {'conclusion': 'success', 'event': 'push', 'head_branch': 'main', 'head_sha': 'f' * 40}
CONCLUSIONS = ('failure', 'cancelled', 'skipped', 'timed_out', 'neutral', 'action_required', 'stale',
               'startup_failure')
BOT_ID, HUMAN_ID = '2000002', '1000001'
STATUS_CHECK = re.compile(r'\b(?:always|cancelled|failure|success)\s*\(')
PUBLISHING = re.compile(r'softprops/action-gh-release@|pypa/gh-action-pypi-publish@|anaconda/actions/upload-package@|'
                        r'util/release_upload\.py|util/release_tags\.py conda')
#: What each job reading a secret or the run's token reads: each publisher the secret its environment holds, and
#: each job uploading to the release the token.
READS = {'github': {'secrets.RELEASE_APP_PRIVATE_KEY', 'secrets.GITHUB_TOKEN'},
         'tag': {'secrets.LOREM_ACTIONS_DEPLOY_KEY'}, 'pypi': {'secrets.GITHUB_TOKEN'},
         'conda': {'secrets.ANACONDA_TOKEN', 'secrets.GITHUB_TOKEN'}}
#: The actions and inputs the pipeline retired (#138): the personal-token pushes, the tag deletion, and the
#: unpinned helpers around them.
RETIRED = ('ad-m/github-push-action', 'dev-drprasad/delete-tag-and-release', 'mukunku/tag-exists-action',
           'Bullrich/generate-release-changelog', 'ncipollo/release-action',
           'uibcdf/action-build-and-upload-conda-packages')


def jobs():
    return load(NAME)['jobs']


def context(event_name='push', ref='refs/tags/v1.0.0', actor_id=HUMAN_ID, bot_id=BOT_ID, dev='false',
            run_id='100', tag_exists='', run=None, cancelled=False):
    """A run's contexts; a ``workflow_run``'s Unit Tests run is :data:`VERIFIED` bar the fields ``run`` gives."""
    event = {}
    if event_name == 'workflow_run':
        event = {'workflow_run': dict(VERIFIED, **(run or {}))}
    return {'github': {'event_name': event_name, 'ref': ref, 'actor_id': actor_id, 'run_id': run_id,
                       'sha': 'f' * 40, 'event': event},
            'vars': {'RELEASE_APP_BOT_ID': bot_id},
            'needs': {'version_check': {'outputs': {'LOREM_DEV_RELEASE': dev, 'LOREM_TAG_EXISTS': tag_exists}}},
            STATUS: {'cancelled': cancelled}}


def evaluate(expression, **contexts):
    """The value of ``expression``, one ``${{ }}`` whole, in :func:`context`."""
    return value(parse(expression), context(**contexts))


def step_text(step):
    return '{}\n{}'.format(step.get('uses', ''), step.get('run', ''))


def read(spec):
    """What each job of ``spec`` reads by :func:`job_reads`, where it reads any."""
    found = {}
    for job_id in spec['jobs']:
        job = job_reads(spec, job_id)
        if job:
            found[job_id] = job
    return found


def step(job, name):
    return next(found for found in job['steps'] if found.get('name') == name)


class TestTheGates(unittest.TestCase):

    def test_each_publisher_waits_for_the_gate_and_the_approval(self):
        spec = jobs()
        for name in PUBLISHERS:
            with self.subTest(job=name):
                path = {name} | closure(spec, name)
                self.assertLessEqual({'unit-tests', 'conda-dry-run', 'version_check', 'github'}, path)
                for job in path - {'python-versions'}:
                    self.assertIsNone(STATUS_CHECK.search(str(spec[job].get('if', ''))), job)

    def test_each_job_needs_what_it_reads(self):
        self.assertEqual({job_id: set(needs(job)) for job_id, job in jobs().items()}, NEEDS)

    def test_each_publisher_names_its_environment_and_no_other_job_one(self):
        named = {job_id: job['environment'] for job_id, job in jobs().items() if 'environment' in job}
        self.assertEqual(named, PUBLISHERS)

    def test_a_dev_release_skips_the_gate_and_github(self):
        spec = jobs()
        for name in GATED_JOBS:
            with self.subTest(job=name):
                self.assertEqual(spec[name]['if'], GATE_IF)
        for name in ('tag', 'pypi', 'conda-build', 'conda-test', 'conda'):
            with self.subTest(job=name):
                self.assertNotIn('if', spec[name])

    def test_the_apps_tag_push_skips_the_gate_and_github(self):
        """The App's token, unlike ``GITHUB_TOKEN``, starts a run with the tag ``github`` creates; only that push
        skips, and every run releases while ``vars.RELEASE_APP_BOT_ID`` is unset."""
        condition = jobs()['unit-tests']['if']
        main = {'event_name': 'workflow_dispatch', 'ref': 'refs/heads/main'}
        for contexts, expected in (({'actor_id': BOT_ID}, False), ({}, True),
                                   ({'actor_id': BOT_ID, 'bot_id': ''}, True),
                                   (dict(main, actor_id=BOT_ID), True), (main, True), ({'dev': 'true'}, False),
                                   (dict(main, dev='true'), False)):
            with self.subTest(**contexts):
                self.assertIs(holds(condition, context(**contexts)), expected)

    def test_a_workflow_run_tagged_already_skips_the_gate_and_github(self):
        """An unset output skips too, which ``release_status`` fails; a tag push and a dispatch never read it."""
        condition = jobs()['unit-tests']['if']
        main = {'event_name': 'workflow_run', 'ref': 'refs/heads/main'}
        for contexts, expected in ((dict(main, tag_exists='false'), True), (dict(main, tag_exists='true'), False),
                                   (dict(main, tag_exists=''), False),
                                   (dict(main, tag_exists='false', dev='true'), False),
                                   (dict(main, tag_exists='false', actor_id=BOT_ID), True),
                                   ({'tag_exists': 'true'}, True),
                                   ({'event_name': 'workflow_dispatch', 'ref': 'refs/heads/main', 'tag_exists': 'true'},
                                    True)):
            with self.subTest(**contexts):
                self.assertIs(holds(condition, context(**contexts)), expected)

    def test_the_gate_runs_the_full_suite_read_only(self):
        gate = jobs()['unit-tests']
        self.assertEqual(gate['uses'], './.github/workflows/unit-tests.yml')
        self.assertEqual(gate['with'], {'gate-only': True})
        self.assertEqual(gate['needs'], ['version_check'])
        self.assertEqual(gate['permissions'], {'contents': 'read'})
        self.assertNotIn('secrets', gate)

    def test_the_approval_waits_for_the_conda_dry_run(self):
        """#203: ``github`` needs Conda Dry Run, called as the gate calls Unit Tests, so the approval is requested
        only once the conda package built and installed on every platform."""
        spec = jobs()
        dry = spec['conda-dry-run']
        self.assertEqual(dry['uses'], './.github/workflows/conda-dry-run.yml')
        self.assertEqual({key: dry.get(key) for key in ('needs', 'if', 'permissions')},
                         {key: spec['unit-tests'][key] for key in ('needs', 'if', 'permissions')})
        self.assertFalse({'with', 'secrets', 'environment'} & set(dry))
        self.assertIn('conda-dry-run', needs(spec['github']))
        self.assertIn('workflow_call', load('conda-dry-run.yml')['on'])

    def test_each_secret_is_read_by_one_publisher(self):
        """By name, by index or whole, in a step, a job's other keys or the workflow's own."""
        self.assertEqual(read(load(NAME)), READS)

    def test_a_read_outside_a_step_or_not_by_name_is_caught(self):
        tree()
        for where, env, name in (('workflow', {'LEAK': '${{ secrets.ANACONDA_TOKEN }}'}, 'secrets.ANACONDA_TOKEN'),
                                 ('job', {'LEAK': '${{ secrets.ANACONDA_TOKEN }}'}, 'secrets.ANACONDA_TOKEN'),
                                 ('step', {'LEAK': "${{ secrets['ANACONDA_TOKEN'] }}"}, 'secrets.ANACONDA_TOKEN'),
                                 ('step', {'LEAK': "${{ github['token'] }}"}, 'github.token'),
                                 ('step', {'LEAK': '${{ toJSON(secrets) }}'}, 'secrets'),
                                 ('step', {'LEAK': '${{ toJSON(github) }}'}, 'github'),
                                 ('step', {'LEAK': '${{ secrets.anaconda_token }}'}, 'secrets.ANACONDA_TOKEN'),
                                 ('step', {'LEAK': '${{ github[matrix.key] }}'}, 'github'),
                                 ('step', {'LEAK': '${{ SECRETS.ANACONDA_TOKEN }}'}, 'secrets.ANACONDA_TOKEN'),
                                 ('step', {'LEAK': '${{ GITHUB.TOKEN }}'}, 'github.token'),
                                 ('step', {'LEAK': '${{ toJSON(SECRETS) }}'}, 'secrets'),
                                 ('step', {'LEAK': "${{ github[format('{0}', 'token')] }}"}, 'github'),
                                 ('step', {'LEAK': '${{ join(github.*) }}'}, 'github'),
                                 ('step', {'LEAK': '${{ secrets[matrix.key] }}'}, 'secrets')):
            with self.subTest(where=where, env=env):
                spec = load(NAME)
                job = spec['jobs']['pypi']
                target = {'workflow': spec, 'job': job, 'step': step(job, 'Build Package')}[where]
                target.setdefault('env', {}).update(env)
                leaked = spec['jobs'] if where == 'workflow' else ['pypi']
                expected = dict(READS)
                expected.update((job_id, READS.get(job_id, set()) | {name}) for job_id in leaked)
                self.assertEqual(read(spec), expected)
        spec = load(NAME)
        spec['jobs']['unit-tests']['secrets'] = 'inherit'
        self.assertEqual(read(spec), dict(READS, **{'unit-tests': {'secrets'}}))

    def test_the_status_report_reads_every_job(self):
        report = jobs()['release_status']
        self.assertEqual(report['if'], '${{ !cancelled() && (' + GO_AHEAD + ') }}')
        self.assertEqual(set(report['needs']), set(REPORTED))
        env = report['steps'][-1]['env']
        for job in REPORTED:
            with self.subTest(job=job):
                self.assertIn('${{ needs.%s.result }}' % job, env.values())
        expected = dict(UNTAGGED, LOREM_ACTOR_ID='${{ github.actor_id }}',
                        LOREM_RELEASE_APP_BOT_ID='${{ vars.RELEASE_APP_BOT_ID }}',
                        LOREM_TAG_EXISTS='${{ needs.version_check.outputs.LOREM_TAG_EXISTS }}')
        self.assertEqual({name: env.get(name) for name in expected}, expected)


class TestTheWorkflowRun(unittest.TestCase):
    """Unit Tests' completion starts Create Release, which goes ahead only for the commit a push of ``main``
    verified, while it is still ``main``'s tip."""

    def test_it_starts_on_unit_tests_completing(self):
        trigger = load(NAME)['on']['workflow_run']
        self.assertEqual(trigger, {'workflows': [load('unit-tests.yml')['name']], 'types': ['completed']})

    def test_only_a_green_push_of_mains_tip_goes_ahead(self):
        condition = jobs()['python-versions']['if']
        self.assertEqual(condition, '${{ ' + GO_AHEAD + ' }}')
        main = {'event_name': 'workflow_run', 'ref': 'refs/heads/main'}
        self.assertTrue(holds(condition, context(**main)))
        runs = [{'event': 'pull_request'}, {'head_branch': 'develop'}, {'head_sha': 'e' * 40}]
        runs += [{'conclusion': conclusion} for conclusion in CONCLUSIONS]
        for run in runs:
            with self.subTest(**run):
                self.assertFalse(holds(condition, context(run=run, **main)))
        for contexts in ({}, {'event_name': 'workflow_dispatch', 'ref': 'refs/heads/develop'}):
            with self.subTest(**contexts):
                self.assertTrue(holds(condition, context(**contexts)))

    def test_a_workflow_run_that_skips_skips_every_job(self):
        spec = jobs()
        for job_id in set(spec) - {'python-versions', 'release_status'}:
            with self.subTest(job=job_id):
                self.assertIn('python-versions', closure(spec, job_id))
                self.assertIsNone(STATUS_CHECK.search(str(spec[job_id].get('if', ''))), job_id)
        condition, report = spec['python-versions']['if'], spec['release_status']['if']
        main = {'event_name': 'workflow_run', 'ref': 'refs/heads/main'}
        for contexts in ({}, {'event_name': 'workflow_dispatch', 'ref': 'refs/heads/main'}, main,
                         dict(main, run={'event': 'pull_request'}), dict(main, run={'head_sha': 'e' * 40}),
                         dict(main, run={'conclusion': 'failure'})):
            with self.subTest(**contexts):
                self.assertIs(holds(report, context(**contexts)), holds(condition, context(**contexts)))
                self.assertFalse(holds(report, context(cancelled=True, **contexts)))

    def test_version_check_outputs_whether_the_version_is_tagged(self):
        job = jobs()['version_check']
        self.assertEqual(step(job, CHECK_STEP)['id'], 'tags')
        self.assertEqual(job['outputs']['LOREM_TAG_EXISTS'], '${{ steps.tags.outputs.LOREM_TAG_EXISTS }}')
        for job_id in GATED_JOBS:
            with self.subTest(job=job_id):
                self.assertIn('needs.version_check.outputs.LOREM_TAG_EXISTS', jobs()[job_id]['if'])


class TestOneCommit(unittest.TestCase):

    def test_every_checkout_is_the_runs_commit_without_a_token(self):
        for job_id, job in jobs().items():
            for found in job.get('steps', []):
                if str(found.get('uses', '')).startswith('actions/checkout@'):
                    with self.subTest(job=job_id):
                        self.assertIs(found['with']['persist-credentials'], False)
                        if job_id != 'python-versions':
                            self.assertEqual(found['with']['ref'], '${{ github.sha }}')

    def test_each_publisher_checks_its_tags_before_it_publishes(self):
        spec = jobs()
        for job_id, tags in CHECKED.items():
            with self.subTest(job=job_id):
                steps = spec[job_id]['steps']
                index = next(index for index, found in enumerate(steps) if found.get('name') == CHECK_STEP)
                self.assertEqual(steps[index]['run'], 'python3 util/release_tags.py check')
                env = {'LOREM_TAGS': tags, 'LOREM_RUN_SHA': '${{ github.sha }}'}
                if job_id in ('version_check', 'github'):
                    env.update(UNTAGGED)
                if job_id == 'version_check':
                    env.update(SKIP_TAGGED)
                self.assertEqual(steps[index]['env'], env)
                self.assertFalse([found for found in steps[:index] if PUBLISHING.search(step_text(found))])
        for job_id in PUBLISHERS:
            with self.subTest(job=job_id):
                self.assertTrue([found for found in spec[job_id]['steps'] if PUBLISHING.search(step_text(found))])

    def test_a_dispatch_creates_its_tag_at_the_runs_commit(self):
        release = step(jobs()['github'], 'Create Release')
        self.assertEqual(release['with']['target_commitish'], TARGET)
        self.assertEqual(release['with']['tag_name'], 'v' + VERSION)
        self.assertEqual(release['with']['name'], 'python-lorem v' + VERSION)
        self.assertEqual(evaluate(TARGET, event_name='workflow_dispatch', ref='refs/heads/main'), 'f' * 40)
        self.assertEqual(evaluate(TARGET, event_name='workflow_run', ref='refs/heads/main'), 'f' * 40)
        self.assertEqual(evaluate(TARGET), '')

    def test_a_dispatchs_created_tag_is_checked_before_any_job_publishes(self):
        steps = jobs()['github']['steps']
        found = [found.get('name') for found in steps]
        self.assertEqual(found.index(CREATED_STEP), found.index('Create Release') + 1)
        self.assertEqual(steps[found.index(CREATED_STEP)], {
            'name': CREATED_STEP, 'if': UNTAGGED_EVENTS,
            'env': {'LOREM_TAGS': CHECKED['github'], 'LOREM_RUN_SHA': '${{ github.sha }}'},
            'run': 'python3 util/release_tags.py check'})
        for job_id in ('pypi', 'conda-build', 'conda'):
            with self.subTest(job=job_id):
                self.assertFalse(set(step(jobs()[job_id], CHECK_STEP)['env']) & set(UNTAGGED))

    def test_tag_checks_the_release_tag_itself(self):
        found = step(jobs()['tag'], 'Create Tag')
        self.assertEqual(found['run'], 'python3 util/release_tags.py conda')
        self.assertEqual(found['env']['LOREM_RUN_SHA'], '${{ github.sha }}')


class TestWhatItShips(unittest.TestCase):

    def test_one_wheel_and_the_sdist_built_once_on_latest(self):
        """#132: one ``py3-none-any`` wheel, so ``pypi`` has no matrix, retags nothing and drops no sdist."""
        job = jobs()['pypi']
        self.assertNotIn('strategy', job)
        setup = [found for found in job['steps'] if str(found.get('uses', '')).startswith('actions/setup-python@')]
        self.assertEqual([found['with'] for found in setup],
                         [{'python-version': '${{ needs.python-versions.outputs.latest }}'}])
        runs = [str(found.get('run', '')) for found in job['steps']]
        self.assertIn('python -m build', runs)
        self.assertFalse([run for run in runs if 'wheel_rename' in run or 'rm dist' in run])
        names = [found.get('name') for found in job['steps']]
        self.assertLess(names.index('Check the distributions'), names.index('Publish to PyPI'))

    def test_trusted_publishing_to_pypi_and_testpypi(self):
        job = jobs()['pypi']
        uploads = [found for found in job['steps'] if pinned(found.get('uses'), 'pypa/gh-action-pypi-publish')]
        self.assertEqual([found['name'] for found in uploads], ['Publish to PyPI', 'Publish package to TestPyPI'])
        for found in uploads:
            with self.subTest(step=found['name']):
                self.assertFalse({'password', 'user'} & set(found['with']))
                self.assertIs(found['with']['skip-existing'], True)
        self.assertEqual(uploads[1]['with']['repository-url'], 'https://test.pypi.org/legacy/')
        self.assertIs(uploads[1]['continue-on-error'], True)
        self.assertEqual(job['permissions']['id-token'], 'write')

    def test_one_noarch_package_installed_on_each_platform_before_it_uploads(self):
        """#132: built once, as the recipe's ``noarch: python`` package, on ``latest``; installed on each platform
        and supported CPython; uploaded only after every install leg."""
        spec = jobs()
        build = step(spec['conda-build'], 'Build the conda package')
        self.assertEqual(build['run'], 'python util/release_conda.py build')
        self.assertEqual(build['env']['LOREM_PYTHON_VERSION'], '${{ needs.python-versions.outputs.latest }}')
        self.assertNotIn('strategy', spec['conda-build'])
        matrix = spec['conda-test']['strategy']['matrix']
        self.assertEqual(matrix['os'], ['ubuntu-latest', 'ubuntu-24.04-arm', 'macos-26-intel', 'macos-latest',
                                        'windows-latest'])
        self.assertEqual(matrix['python-version'],
                         '${{ fromJSON(needs.python-versions.outputs.compatibility-supported).python-version }}')
        self.assertEqual(spec['python-versions']['outputs']['compatibility-supported'],
                         '${{ steps.read.outputs.compatibility-supported }}')
        self.assertIn('conda-test', needs(spec['conda']))
        upload = step(spec['conda'], 'Upload conda packages to Anaconda')
        self.assertTrue(pinned(upload['uses'], 'anaconda/actions/upload-package'))
        self.assertEqual(set(upload['with']), {'token', 'channel', 'packages', 'labels'})
        self.assertEqual(upload['with']['channel'], 'jarryshaw')

    def test_the_ktlo_legs_install_and_import_the_wheel_pypi_built(self):
        """#225: ``pypi`` uploads its wheel for ``pypi-ktlo``, which installs that file alone, then imports it."""
        spec = jobs()
        self.assertEqual(step(spec['pypi'], 'Upload the wheel for the KTLO legs')['with']['path'], 'dist/*.whl')
        found = {each.get('id'): each for each in spec['pypi-ktlo']['steps']}
        ids = [each.get('id') for each in spec['pypi-ktlo']['steps']]
        self.assertEqual(ids[ids.index('install') + 1], 'verify')
        self.assertEqual(found['install']['run'],
                         'python -m pip install --no-index --no-deps "$RUNNER_TEMP"/wheel/*.whl')
        self.assertEqual(found['verify']['if'], "${{ steps.install.outcome == 'success' }}")
        self.assertEqual(found['verify']['env'], {'LOREM_VERSION': '${{ needs.version_check.outputs.LOREM_VERSION }}'})

    def test_the_recipe_is_the_one_built(self):
        """The recipe reads the variables the build sets, so the build passes no ``--python``."""
        env = step(jobs()['conda-build'], 'Build the conda package')['env']
        with open(os.path.join(ROOT, 'conda', 'lorem', 'meta.yaml'), encoding='utf-8') as file:
            recipe = file.read()
        for name in re.findall(r"environ\['(\w+)'\]", recipe):
            with self.subTest(variable=name):
                self.assertIn(name, env)
        self.assertIn('noarch: python', recipe)


class TestRetired(unittest.TestCase):
    """#138: what the pipeline replaced stays gone."""

    def test_no_step_pushes_a_branch_forces_or_deletes(self):
        for job_id, job in jobs().items():
            for found in job.get('steps', []):
                with self.subTest(job=job_id, step=found.get('name')):
                    self.assertNotRegex(str(found.get('run', '')), r'git\s+push|--force|\bgit\s+tag\b|--delete')
                    self.assertNotRegex(str(found.get('run', '')), r'\bgh\s+release\s+delete|\bgit\s+push\s+:')

    def test_no_step_uses_a_push_or_changelog_action(self):
        """Of any owner, not only the retired ones :data:`RETIRED` names."""
        for job_id, job in jobs().items():
            for found in job.get('steps', []):
                with self.subTest(job=job_id, step=found.get('name')):
                    self.assertNotRegex(str(found.get('uses', '')), r'github-push-action|generate-release-changelog')

    def test_no_retired_action_personal_token_or_pkg_resources(self):
        self.assertNotIn('cleanup', jobs())
        raw = text(NAME)
        for name in RETIRED:
            with self.subTest(action=name):
                self.assertNotIn(name, raw)
        self.assertNotRegex(raw, r'secrets\.LOREM\b(?!_)')
        self.assertNotIn('pkg_resources', raw)

    def test_the_tag_job_writes_through_the_deploy_key(self):
        steps = jobs()['tag']['steps']
        self.assertEqual(steps[0]['with'], {'ssh-private-key': '${{ secrets.LOREM_ACTIONS_DEPLOY_KEY }}'})
        self.assertIn('git remote set-url origin git@github.com:JarryShaw/lorem.git', steps[2]['run'])
        self.assertEqual(jobs()['tag']['permissions'], {'contents': 'read'})


class TestHardening(unittest.TestCase):

    def test_every_action_is_pinned_to_a_commit(self):
        tree()
        lines = [line for line in text(NAME).splitlines() if re.match(r'\s*(?:- )?uses: (?!\./)', line)]
        self.assertTrue(lines)
        for line in lines:
            with self.subTest(line=line.strip()):
                self.assertRegex(line, PINNED)

    def test_only_the_retries_testpypi_and_the_ktlo_legs_continue_on_error(self):
        """Each first checkout attempt, which its retry backs, the TestPyPI upload and its check, a secondary
        target, and the KTLO legs (#225), their wheel's upload and each step of :data:`KTLO_JOBS`: no gate, check
        or publisher may fail and let its job pass."""
        spec = jobs()
        found = [(job_id, each.get('name', each.get('id'))) for job_id, job in spec.items() if job_id not in KTLO_JOBS
                 for each in job.get('steps', []) if 'continue-on-error' in each]
        self.assertEqual(found, [('python-versions', 'checkout'), ('pypi', 'Publish package to TestPyPI'),
                                 ('pypi', 'Check TestPyPI lists the files'),
                                 ('pypi', 'Upload the wheel for the KTLO legs'), ('conda-test', 'checkout'),
                                 ('release_status', 'Checkout code')])
        self.assertEqual([job_id for job_id, job in spec.items() if 'continue-on-error' in job], list(KTLO_JOBS))
        for job_id in KTLO_JOBS:
            with self.subTest(job=job_id):
                self.assertIs(spec[job_id]['continue-on-error'], True)
                self.assertEqual([each.get('continue-on-error') for each in spec[job_id]['steps']],
                                 [True] * len(spec[job_id]['steps']))
                self.assertFalse([other for other, job in spec.items() if job_id in needs(job)])

    def test_no_job_holds_more_than_it_declares(self):
        spec = load(NAME)
        self.assertEqual(spec['permissions'], {})
        writes = {job_id: job['permissions'] for job_id, job in spec['jobs'].items()
                  if set(job['permissions'].values()) - {'read'}}
        self.assertEqual(writes, {'github': {'contents': 'write'}, 'pypi': {'contents': 'write', 'id-token': 'write'},
                                  'conda': {'contents': 'write'}})

    def test_every_job_is_capped_and_no_run_splices_an_expression(self):
        for job_id, job in jobs().items():
            with self.subTest(job=job_id):
                if 'uses' not in job:
                    self.assertIsInstance(job['timeout-minutes'], int)
                for found in job.get('steps', []):
                    self.assertNotIn('${{', str(found.get('run', '')))

    def test_one_run_per_tag_never_cancelled(self):
        spec = load(NAME)
        self.assertEqual(spec['on'], {'push': {'tags': ['v*']}, 'workflow_dispatch': None,
                                      'workflow_run': {'workflows': ['Unit Tests'], 'types': ['completed']}})
        self.assertIs(spec['concurrency']['cancel-in-progress'], False)

    def key(self, **contexts):
        prefix, _, body = load(NAME)['concurrency']['group'].partition('${{')
        self.assertEqual(prefix, 'create-release-')
        return prefix + str(value(parse('${{' + body), context(**contexts)))

    def test_a_dispatch_on_main_shares_mains_group_and_one_elsewhere_has_its_own(self):
        """Two dispatches on one tip would both find the tag missing, so they queue; one off ``main``, which
        releases nothing, is keyed on its run id and cannot displace one pending on ``main``."""
        self.assertEqual(self.key(), 'create-release-refs/tags/v1.0.0')
        self.assertEqual(self.key(actor_id=BOT_ID), 'create-release-refs/tags/v1.0.0')
        main = {'event_name': 'workflow_dispatch', 'ref': 'refs/heads/main'}
        self.assertEqual({self.key(run_id='100', **main), self.key(run_id='101', **main)},
                         {'create-release-refs/heads/main'})
        for ref in ('refs/heads/develop', 'refs/tags/v1.0.0'):
            with self.subTest(ref=ref):
                self.assertEqual(self.key(event_name='workflow_dispatch', ref=ref, run_id='102'), 'create-release-102')

    def test_a_workflow_run_shares_mains_group_exactly_when_it_goes_ahead(self):
        condition = jobs()['python-versions']['if']
        main = {'event_name': 'workflow_run', 'ref': 'refs/heads/main', 'run_id': '103'}
        dispatch = {'event_name': 'workflow_dispatch', 'ref': 'refs/heads/main', 'run_id': '101'}
        self.assertEqual(self.key(**main), self.key(**dispatch))
        runs = [{}, {'event': 'pull_request'}, {'head_branch': 'develop'}, {'head_sha': 'e' * 40}]
        runs += [{'conclusion': conclusion} for conclusion in CONCLUSIONS]
        for run in runs:
            with self.subTest(**run):
                goes = holds(condition, context(run=run, **main))
                self.assertEqual(self.key(run=run, **main),
                                 'create-release-refs/heads/main' if goes else 'create-release-103')


@unittest.skipIf(BASH is None, 'the steps run under bash')
class TestTheSteps(unittest.TestCase):
    """The inline steps, run under ``bash`` as the runner runs them."""

    def setUp(self):
        tree()
        tmp = tempfile.TemporaryDirectory(prefix='lorem-138-')
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.output = os.path.join(self.root, 'output')
        # `python` is the interpreter running the tests, as setup-python puts it on PATH: a wrapper, since a
        # symlink out of a venv loses the venv's packages.
        os.mkdir(os.path.join(self.root, 'bin'))
        self.stub('python', 'exec {} -B "$@"\n'.format(shlex.quote(sys.executable)))

    def stub(self, name, body):
        path = os.path.join(self.root, 'bin', name)
        with open(path, 'w', encoding='utf-8') as file:
            file.write('#!/bin/sh\n' + body)
        os.chmod(path, 0o755)

    def write(self, name, content):
        path = os.path.join(self.root, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as file:
            file.write(content)
        return path

    def run_step(self, job, name, cwd=None, **env):
        found = step(jobs()[job], name)
        with open(self.output, 'w', encoding='utf-8'):
            pass
        environ = {'PATH': os.pathsep.join((os.path.join(self.root, 'bin'), os.environ.get('PATH', ''))),
                   'GITHUB_OUTPUT': self.output, 'LC_ALL': 'C'}
        environ.update(env)
        # As a runner's `shell: bash` step runs it, with no startup files.
        return subprocess.run(bash_argv('-e', '-o', 'pipefail', '-c', found['run'], executable=BASH),
                              cwd=cwd or self.root, env=environ, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, timeout=60)

    def outputs(self):
        with open(self.output, encoding='utf-8') as file:
            return dict(line.split('=', 1) for line in file.read().splitlines())

    @unittest.skipUnless(PACKAGING, 'util/bump_version.py and the step need packaging')
    def test_get_version_reads_the_tree_as_text(self):
        shutil.copy(os.path.join(ROOT, 'util', 'bump_version.py'), self.write('util/bump_version.py', ''))
        for version, pre, dev, label in (('1.4.0', 'false', 'false', 'main'), ('1.4.0rc1', 'true', 'false', 'dev'),
                                         ('1.4.0.dev2', 'true', 'true', 'dev'),
                                         ('1.3.0.post4', 'false', 'false', 'main')):
            with self.subTest(version=version):
                # A module that cannot be imported, so only a text read finds the version.
                self.write('lorem/__init__.py', "import missing\n__version__ = '{}'\n".format(version))
                result = self.run_step('version_check', 'Get Version')
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(self.outputs(), {'LOREM_VERSION': version, 'LOREM_PRERELEASE': pre,
                                                  'LOREM_DEV_RELEASE': dev, 'LOREM_CONDA_LABEL': label})

    def test_the_release_body_is_the_entry_for_this_version(self):
        changelog = os.path.join(self.root, 'CHANGELOG.md')
        for heading, path, warning in (('## 1.4.0 -- 2026-12-31', 'CHANGELOG.md', None),
                                       ('## 1.4.0 -- unreleased', 'CHANGELOG.md', 'Changelog entry is undated'),
                                       ('## 1.3.0 -- 2023-04-23', None, 'Release body generated'),
                                       (None, None, 'Release body generated')):
            with self.subTest(heading=heading):
                if heading is None:
                    os.remove(changelog)
                else:
                    self.write('CHANGELOG.md', heading + '\n\nThe entry.\n')
                result = self.run_step('github', 'Select release body', LOREM_VERSION='1.4.0')
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(self.outputs(), {'path': path} if path else {})
                self.assertEqual(re.findall(r'::warning title=([^:]+)::', result.stdout), [warning] if warning else [])

    def explain(self, outcome, event='push'):
        """The one line "Explain a refused release" prints, after the App's token step ended ``outcome``."""
        found = step(jobs()['github'], 'Explain a refused release')
        env = {'LOREM_VERSION': '1.4.0', 'LOREM_APP_TOKEN_OUTCOME': outcome, 'LOREM_EVENT_NAME': event}
        self.assertEqual(sorted(found['env']), sorted(env))
        self.assertEqual(found['if'], "${{ failure() && steps.create_release.outcome == 'failure' }}")
        result = self.run_step('github', 'Explain a refused release', **env)
        self.assertEqual((result.returncode, result.stderr), (0, ''))
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith('::error title=Could not create v1.4.0::'), lines[0])
        self.assertIn('Delete any draft v1.4.0 this left, then re-run this job.', lines[0])
        return lines[0]

    def test_a_refused_release_names_the_token_it_spent(self):
        mint = next(found for found in jobs()['github']['steps'] if found.get('id') == 'app_token')
        self.assertEqual(mint['if'], "${{ vars.RELEASE_APP_CLIENT_ID != '' }}")
        self.assertEqual(mint['with']['private-key'], '${{ secrets.RELEASE_APP_PRIVATE_KEY }}')
        for outcome in ('skipped', 'failure', ''):
            with self.subTest(outcome=outcome):
                message = self.explain(outcome)
                self.assertIn('This spent GITHUB_TOKEN, as vars.RELEASE_APP_CLIENT_ID is unset', message)
                self.assertNotIn("the release App's token", message)
        message = self.explain('success')
        self.assertIn("This spent the release App's token", message)
        self.assertIn('Contents and Workflows read and write and is installed on this repository', message)
        self.assertNotIn('GITHUB_TOKEN', message)

    def test_a_refused_release_with_github_token_names_the_apps_setup(self):
        """The variable to set, and the environment and secret the mint step reads the App's key from (#131)."""
        job = jobs()['github']
        mint = next(found for found in job['steps'] if found.get('id') == 'app_token')
        self.assertEqual(mint['with']['client-id'], '${{ vars.RELEASE_APP_CLIENT_ID }}')
        key = re.fullmatch(r'\$\{\{ secrets\.(\w+) \}\}', mint['with']['private-key'])
        self.assertIsNotNone(key, mint['with']['private-key'])
        secret = key.group(1)
        setup = ("set it to the release App's Client ID, and store the App's key as the {} environment's {} secret "
                 '(#131).'.format(job['environment'], secret))
        self.assertEqual((job['environment'], secret), ('github-release', 'RELEASE_APP_PRIVATE_KEY'))
        for outcome in ('skipped', 'failure', ''):
            with self.subTest(outcome=outcome):
                self.assertIn('vars.RELEASE_APP_CLIENT_ID is unset: ' + setup, self.explain(outcome))
        self.assertNotIn(setup, self.explain('success'))

    def test_a_refused_release_on_a_dispatch_or_a_workflow_run_names_the_tag_ruleset(self):
        ruleset = ('A dispatch or a workflow_run creates a missing v1.4.0 tag too, so a refusal citing repository '
                   'rules is the release tags ruleset, which needs the release App as a bypass actor.')
        for outcome in ('success', 'skipped'):
            for event in ('workflow_dispatch', 'workflow_run'):
                with self.subTest(outcome=outcome, event=event):
                    self.assertIn(ruleset, self.explain(outcome, event))
            with self.subTest(outcome=outcome, event='push'):
                self.assertNotIn('ruleset', self.explain(outcome))

    def test_the_install_test_checks_the_version_it_installed(self):
        """``conda-test`` fails a leg whose installed package is not the version being released."""
        # A conda whose activate does nothing, or fails, and a package found through PYTHONPATH.
        self.stub('conda', 'exit "${CONDA_STATUS:-0}"\n')
        package = self.write('site/lorem/__init__.py', "__version__ = '1.4.0'\n")
        env = {'PYTHONPATH': os.path.join(self.root, 'site'), 'RUNNER_TEMP': self.root}
        result = self.run_step('conda-test', 'Test the conda package', LOREM_VERSION='1.4.0', **env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('lorem 1.4.0 from {}'.format(package), result.stdout)
        result = self.run_step('conda-test', 'Test the conda package', LOREM_VERSION='1.4.1', **env)
        self.assertEqual((result.returncode, result.stderr), (1, 'lorem 1.4.0 is installed, not 1.4.1\n'))
        result = self.run_step('conda-test', 'Test the conda package', LOREM_VERSION='1.4.0', CONDA_STATUS='3', **env)
        self.assertEqual((result.returncode, result.stdout), (3, ''))

    def test_the_ktlo_import_checks_the_wheel_and_its_version(self):
        """``pypi-ktlo`` fails a leg that imports the checkout's copy, or a version other than the one released. It
        starts in the checkout, as the runner does, which holds a copy of the same version."""
        package = self.write('site/lorem/__init__.py', "__version__ = '1.4.0'\n")
        self.write('checkout/lorem/__init__.py', "__version__ = '1.4.0'\n")
        checkout = os.path.join(self.root, 'checkout')
        env = {'PYTHONPATH': os.path.join(self.root, 'site'), 'RUNNER_TEMP': self.root, 'GITHUB_WORKSPACE': checkout}
        result = self.run_step('pypi-ktlo', 'Import the wheel', cwd=checkout, LOREM_VERSION='1.4.0', **env)
        self.assertEqual((result.returncode, result.stdout), (0, 'lorem 1.4.0 from {}\n'.format(package)),
                         result.stderr)
        result = self.run_step('pypi-ktlo', 'Import the wheel', cwd=checkout, LOREM_VERSION='1.4.1', **env)
        self.assertEqual((result.returncode, result.stderr), (1, 'lorem 1.4.0 is installed, not 1.4.1\n'))
        env['GITHUB_WORKSPACE'] = os.path.join(self.root, 'site')
        result = self.run_step('pypi-ktlo', 'Import the wheel', cwd=checkout, LOREM_VERSION='1.4.0', **env)
        self.assertEqual((result.returncode, result.stderr),
                         (1, 'lorem was imported from the checkout, not the wheel\n'))

    def test_the_distributions_are_one_py3_wheel_and_the_sdist(self):
        wheel, sdist = 'python_lorem-1.4.0-py3-none-any.whl', 'python_lorem-1.4.0.tar.gz'
        for files, passes in (((wheel, sdist), True), ((sdist,), False), ((wheel,), False), ((), False),
                              (('python_lorem-1.4.0-cp315-cp315-linux_x86_64.whl', sdist), False),
                              ((wheel, 'python_lorem-1.4.0-py2.py3-none-any.whl'), False),
                              ((wheel, sdist, 'python_lorem-1.4.0.zip'), False)):
            with self.subTest(files=files):
                dist = os.path.join(self.root, 'dist')
                shutil.rmtree(dist, ignore_errors=True)
                os.mkdir(dist)
                for name in files:
                    self.write(os.path.join('dist', name), name)
                result = self.run_step('pypi', 'Check the distributions')
                self.assertEqual(result.returncode, 0 if passes else 1, result.stdout + result.stderr)
                self.assertEqual('::error title=Unexpected distributions::' in result.stdout, not passes)

    def test_each_script_step_names_a_command_its_script_takes(self):
        found = set()
        for name in (NAME, 'conda-dry-run.yml'):
            for job in load(name)['jobs'].values():
                for each in job.get('steps', []):
                    match = re.fullmatch(r'python3? util/((?:release|index)_\w+)\.py ?(\w*)', str(each.get('run', '')))
                    if match:
                        found.add(match.groups())
        self.assertEqual(found, {('release_tags', 'check'), ('release_tags', 'conda'), ('release_tags', 'previous'),
                                 ('release_conda', 'leg'), ('release_conda', 'build'), ('release_conda', 'downloaded'),
                                 ('release_upload', ''), ('release_status', ''), ('index_listed', '')})
        for script, command in sorted(found):
            with self.subTest(script=script, command=command):
                result = subprocess.run([sys.executable, '-B', os.path.join(ROOT, 'util', script + '.py'), '--help'],
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
                                        timeout=60)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(command, result.stdout)


class TestReleaseNotes(unittest.TestCase):

    def test_every_type_label_has_its_category_and_none_keys_on_review(self):
        tree()
        with open(os.path.join(ROOT, '.github', 'release.yml'), encoding='utf-8') as file:
            spec = yaml.safe_load(file)
        labels = [category['labels'] for category in spec['changelog']['categories']]
        self.assertTrue(all(len(entry) == 1 for entry in labels))
        order = [entry[0] for entry in labels]
        self.assertEqual(order[:2], ['breaking', 'release'])
        self.assertEqual(order[-2:], ['dependencies', '*'])
        self.assertEqual(set(order), {'breaking', 'release', 'feat', 'fix', 'refactor', 'ci', 'perf', 'docs', 'chore',
                                      'test', 'dependencies', '*'})
        self.assertNotIn('exclude', str(spec))
        self.assertIs(step(jobs()['github'], 'Create Release')['with']['generate_release_notes'], True)

    def test_the_notes_start_from_the_previous_final_release(self):
        """``github`` finds the newest final release below the version before "Create Release", which passes it as
        the notes' base; unset, GitHub picks a wrong one for a pre- or post-release (#241)."""
        steps = jobs()['github']['steps']
        found = [each.get('name') for each in steps]
        self.assertLess(found.index(PREVIOUS_STEP), found.index('Create Release'))
        self.assertEqual(steps[found.index(PREVIOUS_STEP)], {
            'name': PREVIOUS_STEP, 'id': 'previous_tag', 'env': {'LOREM_VERSION': VERSION},
            'run': 'python3 util/release_tags.py previous'})
        self.assertEqual(steps[found.index('Create Release')]['with']['previous_tag'],
                         '${{ steps.previous_tag.outputs.LOREM_PREVIOUS_TAG }}')


###############################################################################
# Every workflow's secrets
###############################################################################

#: Each secret stored in an environment, as :func:`reads` names a read of it, and the environment holding it.
STORED = {'secrets.ANACONDA_TOKEN': 'anaconda', 'secrets.LOREM_ACTIONS_DEPLOY_KEY': 'conda-tag',
          'secrets.RELEASE_APP_PRIVATE_KEY': 'release-app'}
#: The environment approving the release, and the one job naming it, which reads the App's key there.
GATE, GATED = 'github-release', (NAME, 'github')


def stored_reads(specs):
    """Each job of ``specs``, ``{workflow: parsed}``, reading a stored secret, and the environment it names."""
    found = {}
    for name, spec in specs.items():
        for job_id, job in spec['jobs'].items():
            if job_reads(spec, job_id) & set(STORED):
                found[name, job_id] = job.get('environment')
    return found


def misplaced(specs):
    """Each ``(workflow, job, secret)`` read where its environment is not named, and each reader of every secret."""
    found = []
    for name, spec in specs.items():
        for job_id, job in spec['jobs'].items():
            got = job_reads(spec, job_id)
            if 'secrets' in got or job.get('secrets') is not None:
                found.append((name, job_id, 'secrets'))
            for secret in sorted(got & set(STORED)):
                expected = GATE if (name, job_id) == GATED and secret.endswith('APP_PRIVATE_KEY') else STORED[secret]
                if job.get('environment') != expected:
                    found.append((name, job_id, secret))
            if job.get('environment') == GATE and (name, job_id) != GATED:
                found.append((name, job_id, GATE))
    return found


class TestSecretEnvironments(unittest.TestCase):
    """GitHub hands an environment's secrets only to a job naming it, so one read elsewhere is empty."""

    def setUp(self):
        self.specs = {name: load(name) for name in names()}

    def test_each_stored_secret_is_read_where_its_environment_is_named(self):
        self.assertEqual(misplaced(self.specs), [])
        readers = stored_reads(self.specs)
        self.assertEqual({job: env for job, env in readers.items() if job[0] == NAME},
                         {(NAME, 'github'): GATE, (NAME, 'tag'): 'conda-tag', (NAME, 'conda'): 'anaconda'})
        self.assertEqual(readers[('sync-develop.yml', 'merge')], 'conda-tag')

    def test_a_misplaced_read_is_caught(self):
        for workflow, job_id, change, flagged in (
                (NAME, 'pypi', {'env': {'KEY': '${{ secrets.ANACONDA_TOKEN }}'}}, 'secrets.ANACONDA_TOKEN'),
                (NAME, 'conda', {'environment': 'pypi'}, 'secrets.ANACONDA_TOKEN'),
                (NAME, 'tag', {'environment': 'release-app'}, 'secrets.LOREM_ACTIONS_DEPLOY_KEY'),
                (NAME, 'github', {'environment': 'release-app'}, 'secrets.RELEASE_APP_PRIVATE_KEY'),
                ('stable-branch.yml', 'mirror', {'environment': GATE}, GATE),
                ('sync-develop.yml', 'merge', {'environment': None}, 'secrets.LOREM_ACTIONS_DEPLOY_KEY'),
                (NAME, 'conda-build', {'secrets': 'inherit'}, 'secrets'),
                (NAME, 'pypi', {'env': {'ALL': '${{ toJSON(secrets) }}'}}, 'secrets')):
            with self.subTest(workflow=workflow, job=job_id, change=change):
                specs = copy.deepcopy(self.specs)
                specs[workflow]['jobs'][job_id].update(change)
                self.assertIn((workflow, job_id, flagged), misplaced(specs))

    def test_no_workflow_reads_the_retired_personal_token(self):
        for name, spec in self.specs.items():
            for job_id in spec['jobs']:
                with self.subTest(workflow=name, job=job_id):
                    self.assertNotIn('secrets.LOREM', job_reads(spec, job_id))

    def test_no_reusable_workflow_holds_a_write_scope(self):
        """A called workflow's token is its caller's, so no workflow taking ``workflow_call`` asks to write."""
        called = [name for name, spec in self.specs.items() if 'workflow_call' in (spec['on'] or {})]
        self.assertEqual(called, ['conda-dry-run.yml', 'unit-tests.yml'])
        for name in called:
            spec = self.specs[name]
            scopes = [spec.get('permissions')] + [job.get('permissions') for job in spec['jobs'].values()]
            for scope in scopes:
                with self.subTest(workflow=name, permissions=scope):
                    self.assertTrue(isinstance(scope, dict) and set(scope.values()) <= {'read', 'none'}
                                    or scope is None, scope)
            self.assertIsInstance(spec.get('permissions'), dict)


if __name__ == '__main__':
    unittest.main()
