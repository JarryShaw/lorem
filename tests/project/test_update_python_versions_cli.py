# -*- coding: utf-8 -*-
"""#137: :file:`util/update_python_versions.py`'s output, rewrites and commands.

* :class:`TestTheDescription` renders a plan as the pull request body, the commit
  message and the run report.
* :class:`TestTheVersionFile` rewrites the tier file line by line.
* :class:`TestTheProse` feeds the prose rewriters text they cannot rewrite, each
  problem said by its exact text.
* :class:`TestTheCommands` runs ``update``, ``body``, ``report`` and ``publish`` in
  a scratch repository whose ``origin`` is a local bare one, with a stand-in ``gh``
  on ``PATH``.
* :class:`TestTheGitAndGhChecks` refuses git and ``gh`` exiting non-zero, as
  stand-ins on ``PATH``, and a ``$GITHUB_REPOSITORY`` naming no repository, each by
  name.
* :class:`TestTheAppCommitter` builds the email the release App commits under, and
  reads its bot's login by user id, ``gh`` stood in for.
* :class:`TestFetching` retries a source, with :mod:`requests` stood in for.

:mod:`tests.project.test_update_python_versions` pins the rules and the scratch tree
:class:`TestTheCommands` starts from, and :mod:`tests.project.test_cron_python_versions`
the workflow running the commands. Each test reading :file:`.github/`, which the source
distribution does not ship, skips there, and each reading the workflows does without
PyYAML. Ported from DictDumper's.

"""

from __future__ import annotations

#: Test tier (#172): renders and runs the tier updater on text and scratch trees, a question about the tree.
__tier__ = 'LATEST'

import contextlib
import copy
import io
import json
import os
import pathlib
import re
import subprocess  # nosec: B404
import sys
import tempfile
import textwrap
import tomllib
import unittest
from typing import TYPE_CHECKING
from unittest import mock

from tests import _workflows
from tests.project.test_cron_python_versions import ROOT, checkout, upv
from tests.project.test_update_python_versions import NO_MATRIX, TIER_TEXT, _Tree

if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import Any

REPO = 'JarryShaw/lorem'
#: The release App's slug and its bot's user id, as ``pr`` hands them to ``publish``.
SLUG, BOT_ID = 'lorem-release', '2000002'
#: The email ``publish`` commits under, from :data:`SLUG` and :data:`BOT_ID`.
APP_EMAIL = f'{BOT_ID}+{SLUG}[bot]@users.noreply.github.com'

#: The stand-in ``gh``: ``pr list``, ``pr create`` and ``pr edit``, answered from
#: ``$FAKE_GH_STATE`` and logged, one JSON line a call, to ``$FAKE_GH_LOG``. A
#: command the state lists as ``refused`` exits 1. User ``$APP_BOT_ID`` is
#: ``$APP_SLUG``'s bot, as GitHub answers ``app_committer()``'s lookup (#193).
FAKE_GH = textwrap.dedent('''\
    import json, os, sys

    state_path, log_path = os.environ['FAKE_GH_STATE'], os.environ['FAKE_GH_LOG']
    with open(state_path, encoding='utf-8') as file:
        state = json.load(file)
    argv = sys.argv[1:]
    with open(log_path, 'a', encoding='utf-8') as file:
        file.write(json.dumps(argv) + '\\n')
    if argv[:2] in state.get('refused', []):
        sys.exit('stand-in gh refuses %s' % ' '.join(argv[:2]))
    if argv[:2] == ['pr', 'list']:
        print('\\n'.join(str(number) for number in state['open']))
    elif argv[:2] == ['pr', 'create']:
        state['open'].append(7)
        with open(state_path, 'w', encoding='utf-8') as file:
            json.dump(state, file)
        print('https://github.com/%s/pull/7' % state['repo'])
    elif argv == ['api', 'user/' + os.environ.get('APP_BOT_ID', ''), '--jq', '.login']:
        print(os.environ.get('APP_SLUG', '') + '[bot]')
    elif argv[:2] != ['pr', 'edit']:
        sys.exit('unexpected arguments: %r' % (argv,))
''')
#: A ``pre-receive`` hook for the scratch ``origin``, given the branch and the stand-in ``gh``'s state: it refuses
#: moving the branch as GitHub refuses a token without the workflows permission, and on a delete closes its pull
#: request, as GitHub does.
REFUSING_HOOK = textwrap.dedent('''\
    import json, sys

    branch, state_path = 'refs/heads/' + sys.argv[1], sys.argv[2]
    for line in sys.stdin:
        old, new, ref = line.split()
        if ref == branch and set(old) != {'0'} and set(new) != {'0'}:
            sys.exit('refusing to allow a GitHub App to create or update workflow '
                     '`.github/workflows/unit-tests.yml` without `workflows` permission')
        if ref == branch and set(new) == {'0'}:
            with open(state_path, encoding='utf-8') as file:
                state = json.load(file)
            with open(state_path, 'w', encoding='utf-8') as file:
                json.dump(dict(state, open=[]), file)
''')
#: A ``pre-receive`` hook for the scratch ``origin`` refusing every push, for a reason other than the workflows
#: permission.
STALE_HOOK = "#!/bin/sh\necho 'rejected: stale info' >&2\nexit 1\n"
#: The stand-in ``git``: the command ``$FAKE_GIT_FAIL`` names, as ``<command>:<status>``, exits with that status,
#: and any other succeeds, printing nothing.
FAKE_GIT = textwrap.dedent('''\
    import os, sys

    command, status = os.environ['FAKE_GIT_FAIL'].split(':')
    if sys.argv[1:2] == [command]:
        sys.stderr.write('stand-in git refuses %s\\n' % command)
        sys.exit(int(status))
''')
#: What :data:`TIER_TEXT` states, for :class:`TestTheProse`: CPython 3.11 to 3.15 supported and 3.7 to 3.10 KTLO,
#: PyPy 3.12 supported and 3.8 to 3.11 KTLO.
FACTS = {'latest': '3.15', 'supported': ['3.11', '3.12', '3.13', '3.14', '3.15'],
         'ktlo': ['3.7', '3.8', '3.9', '3.10'], 'pypy-supported': ['pypy3.12'],
         'pypy-ktlo': ['pypy3.8', 'pypy3.9', 'pypy3.10', 'pypy3.11'],
         'cpython': ['3.7', '3.8', '3.9', '3.10', '3.11', '3.12', '3.13', '3.14', '3.15']}
#: The rulesets the proposal names, in the body and the report.
RULESETS = '30924138 (`main`) and 30924141 (`develop`)'


class TestTheDescription(unittest.TestCase):
    """The pull request body, the commit message and the run report say each part of a plan."""

    INTRO = ('The weekly [Python Versions run](https://example.com/run) recomputed `.github/python-versions.toml` '
             "from python.org's release cycle, PyPy's releases, setup-python's builds and the hosted runner images "
             '(#137), and regenerated the prose that restates it.')
    AUDIT = 'Audit (`test_ci_python_versions`)'
    # A version moving to KTLO at its end of life (#132), a KTLO one moving from its runner to its container, one
    # joining, a PyPy one leaving, and the job the last leaves with no leg.
    MOVES = {'version': '3.11', 'before': {'tier': 'supported'}, 'after': {'tier': 'ktlo'},
             'reason': 'end-of-life; setup-python builds it for `ubuntu-latest`'}
    RUNS = {'version': '3.7', 'before': {'tier': 'ktlo', 'runner': 'ubuntu-22.04'},
            'after': {'tier': 'ktlo', 'container': 'python:3.7'},
            'reason': 'end-of-life, and setup-python builds it for no hosted Ubuntu image, so `python:3.7`'}
    JOINS = {'version': '3.16', 'before': None, 'after': {'tier': 'supported'}, 'reason': 'python.org status `bugfix`'}
    LEAVES = {'version': 'pypy3.7', 'before': {'tier': 'ktlo'}, 'after': None,
              'reason': 'PyPy has no stable Linux x64 build of it'}
    RETIRE = ('unit-tests.yml: `test-ktlo` would have no leg left once pypy3.7 leaves CI; retire or remove the job '
              'before merging this update')

    @staticmethod
    def plan(changes: list[dict[str, Any]], latest: list[str], **parts: Any) -> dict[str, Any]:
        return dict({'title': 'a title', 'changes': changes, 'latest': latest, 'required': {'remove': [], 'add': []},
                     'renamed': [], 'added': [], 'removed': [], 'retire': [], 'notes': [],
                     'changed_files': ['SECURITY.md'], 'fingerprint': 'abc'}, **parts)

    def test_with_no_run_url_the_run_is_named_without_a_link(self) -> None:
        body = upv.describe_plan(self.plan([], ['3.15', '3.15']), ('success', []), '')
        intro = self.INTRO.replace('[Python Versions run](https://example.com/run)', 'Python Versions run')
        self.assertTrue(body.startswith(intro + '\n'), body[:200])

    def test_each_part_of_a_plan_is_said(self) -> None:
        """The changes, ``latest``, the jobs to retire, the rulesets, the check runs renamed, added and removed,
        each note but a job to retire, the audit and the files."""
        held = {'kind': 'held', 'text': '3.17 waits for a stable build'}
        plan = self.plan([self.RUNS, self.MOVES, self.JOINS, self.LEAVES], ['3.15', '3.16'],
                         changed_files=['SECURITY.md', 'pyproject.toml'],
                         required={'remove': ['Compat Python 3.11'], 'add': ['Compat Python 3.16']},
                         renamed=[['Compat Python 3.11', 'Compat Python 3.11 (KTLO)']], added=['Compat Python 3.16'],
                         removed=['Python pypy3.7 (KTLO)'], retire=[self.RETIRE],
                         notes=[held, {'kind': 'manual', 'text': self.RETIRE}])
        self.assertEqual(upv.describe_plan(plan, ('success', []), 'https://example.com/run'), '\n'.join([
            self.INTRO, '', '| Version | Before | After | Why |', '|---|---|---|---|',
            '| `3.7` | KTLO on `ubuntu-22.04` | KTLO on `python:3.7` | end-of-life, and setup-python builds it for no '
            'hosted Ubuntu image, so `python:3.7` |',
            '| `3.11` | supported | KTLO | end-of-life; setup-python builds it for `ubuntu-latest` |',
            '| `3.16` | -- | supported | python.org status `bugfix` |',
            '| `pypy3.7` | KTLO | -- | PyPy has no stable Linux x64 build of it |',
            '| `latest` | 3.15 | 3.16 | the newest supported CPython |', '',
            '**Before merging, retire or remove these jobs by hand** -- the workflow retires nothing and never edits '
            'a workflow file, and these tiers leave their matrices empty:', f'- {self.RETIRE}', '',
            f'**Before merging, edit rulesets {RULESETS}** -- the workflow never edits them:',
            '- remove `Compat Python 3.11`', '- add `Compat Python 3.16`', '',
            'Renamed check runs: `Compat Python 3.11` -> `Compat Python 3.11 (KTLO)`.',
            'New check runs: `Compat Python 3.16`.', 'Removed check runs: `Python pypy3.7 (KTLO)`.', '',
            'Not done here:', '- 3.17 waits for a stable build', '', f'{self.AUDIT}: passed on this tree.', '',
            'Regenerated: `SECURITY.md`, `pyproject.toml`.']))
        self.assertEqual(upv.commit_message(plan), '\n'.join([
            'a title', '', '- 3.7 runs on python:3.7 (end-of-life, and setup-python builds it for no hosted Ubuntu '
            'image, so `python:3.7`)', '- 3.11 moves to KTLO (end-of-life; setup-python builds it for `ubuntu-latest`)',
            '- 3.16 joins the supported tier (python.org status `bugfix`)',
            '- pypy3.7 leaves CI (PyPy has no stable Linux x64 build of it)', '- latest: 3.15 -> 3.16', '',
            'Recomputed by .github/workflows/cron-python-versions.yml.', '', f'{upv.TRAILER}: abc', '']))
        self.assertEqual(upv.render_report(plan, {'UPDATE': 'success', 'CHANGED': 'false'}), ('\n'.join([
            '### Python Versions', '', '- Versions moved:',
            '  - `3.7`: KTLO on `ubuntu-22.04` -> KTLO on `python:3.7` (end-of-life, and setup-python builds it for '
            'no hosted Ubuntu image, so `python:3.7`)',
            '  - `3.11`: supported -> KTLO (end-of-life; setup-python builds it for `ubuntu-latest`)',
            '  - `3.16`: -- -> supported (python.org status `bugfix`)',
            '  - `pypy3.7`: KTLO -> -- (PyPy has no stable Linux x64 build of it)', '  - `latest`: 3.15 -> 3.16',
            '- Regenerated: `SECURITY.md`, `pyproject.toml`',
            f'- Rulesets {RULESETS}, by hand: remove `Compat Python 3.11`',
            f'- Rulesets {RULESETS}, by hand: add `Compat Python 3.16`',
            '- held: 3.17 waits for a stable build', f'- manual: {self.RETIRE}', '- Audit: not run',
            '- Pull request: none needed, as nothing changed', '']), True))
        # A held version alone asks for no hand.
        self.assertIs(upv.render_report(dict(plan, notes=[held]), {'UPDATE': 'success', 'CHANGED': 'false'})[1],
                      False)

    def test_only_what_moved_is_said_and_the_audit_names_15_failures(self) -> None:
        for changes, latest, row in (
                ([], ['3.15', '3.16'], '| `latest` | 3.15 | 3.16 | the newest supported CPython |'),
                ([self.JOINS], ['3.15', '3.15'], '| `3.16` | -- | supported | python.org status `bugfix` |')):
            with self.subTest(row=row):
                body = upv.describe_plan(self.plan(changes, latest), ('success', []), 'https://example.com/run')
                self.assertIn(f'\n\n| Version | Before | After | Why |\n|---|---|---|---|\n{row}\n\nRulesets ', body)
        self.assertNotIn('latest', upv.commit_message(self.plan([self.JOINS], ['3.15', '3.15'])))
        removed = self.plan([], ['3.15', '3.15'], required={'remove': ['Compat Python 3.11'], 'add': []})
        self.assertIn('the workflow never edits them:\n- remove `Compat Python 3.11`\n\nAudit ',
                      upv.describe_plan(removed, ('success', []), 'https://example.com/run'))
        failures = [f'tests.t{number}' for number in range(16)]
        for count, rest in ((15, []), (16, ["- and 1 more; see the run's log"])):
            with self.subTest(count=count):
                body = upv.describe_plan(self.plan([], ['3.15', '3.15']), ('failure', failures[:count]),
                                         'https://example.com/run')
                self.assertEqual(body, '\n'.join([
                    self.INTRO, '', f'Rulesets {RULESETS} need no edit: their required contexts are unchanged.', '',
                    f'{self.AUDIT}: **failure** on this tree; finish the hand edits on this branch -- the next run '
                    'keeps commits that are not its own.',
                    *(f'- `tests.t{number}`' for number in range(15)), *rest, '', 'Regenerated: `SECURITY.md`.']))

    def test_the_description_takes_the_placeholders_line(self) -> None:
        """Under the template's heading, in place of its placeholder line."""
        checkout()
        body = upv.fill_template((ROOT / upv.TEMPLATE).read_text(encoding='utf-8'), 'A description.', 'success')
        self.assertIn('### Description of Your *Pull Request* and Other Information\n\nA description.\n', body)
        self.assertIn('`python -m unittest discover -s tests -t . -v` passes, and a test case covers the change -- '
                      'not run; the audit passed (below)', body)
        self.assertNotIn('Explanation of your *pull request*', body)

    def test_a_template_without_the_placeholder_ends_with_the_description(self) -> None:
        self.assertEqual(upv.fill_template('- [ ] `ci`\n\n', 'A description.', 'success'),
                         '- [x] `ci`\n\nA description.\n')

    def test_a_title_of_up_to_100_characters_is_kept(self) -> None:
        for size, fits in ((100, True), (101, False)):
            latest = 'x' * (size - len('ci(python): latest moves to  (#137)'))
            with self.subTest(size=size):
                self.assertEqual(upv.title_of([], ('3.15', latest)),
                                 f'ci(python): latest moves to {latest} (#137)' if fits else
                                 'ci(python): update the Python version tiers (#137)')


class TestTheVersionFile(unittest.TestCase):
    """The file is rewritten line by line, and only where an entry changed."""

    VERSIONS = tomllib.loads(TIER_TEXT)['versions']

    def test_unchanged_is_byte_for_byte(self) -> None:
        """In LF and in CRLF, ending in a line ending or not."""
        crlf = TIER_TEXT.replace('\n', '\r\n')
        texts = {'LF': TIER_TEXT, 'CRLF': crlf, 'LF, no final newline': TIER_TEXT.removesuffix('\n'),
                 'CRLF, no final newline': crlf.removesuffix('\r\n')}
        for label, text in texts.items():
            with self.subTest(file=label):
                self.assertEqual(upv.render_tier_file(text, '3.15', self.VERSIONS), text)

    def test_a_version_written_after_a_last_line_without_an_ending_gives_it_its_blocks(self) -> None:
        """The last line takes its block's line ending, LF or CRLF, as the new version's line does."""
        versions = dict(self.VERSIONS, pypy=dict(self.VERSIONS['pypy'], **{'pypy3.13': {'tier': 'supported'}}))
        for ending in ('\n', '\r\n'):
            text = TIER_TEXT.replace('\n', ending)
            with self.subTest(ending=ending):
                self.assertEqual(upv.render_tier_file(text.removesuffix(ending), '3.15', versions),
                                 f'{text}"pypy3.13" = {{ tier = "supported" }}{ending}')

    def test_a_change_keeps_every_other_line_and_the_changed_lines_comment(self) -> None:
        """A dropped version loses its line, and a changed one is written with its fields in the file's order."""
        versions = copy.deepcopy(self.VERSIONS)
        del versions['cpython']['3.7']
        versions['cpython']['3.12'] = {'runner': 'ubuntu-24.04', 'tier': 'ktlo'}
        rendered = upv.render_tier_file(TIER_TEXT, '3.15', versions)
        self.assertEqual(rendered, TIER_TEXT.replace('"3.7" = { tier = "ktlo", runner = "ubuntu-22.04" }\n', '')
                         .replace('"3.12" = { tier = "supported" } # kept',
                                  '"3.12" = { tier = "ktlo", runner = "ubuntu-24.04" } # kept'))

    def test_a_kept_stray_entry_and_a_missing_table_are_refused_by_name(self) -> None:
        """PyPy's entries, below a comment, are outside the block rewritten and kept, so the file written would list
        them twice: that is refused as an entry outside its block, naming the file."""
        stray = TIER_TEXT.replace('[versions.pypy]\n', '[versions.pypy]\n# a comment in the block\n')
        outside = f'{upv.TIER_FILE}: a version entry sits outside the line block below its table'
        tables = f"{upv.TIER_FILE} has tables for ['cpython', 'pypy'], not ['cpython', 'graalpy', 'pypy']"
        for text, versions, reason in ((stray, self.VERSIONS, outside),
                                       (TIER_TEXT, dict(self.VERSIONS, graalpy={}), tables)):
            with self.subTest(text=text[-60:]):
                with self.assertRaisesRegex(ValueError, f'^{re.escape(reason)}$') as caught:
                    upv.render_tier_file(text, '3.15', versions)
                if text is stray:
                    self.assertIsInstance(caught.exception.__cause__, tomllib.TOMLDecodeError)

    def test_a_latest_line_it_cannot_rewrite_is_refused_by_name_where_latest_moves(self) -> None:
        """Single quotes, or no spaces round ``=``, are TOML but no line it rewrites: kept while latest stays, and
        refused, naming the line it looks for, once latest moves."""
        refusal = f'{upv.TIER_FILE} has no line spelt latest = "<version>" to write 3.14 on'
        for spelling in ("latest = '3.15'", 'latest="3.15"'):
            text = TIER_TEXT.replace('latest = "3.15"', spelling)
            with self.subTest(spelling=spelling):
                self.assertEqual(upv.render_tier_file(text, '3.15', self.VERSIONS), text)
                with self.assertRaisesRegex(ValueError, f'^{re.escape(refusal)}$'):
                    upv.render_tier_file(text, '3.14', self.VERSIONS)

    def test_a_moved_latest_keeps_what_follows_it_on_its_line(self) -> None:
        """What follows the version on the ``latest`` line, a comment here, stays when the version is rewritten."""
        text = TIER_TEXT.replace('latest = "3.15"\n', 'latest = "3.15"  # the newest bugfix branch\n')
        self.assertEqual(upv.render_tier_file(text, '3.14', self.VERSIONS),
                         text.replace('latest = "3.15"  #', 'latest = "3.14"  #'))

    def test_an_entry_left_outside_its_block_is_refused_by_name(self) -> None:
        """pypy3.13 replaces every PyPy version, whose lines below a comment are outside the block rewritten: the
        file written would list them all, which is valid TOML but not these versions."""
        stray = TIER_TEXT.replace('[versions.pypy]\n', '[versions.pypy]\n# a comment in the block\n')
        versions = dict(self.VERSIONS, pypy={'pypy3.13': {'tier': 'supported'}})
        with self.assertRaisesRegex(ValueError, f'^{re.escape(upv.TIER_FILE)}: a version entry sits outside the line '
                                                'block below its table$') as caught:
            upv.render_tier_file(stray, '3.15', versions)
        self.assertIsNone(caught.exception.__cause__)


class TestTheProse(unittest.TestCase):
    """A sentence or list the rewriters cannot rewrite is a problem, said by its exact text, and the text is
    left as it was: never a silent skip."""

    CLAIM = upv.CLAIMS['SECURITY.md'][0]
    SENTENCE = ('CI blocks on CPython 3.11 through 3.15 and PyPy 3.12, and tests CPython 3.7 through 3.10 and PyPy '
                '3.8 through 3.11 without blocking.')
    CLASSIFIERS = '    "Programming Language :: Python :: 3.11",\n    "Programming Language :: Python :: 3.12",\n'
    BUG_LINE = 'Python Version: [e.g. 3.15, 3.13, 3.11]\n'

    def test_the_facts_restate_the_tier_file(self) -> None:
        self.assertEqual(upv.make_facts(tomllib.loads(TIER_TEXT)), FACTS)

    def test_a_sentence_it_cannot_rewrite_is_a_problem(self) -> None:
        self.assertEqual(upv.apply_claims(self.SENTENCE, [self.CLAIM], FACTS), (self.SENTENCE, []))
        pattern = f'`{self.CLAIM.pattern}`'
        gap = dict(FACTS, supported=['3.11', '3.13'])
        cases = {
            'reworded': (self.SENTENCE.replace('CI blocks', 'CI gates'), FACTS, f'{pattern} matches 0 times'),
            'doubled': (f'{self.SENTENCE}\n{self.SENTENCE}\n', FACTS, f'{pattern} matches 2 times'),
            "PyPy's KTLO span wrapped": (self.SENTENCE.replace('3.8 through 3.11', '3.8 through\n3.11'), FACTS,
                                         f'{pattern} group 3 spans a line break'),
            'a span with a gap': (self.SENTENCE, gap, f'{pattern} cannot state a tier that is empty or has a gap'),
            'an empty tier': (self.SENTENCE, dict(FACTS, ktlo=[], **{'pypy-ktlo': []}),
                              f'{pattern} cannot state a tier that is empty or has a gap'),
        }
        for label, (text, facts, problem) in cases.items():
            with self.subTest(case=label):
                self.assertEqual(upv.apply_claims(text, [self.CLAIM], facts), (text, [problem]))

    def test_each_claim_is_rewritten_in_place_past_one_it_cannot_rewrite(self) -> None:
        """A value of another length moves no group after it, and a claim it cannot rewrite leaves the next to be."""
        facts = dict(FACTS, supported=['3.9', '3.10'], ktlo=['3.7', '3.8'], **{'pypy-supported': ['pypy3.10'],
                                                                               'pypy-ktlo': ['pypy3.9']})
        rewritten = ('CI blocks on CPython 3.9 through 3.10 and PyPy 3.10, and tests CPython 3.7 through 3.8 and PyPy '
                     '3.9 without blocking.')
        self.assertEqual(upv.apply_claims(self.SENTENCE, [self.CLAIM], facts), (rewritten, []))
        # A KTLO tier holding PyPy alone, as an end-of-life CPython at or above the floor may leave it (#185).
        self.assertEqual(upv.apply_claims(self.SENTENCE, [self.CLAIM], dict(facts, ktlo=[])),
                         (rewritten.replace('CPython 3.7 through 3.8 and ', ''), []))
        for claim, problem in ((upv.Claim('nowhere', lambda facts: ()), '`nowhere` matches 0 times'),
                               (upv.Claim('CI', lambda facts: None),
                                '`CI` cannot state a tier that is empty or has a gap')):
            with self.subTest(claim=claim.pattern):
                self.assertEqual(upv.apply_claims(self.SENTENCE, [claim, self.CLAIM], facts), (rewritten, [problem]))

    def test_a_list_it_cannot_rewrite_is_a_problem(self) -> None:
        self.assertEqual(upv.rewrite_classifiers(self.CLASSIFIERS, FACTS)[1], [])
        self.assertEqual(upv.rewrite_bug_template(self.BUG_LINE, FACTS), (self.BUG_LINE, []))
        split = self.CLASSIFIERS.replace(',\n', ',\n    "Typing :: Typed",\n', 1)
        classifiers, bug_line = 'the version classifiers are not one run of lines', 'the Python Version line matches'
        for rewrite, text, problem in ((upv.rewrite_classifiers, 'x\n', classifiers),
                                       (upv.rewrite_classifiers, split, classifiers),
                                       (upv.rewrite_classifiers,
                                        split + '    "Programming Language :: Python :: 3.13",\n', classifiers),
                                       (upv.rewrite_bug_template, 'x\n', f'{bug_line} 0 times'),
                                       (upv.rewrite_bug_template, self.BUG_LINE * 2, f'{bug_line} 2 times')):
            with self.subTest(rewrite=rewrite.__name__, text=text):
                self.assertEqual(rewrite(text, FACTS), (text, [problem]))

    def test_the_classifiers_name_every_cpython_version_the_file_lists(self) -> None:
        """KTLO ones too, as lorem keeps its floor (#132), in the indent of the first."""
        self.assertEqual(upv.rewrite_classifiers(self.CLASSIFIERS, FACTS), (''.join(
            f'    "Programming Language :: Python :: {version}",\n' for version in FACTS['cpython']), []))

    def test_each_files_problems_are_reported(self) -> None:
        """:func:`regenerate` returns its claims' problems and each rewriter's."""
        process = 'docs/source/contributing/conventions/process.rst'
        for path, problems in (('SECURITY.md', [f'`{self.CLAIM.pattern}` matches 0 times']),
                               (process, [f'`{claim.pattern}` matches 0 times' for claim in upv.CLAIMS[process]]),
                               ('pyproject.toml', ['the version classifiers are not one run of lines']),
                               ('.github/ISSUE_TEMPLATE/bug_report.md', ['the Python Version line matches 0 times'])):
            with self.subTest(path=path):
                self.assertEqual(upv.regenerate(path, 'x\n', FACTS), ('x\n', problems))
        self.assertEqual(len(upv.CLAIMS[process]), 2)


@unittest.skipUnless(_workflows.HAS_YAML, _workflows.NO_YAML)
class TestTheCommands(_Tree):
    """The command line, in a scratch repository with a local ``origin`` and a stand-in ``gh``."""

    def setUp(self) -> None:
        super().setUp()
        if os.name == 'nt':  # pragma: no cover
            self.skipTest('the stand-in gh is a POSIX script')
        self.status('3.16', 'bugfix')
        self.build('3.16.0')
        self.saved = self.tmp / 'sources'
        self.save()
        bin_dir = self.tmp / 'bin'
        bin_dir.mkdir()
        (bin_dir / 'gh.py').write_text(FAKE_GH, encoding='utf-8')
        launcher = bin_dir / 'gh'
        launcher.write_text(f'#!/bin/sh\nexec \'{sys.executable}\' "$(dirname "$0")/gh.py" "$@"\n', encoding='utf-8')
        launcher.chmod(0o755)
        self.state_path, self.log_path = self.tmp / 'gh-state.json', self.tmp / 'gh.log'
        self.state_path.write_text(json.dumps({'repo': REPO, 'open': []}), encoding='utf-8')
        self.output = self.tmp / 'github-output'
        self.env = {key: value for key, value in os.environ.items() if not key.startswith(('GITHUB_', 'GH_', 'GIT_'))}
        self.env.update(PATH=f'{bin_dir}{os.pathsep}{self.env.get("PATH", "")}', FAKE_GH_STATE=str(self.state_path),
                        FAKE_GH_LOG=str(self.log_path), GITHUB_REPOSITORY=REPO, GITHUB_OUTPUT=str(self.output),
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1', APP_SLUG=SLUG, APP_BOT_ID=BOT_ID)
        self.origin = self.tmp / 'origin.git'
        self.git(self.tmp, 'init', '--quiet', '--bare', '-b', 'main', str(self.origin))
        self.git(self.root, 'init', '--quiet', '-b', 'main')
        # No automatic maintenance in either, nor receive-pack's after a push to origin: a detached
        # repack can outlive the test and race its cleanup.
        for repo in (self.origin, self.root):
            for key, value in (('maintenance.auto', 'false'), ('maintenance.autoDetach', 'false'),
                               ('gc.auto', '0'), ('gc.autoDetach', 'false')):
                self.git(repo, 'config', key, value)
        self.git(self.origin, 'config', 'receive.autogc', 'false')
        self.git(self.root, 'remote', 'add', 'origin', str(self.origin))
        self.git(self.root, 'add', '-A')
        self.git(self.root, 'commit', '--quiet', '-m', 'the tree')
        self.git(self.root, 'push', '--quiet', 'origin', 'main')

    def save(self) -> None:
        """The sources, as ``update --sources`` reads them from :attr:`saved`."""
        self.saved.mkdir(exist_ok=True)
        for name, source in upv.SOURCES.items():
            value = self.sources[name]
            (self.saved / source.filename).write_text(value if source.kind == 'text' else json.dumps(value),
                                                      encoding='utf-8')

    def git(self, cwd: pathlib.Path, *argv: str) -> str:
        argv = ('-c', 'user.name=lorem', '-c', 'user.email=jarryshaw@icloud.com', *argv)
        return subprocess.run(['git', *argv], cwd=cwd, env=self.env, capture_output=True, text=True,  # nosec: B603
                              check=True, timeout=60).stdout

    def main(self, *argv: str, **env: str) -> tuple[int, str]:
        stdout = io.StringIO()
        with mock.patch.dict(os.environ, dict(self.env, **env), clear=True), contextlib.redirect_stdout(stdout):
            status = upv.main(list(argv), root=self.root)
        return status, stdout.getvalue()

    def outputs(self) -> dict[str, str]:
        text = self.output.read_text(encoding='utf-8') if self.output.exists() else ''
        self.output.unlink(missing_ok=True)
        return dict(line.split('=', 1) for line in text.splitlines())

    def gh_calls(self) -> list[list[str]]:
        if not self.log_path.exists():
            return []
        calls = [json.loads(line) for line in self.log_path.read_text(encoding='utf-8').splitlines()]
        self.log_path.unlink()
        return calls

    def update(self) -> tuple[int, str]:
        return self.main('update', '--sources', str(self.saved), '--out', str(self.tmp / 'proposal'),
                         '--proposal-branch', upv.BRANCH, '--github-output')

    def branch(self, message: str) -> None:
        """A commit on :data:`BRANCH` at ``origin``, on top of ``main``."""
        self.git(self.root, 'checkout', '--quiet', '-B', 'side', 'main')
        (self.root / 'side.txt').write_text(message, encoding='utf-8')
        self.git(self.root, 'add', 'side.txt')
        self.git(self.root, 'commit', '--quiet', '-m', message)
        self.git(self.root, 'push', '--quiet', '--force', 'origin', f'side:{upv.BRANCH}')
        self.git(self.root, 'checkout', '--quiet', 'main')

    def pre_receive(self, text: str) -> None:
        """``text`` as the scratch ``origin``'s ``pre-receive`` hook."""
        hook = self.origin / 'hooks' / 'pre-receive'
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(text, encoding='utf-8')
        hook.chmod(0o755)

    def published(self) -> str:
        """``update``, ``body`` and ``publish``, as a run with something to propose, :attr:`root` back on ``main``
        after; the proposal's fingerprint. Its pull request is open, as #7."""
        status, printed = self.update()
        self.assertEqual(status, 0, printed)
        fingerprint = self.outputs()['fingerprint']
        proposal = str(self.tmp / 'proposal')
        self.assertEqual(self.main('body', proposal, '--audit-outcome', 'success')[0], 0)
        status, printed = self.main('publish', proposal)
        self.assertEqual(status, 0, printed)
        self.git(self.root, 'reset', '--quiet', '--hard', 'HEAD~1')
        return fingerprint

    def rewrite(self, *argv: str, fix: bool = False) -> str:
        """``git <argv>`` on :data:`BRANCH` as ``origin`` holds it, by the owner rather than the App, a hand fix
        staged first if ``fix``, then force-pushed; the new tip."""
        self.git(self.root, 'fetch', '--quiet', 'origin')
        self.git(self.root, 'checkout', '--quiet', '-B', 'side', f'origin/{upv.BRANCH}')
        if fix:
            (self.root / 'side.txt').write_text('fixed by hand\n', encoding='utf-8')
            self.git(self.root, 'add', 'side.txt')
        self.git(self.root, *argv)
        self.git(self.root, 'push', '--quiet', '--force', 'origin', f'side:{upv.BRANCH}')
        self.git(self.root, 'checkout', '--quiet', 'main')
        return self.git(self.root, 'rev-parse', 'side').strip()

    def amend(self) -> str:
        """A fix amended into :data:`BRANCH`'s commit, its message and author kept; the new tip."""
        return self.rewrite('commit', '--quiet', '--amend', '--no-edit', fix=True)

    def move_main(self) -> None:
        """An unrelated commit on ``main``, pushed."""
        self.commit('later')
        self.git(self.root, 'push', '--quiet', 'origin', 'main')

    def move_tiers(self) -> None:
        """3.11 reaching end of life as well, so ``update`` proposes other tiers."""
        self.status('3.11', 'end-of-life')
        self.save()

    def tip(self) -> str:
        return self.git(self.origin, 'rev-parse', upv.BRANCH).strip()

    def test_each_note_is_annotated_at_its_kinds_level(self) -> None:
        """A held version is a notice; a warning and a hand edit are warnings."""
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            upv.annotate([{'kind': 'held', 'text': 'a'}, {'kind': 'warning', 'text': 'b'},
                          {'kind': 'manual', 'text': 'c'}])
        self.assertEqual(stdout.getvalue(), '::notice title=Python version tiers::a\n'
                                            '::warning title=Python version tiers::b\n'
                                            '::warning title=Python version tiers::c\n')

    def test_update_annotates_the_plans_notes(self) -> None:
        self.pypy('8.2.0rc1', '3.13.0', stable=False)
        self.save()
        with mock.patch.object(upv, 'annotate') as annotate:
            status, printed = self.update()
        self.assertEqual(status, 0, printed)
        notes = json.loads((self.tmp / 'proposal' / 'plan.json').read_text(encoding='utf-8'))['notes']
        self.assertEqual(notes, [{'kind': 'held', 'text': 'pypy3.13 (only in PyPy 8.2.0rc1, a pre-release) is a '
                                                          'pre-release, which no workflow runs, so it is not written'}])
        annotate.assert_called_once_with(notes)

    def test_update_writes_the_proposal_and_its_outputs(self) -> None:
        status, printed = self.update()
        self.assertEqual(status, 0, printed)
        outputs = self.outputs()
        self.assertEqual((outputs['changed'], outputs['publish']), ('true', 'true'))
        proposal = self.tmp / 'proposal'
        plan = json.loads((proposal / 'plan.json').read_text(encoding='utf-8'))
        self.assertEqual(outputs['fingerprint'], plan['fingerprint'])
        self.assertEqual(sorted(str(path.relative_to(proposal / 'files')) for path in (proposal / 'files').rglob('*')
                                if path.is_file()), sorted(plan['changed_files']))
        self.assertEqual(sorted(path.name for path in (proposal / 'sources').iterdir()),
                         sorted(source.filename for source in upv.SOURCES.values()))
        self.assertEqual((proposal / 'commit-message.txt').read_text(encoding='utf-8'), upv.commit_message(plan))
        self.assertIn('3.16: -- -> supported (python.org status `bugfix`)', printed)
        self.assertIn('\nlatest: 3.15 -> 3.16\n', printed)
        self.assertNotIn('\n+++ b/', printed)  # no --diff, so no diff
        self.assertIn('rulesets 30924138 and 30924141: add Compat Python 3.16', printed)
        self.assertIn(f'\n{len(plan["changed_files"])} file(s) to change: {" ".join(plan["changed_files"])}\n',
                      printed)
        # No --write, so the tree is as it was.
        self.assertEqual((self.root / upv.TIER_FILE).read_text(encoding='utf-8'), TIER_TEXT)
        status, printed = self.main('update', '--sources', str(self.saved), '--write', '--diff')
        self.assertEqual(status, 0, printed)
        self.assertIn('\n+"3.16" = { tier = "supported" }\n', printed)
        self.assertIn('\n "3.15" = { tier = "supported" }\n', printed)  # a kept line, as context
        self.assertFalse(self.output.exists())  # no --github-output, so no outputs
        self.assertIn('"3.16"', (self.root / upv.TIER_FILE).read_text(encoding='utf-8'))

    def test_update_names_each_check_run_it_renames(self) -> None:
        """A version moving to KTLO keeps its legs under new names, which ``update`` prints."""
        self.status('3.11', 'end-of-life')
        self.save()
        status, printed = self.main('update', '--sources', str(self.saved))
        self.assertEqual(status, 0, printed)
        self.assertIn('3.11: supported -> KTLO (end-of-life; setup-python builds it for `ubuntu-latest`)\n', printed)
        self.assertIn('\nrenamed: Compat Python 3.11 -> Compat Python 3.11 (KTLO)\n', printed)
        self.assertIn('\nrulesets 30924138 and 30924141: remove Compat Python 3.11\n', printed)

    def test_an_open_proposal_of_these_versions_is_not_pushed_again(self) -> None:
        self.update()
        fingerprint = self.outputs()['fingerprint']
        self.branch(f'ci(python): an earlier push\n\n{upv.TRAILER}: {fingerprint}')
        self.state_path.write_text(json.dumps({'repo': REPO, 'open': [5]}), encoding='utf-8')
        status, printed = self.update()
        self.assertEqual((status, self.outputs()['publish']), (0, 'false'), printed)
        self.assertIn('::notice title=Already proposed::', printed)
        # Closed, it is proposed afresh.
        self.state_path.write_text(json.dumps({'repo': REPO, 'open': []}), encoding='utf-8')
        status, printed = self.update()
        self.assertEqual((status, self.outputs()['publish']), (0, 'true'), printed)
        self.assertIn('::notice title=Proposing afresh::', printed)

    def test_a_branch_holding_a_hand_commit_is_refused_while_open(self) -> None:
        self.branch('a hand edit')
        self.state_path.write_text(json.dumps({'repo': REPO, 'open': [5]}), encoding='utf-8')
        status, printed = self.update()
        self.assertEqual((status, self.outputs()['publish']), (1, 'false'), printed)
        self.assertIn(f'::error title=Not overwriting {upv.BRANCH}::', printed)

    def test_a_hand_commit_fails_nothing_when_nothing_changed(self) -> None:
        """With nothing to propose no ``pr`` would start, so a hand edit on the open branch refuses nothing."""
        self.assertEqual(self.main('update', '--sources', str(self.saved), '--write')[0], 0)
        self.branch('a hand edit')
        self.state_path.write_text(json.dumps({'repo': REPO, 'open': [5]}), encoding='utf-8')
        status, printed = self.update()
        self.assertEqual((status, self.outputs()['changed']), (0, 'false'), printed)
        self.assertNotIn('latest:', printed)  # latest stays where it is
        self.assertNotIn('::error', printed)

    def test_the_proposals_read_from_the_branch(self) -> None:
        with mock.patch.dict(os.environ, self.env, clear=True):
            self.assertIsNone(upv.ahead(self.root, upv.BRANCH))
            self.branch(f'one\n\n{upv.TRAILER}: abc')
            tip, held = upv.ahead(self.root, upv.BRANCH)
        self.assertEqual((len(tip), held), (40, ['abc']))
        self.assertFalse(upv.foreign(held))
        self.assertTrue(upv.foreign(['abc', 'def']))
        self.assertTrue(upv.foreign([None]))
        # By committer, one another email committed proposes nothing (#193).
        with mock.patch.dict(os.environ, self.env, clear=True):
            self.assertEqual(upv.ahead(self.root, upv.BRANCH, committer='jarryshaw@icloud.com'), (tip, ['abc']))
            self.assertEqual(upv.proposed(self.root, upv.BRANCH, committer=APP_EMAIL), [None])

    def commit(self, name: str) -> None:
        (self.root / f'{name}.txt').write_text(name, encoding='utf-8')
        self.git(self.root, 'add', f'{name}.txt')
        self.git(self.root, 'commit', '--quiet', '-m', name)

    def test_a_merge_of_base_into_the_branch_is_left_out(self) -> None:
        """GitHub's "Update branch", or ``git merge main``, is neither a proposal nor a hand edit, and the proposal
        under it is kept; a merge of the branch's own commits is a hand edit, and counts."""
        self.branch(f'one\n\n{upv.TRAILER}: abc')
        self.commit('later')
        self.git(self.root, 'push', '--quiet', 'origin', 'main')
        self.git(self.root, 'checkout', '--quiet', 'side')
        self.git(self.root, 'merge', '--quiet', '--no-ff', '--no-edit', 'main')
        self.git(self.root, 'push', '--quiet', 'origin', f'side:{upv.BRANCH}')
        with mock.patch.dict(os.environ, self.env, clear=True):
            _, held = upv.ahead(self.root, upv.BRANCH)
        self.assertEqual(held, ['abc'])
        self.assertFalse(upv.foreign(held))
        self.git(self.root, 'checkout', '--quiet', '-b', 'topic')
        self.commit('topic')
        self.git(self.root, 'checkout', '--quiet', 'side')
        self.commit('own')
        self.git(self.root, 'merge', '--quiet', '--no-ff', '--no-edit', 'topic')
        self.git(self.root, 'push', '--quiet', 'origin', f'side:{upv.BRANCH}')
        self.git(self.root, 'checkout', '--quiet', 'main')
        with mock.patch.dict(os.environ, self.env, clear=True):
            _, held = upv.ahead(self.root, upv.BRANCH)
        self.assertCountEqual(held, ['abc', None, None, None])

    def test_a_fix_amended_into_its_commit_holds_the_branch(self) -> None:
        """#193: the amended commit keeps the trailer, but not the App's committer: once the tiers move, ``update``
        refuses, ``publish`` refuses too, and the fix stays."""
        fingerprint = self.published()
        amended = self.amend()
        log = self.git(self.origin, 'log', '-1', '--format=%ce%n%B', amended)
        self.assertEqual((log.partition('\n')[0], upv.proposal_of(log)), ('jarryshaw@icloud.com', fingerprint))
        self.move_tiers()
        status, printed = self.update()
        self.assertEqual((status, self.outputs()['publish']), (1, 'false'), printed)
        self.assertIn(f'::error title=Not overwriting {upv.BRANCH}::it holds commits this workflow did not make and '
                      f'proposes {fingerprint}, not these tiers', printed)
        proposal = str(self.tmp / 'proposal')
        self.main('body', proposal, '--audit-outcome', 'success')
        status, printed = self.main('publish', proposal)
        self.assertEqual(status, 1, printed)
        self.assertIn(f'::error title=Not overwriting {upv.BRANCH}::', printed)
        self.assertEqual(self.tip(), amended)

    def already_proposed_under(self, rewrite: Callable[[], str]) -> None:
        """The proposal's commit re-committed by ``rewrite`` under the owner, its trailer kept: with the tiers
        unchanged, ``update`` gives the notice, not a failure, and looks up no committer (#193)."""
        fingerprint = self.published()
        tip = rewrite()
        self.assertEqual(upv.proposal_of(self.git(self.origin, 'log', '-1', '--format=%B', tip)), fingerprint)
        self.gh_calls()
        status, printed = self.update()
        outputs = self.outputs()
        self.assertEqual((status, outputs['changed'], outputs['publish']), (0, 'true', 'false'), printed)
        self.assertIn(f'::notice title=Already proposed::{upv.BRANCH} already proposes these tiers', printed)
        self.assertNotIn('::error', printed)
        self.assertNotIn(['api', f'user/{BOT_ID}', '--jq', '.login'], self.gh_calls())
        self.assertEqual(self.tip(), tip)

    def test_an_amended_fix_under_unchanged_tiers_is_already_proposed(self) -> None:
        self.already_proposed_under(self.amend)

    def test_an_update_with_rebase_is_already_proposed_then_holds_the_branch(self) -> None:
        """GitHub's "Update with rebase" re-commits the proposal onto ``main`` under another committer, so once the
        tiers move it is not the App's (#193)."""
        def rebase() -> str:
            self.move_main()
            tip = self.rewrite('rebase', '--quiet', 'origin/main')
            self.assertEqual(self.git(self.origin, 'log', '-1', '--format=%ce', tip), 'jarryshaw@icloud.com\n')
            return tip
        self.already_proposed_under(rebase)
        self.move_tiers()
        status, printed = self.update()
        self.assertEqual((status, self.outputs()['publish']), (1, 'false'), printed)
        self.assertIn(f'::error title=Not overwriting {upv.BRANCH}::', printed)

    def test_an_update_branch_merge_is_still_left_out(self) -> None:
        """Committed by the owner, not the App, a merge of ``main`` is still neither a proposal nor a hand edit, by
        its parents, so the tiers moving are proposed over it (#193)."""
        self.published()
        self.move_main()
        self.rewrite('merge', '--quiet', '--no-ff', '--no-edit', 'origin/main')
        status, printed = self.update()
        outputs = self.outputs()
        self.assertEqual((status, outputs['changed'], outputs['publish']), (0, 'true', 'false'), printed)
        self.assertIn('::notice title=Already proposed::', printed)
        self.move_tiers()
        status, printed = self.update()
        self.assertEqual((status, self.outputs()['publish']), (0, 'true'), printed)
        self.assertNotIn('::error', printed)
        proposal = str(self.tmp / 'proposal')
        self.main('body', proposal, '--audit-outcome', 'success')
        status, printed = self.main('publish', proposal)
        self.assertEqual(status, 0, printed)
        self.assertEqual(self.git(self.origin, 'rev-parse', f'{upv.BRANCH}~1'),
                         self.git(self.origin, 'rev-parse', 'main'))

    def test_its_own_commit_is_known_by_its_trailer_and_the_apps_committer(self) -> None:
        """``update`` has no App token, so it reads the App's committer from the bot's user id (#193)."""
        self.published()
        self.assertEqual(self.git(self.origin, 'log', '-1', '--format=%cn <%ce>', upv.BRANCH),
                         f'{SLUG}[bot] <{APP_EMAIL}>\n')
        self.move_tiers()
        self.gh_calls()
        status, printed = self.update()
        outputs = self.outputs()
        self.assertEqual((status, outputs['changed'], outputs['publish']), (0, 'true', 'true'), printed)
        self.assertNotIn('::error', printed)
        self.assertIn(['api', f'user/{BOT_ID}', '--jq', '.login'], self.gh_calls())

    def test_a_failed_bot_lookup_fails_update_only_where_a_commit_needs_it(self) -> None:
        """No branch, or one already proposing these tiers, needs no committer, so ``gh api`` failing fails nothing
        there; under its one commit proposing other tiers it fails the run by name (#193)."""
        refused = ['api', f'user/{BOT_ID}']
        self.state_path.write_text(json.dumps({'repo': REPO, 'open': [], 'refused': [refused]}), encoding='utf-8')
        self.published()
        status, printed = self.update()
        self.assertEqual((status, self.outputs()['publish']), (0, 'false'), printed)
        self.assertIn('::notice title=Already proposed::', printed)
        self.assertNotIn([*refused, '--jq', '.login'], self.gh_calls())
        self.move_tiers()
        status, printed = self.update()
        self.assertEqual(status, 1, printed)
        self.assertIn(f'::error title=Cannot update the Python version tiers::RuntimeError: gh api user/{BOT_ID} '
                      f'exited 1: stand-in gh refuses api user/{BOT_ID}', printed)

    def test_the_branch_is_read_by_trailer_then_by_the_apps_committer(self) -> None:
        """#193: ``app_committer`` is looked up, and the branch read again by it, only where the open pull request's
        branch holds one commit, whose trailer proposes other tiers; the error names what it proposes."""
        self.update()
        fingerprint = self.outputs()['fingerprint']
        bare, committed = mock.call(self.root, upv.BRANCH), mock.call(self.root, upv.BRANCH, committer=APP_EMAIL)
        other = 'fedcba9876543210'
        for committer, reads, opened, status, publish, calls in (
                (APP_EMAIL, [None], [], 0, 'true', [bare]),
                (APP_EMAIL, [[other]], [], 0, 'true', [bare]),
                (APP_EMAIL, [[fingerprint]], ['7'], 0, 'false', [bare]),
                (APP_EMAIL, [[None, other]], ['7'], 1, 'false', [bare]),
                (APP_EMAIL, [[other], [None]], ['7'], 1, 'false', [bare, committed]),
                (APP_EMAIL, [[other], [other]], ['7'], 0, 'true', [bare, committed]),
                (None, [[other]], ['7'], 0, 'true', [bare])):
            with self.subTest(committer=committer, reads=reads, opened=opened):
                read = mock.Mock(side_effect=reads)
                lookup = mock.Mock(return_value=committer)
                with (mock.patch.object(upv, 'app_committer', lookup), mock.patch.object(upv, 'proposed', read),
                      mock.patch.object(upv, 'open_pull_requests', return_value=opened)):
                    found, printed = self.update()
                self.assertEqual((found, self.outputs()['publish']), (status, publish), printed)
                self.assertEqual(read.call_args_list, calls)
                self.assertEqual(lookup.call_count, int(reads[0] == [other] and bool(opened)))
                if status:
                    self.assertIn(f'and proposes {other}, not these tiers', printed)

    def test_the_open_pull_requests_are_this_repositorys_into_base(self) -> None:
        """Listed by the repository, the bot's branch, the base and the state, a fork's branch of that name left
        out: no other pull request into ``main`` is the bot's to edit."""
        self.state_path.write_text(json.dumps({'repo': REPO, 'open': [5]}), encoding='utf-8')
        with mock.patch.dict(os.environ, self.env, clear=True):
            self.assertEqual(upv.open_pull_requests(upv.BRANCH), ['5'])
        self.assertEqual(self.gh_calls(), [
            ['pr', 'list', '--repo', REPO, '--head', 'bot/python-versions', '--base', 'main', '--state', 'open',
             '--json', 'number,isCrossRepository', '--jq', '.[] | select(.isCrossRepository | not) | .number']])

    def test_publish_pushes_the_branch_and_opens_then_updates_its_pull_request(self) -> None:
        self.update()
        proposal = str(self.tmp / 'proposal')
        self.assertEqual(self.main('body', proposal, '--audit-outcome', 'success',
                                   '--run-url', 'https://example.com/run')[0], 0)
        self.gh_calls()
        status, printed = self.main('publish', proposal)
        self.assertEqual(status, 0, printed)
        calls = self.gh_calls()
        # No branch yet, so nothing to recreate: one list, then the create.
        self.assertEqual([call[:2] for call in calls], [['pr', 'list'], ['pr', 'create']])
        title = json.loads((self.tmp / 'proposal' / 'plan.json').read_text(encoding='utf-8'))['title']
        body = str(self.tmp / 'proposal' / 'pr-body.md')
        self.assertEqual(calls[-1], ['pr', 'create', '--repo', REPO, '--base', upv.BASE, '--head', upv.BRANCH,
                                     '--title', title, '--body-file', body])
        self.assertIn(f'::notice title=Opened the proposal::https://github.com/{REPO}/pull/7\n', printed)
        log = self.git(self.origin, 'log', '-1', '--format=%an <%ae>%n%B', upv.BRANCH)
        self.assertTrue(log.startswith(f'{SLUG}[bot] <{BOT_ID}+{SLUG}[bot]@users.noreply.github.com>\n'
                                       'ci(python): 3.16 joins the supported tier'), log)
        self.assertEqual(upv.proposal_of(log), json.loads((self.tmp / 'proposal' / 'plan.json').read_text(
            encoding='utf-8'))['fingerprint'])
        self.assertEqual(self.git(self.origin, 'rev-parse', 'main'), self.git(self.root, 'rev-parse', 'HEAD~1'))
        # Again, on the same tree with its pull request open: an edit, not a second pull request.
        self.git(self.root, 'reset', '--quiet', '--hard', 'HEAD~1')
        status, printed = self.main('publish', proposal)
        self.assertEqual(status, 0, printed)
        calls = self.gh_calls()
        self.assertEqual([call[:2] for call in calls], [['pr', 'list'], ['pr', 'list'], ['pr', 'edit']])
        self.assertEqual(calls[-1], ['pr', 'edit', '7', '--repo', REPO, '--title', title, '--body-file', body])
        self.assertIn('::notice title=Updated the proposal::pull request #7\n', printed)
        # A checkout already holding the proposal commits nothing.
        status, printed = self.main('publish', proposal)
        self.assertEqual((status, self.gh_calls()), (0, []))
        self.assertIn('::notice title=Nothing to propose::', printed)

    def test_publish_leaves_out_a_bot_id_that_is_no_user_id(self) -> None:
        """Unset, empty as the workflow passes an unset ``RELEASE_APP_BOT_ID``, or not a number."""
        self.update()
        proposal = str(self.tmp / 'proposal')
        self.main('body', proposal, '--audit-outcome', 'success')
        del self.env['APP_BOT_ID']
        for env in ({}, {'APP_BOT_ID': ''}, {'APP_BOT_ID': 'Iv23example'}):
            with self.subTest(bot_id=env.get('APP_BOT_ID')):
                status, printed = self.main('publish', proposal, **env)
                self.assertEqual(status, 0, printed)
                self.assertEqual(self.git(self.origin, 'rev-parse', upv.BRANCH),
                                 self.git(self.root, 'rev-parse', 'HEAD'), "not this run's commit")
                self.assertEqual(self.git(self.origin, 'log', '-1', '--format=%an <%ae>', upv.BRANCH),
                                 f'{SLUG}[bot] <{SLUG}[bot]@users.noreply.github.com>\n')
                self.git(self.root, 'reset', '--quiet', '--hard', 'HEAD~1')

    def test_publish_recreates_a_branch_whose_pull_request_closed(self) -> None:
        self.update()
        proposal = str(self.tmp / 'proposal')
        self.main('body', proposal, '--audit-outcome', 'success')
        self.branch('a hand edit, merged or closed since')
        status, printed = self.main('publish', proposal)
        self.assertEqual(status, 0, printed)
        self.assertIn(f'::notice title=Recreating {upv.BRANCH}::', printed)
        self.assertEqual([call[:2] for call in self.gh_calls()], [['pr', 'list'], ['pr', 'list'], ['pr', 'create']])
        # The hand edit is gone: the branch is one commit on main.
        main = self.git(self.origin, 'rev-parse', 'main')
        self.assertEqual(self.git(self.origin, 'rev-parse', f'{upv.BRANCH}~1'), main)
        self.assertNotIn('side.txt', self.git(self.origin, 'ls-tree', '--name-only', upv.BRANCH))

    def test_publish_recreates_a_branch_a_workflows_refusal_stops_moving(self) -> None:
        """Its pull request open, a push refused for the workflows permission deletes the branch under the lease and
        pushes it afresh, which closes that pull request, so a new one opens."""
        self.update()
        proposal = str(self.tmp / 'proposal')
        self.main('body', proposal, '--audit-outcome', 'success')
        self.assertEqual(self.main('publish', proposal)[0], 0)
        tip = self.git(self.origin, 'rev-parse', upv.BRANCH).strip()
        self.git(self.root, 'reset', '--quiet', '--hard', 'HEAD~1')
        script = self.tmp / 'pre-receive.py'
        script.write_text(REFUSING_HOOK, encoding='utf-8')
        self.pre_receive(f"#!/bin/sh\nexec '{sys.executable}' '{script}' '{upv.BRANCH}' '{self.state_path}'\n")
        self.gh_calls()
        with mock.patch.object(upv, 'git', wraps=upv.git) as git:
            # Another date, so this run's commit is not the branch's and the push would move it.
            status, printed = self.main('publish', proposal, GIT_COMMITTER_DATE='2001-01-01T00:00:00Z')
        self.assertEqual(status, 0, printed)
        self.assertIn(f'::warning title=Recreating {upv.BRANCH}::', printed)
        lease = f'--force-with-lease=refs/heads/{upv.BRANCH}:'
        self.assertEqual([call.args[1:] for call in git.call_args_list if call.args[1] == 'push'], [
            ('push', lease + tip, 'origin', f'HEAD:refs/heads/{upv.BRANCH}'),
            ('push', lease + tip, 'origin', f':refs/heads/{upv.BRANCH}'),
            ('push', lease, 'origin', f'HEAD:refs/heads/{upv.BRANCH}')])
        self.assertEqual([call[:2] for call in self.gh_calls()], [['pr', 'list'], ['pr', 'list'], ['pr', 'create']])
        self.assertEqual(self.git(self.origin, 'rev-parse', upv.BRANCH), self.git(self.root, 'rev-parse', 'HEAD'))
        self.assertEqual(self.git(self.origin, 'rev-parse', f'{upv.BRANCH}~1'),
                         self.git(self.origin, 'rev-parse', 'main'))

    def test_publish_fails_on_any_other_refused_push(self) -> None:
        """A push refused for anything but the workflows permission fails the run, and no pull request is
        listed, edited or opened."""
        self.update()
        proposal = str(self.tmp / 'proposal')
        self.main('body', proposal, '--audit-outcome', 'success')
        self.pre_receive(STALE_HOOK)
        self.gh_calls()
        status, printed = self.main('publish', proposal)
        self.assertEqual(status, 1, printed)
        self.assertIn('RuntimeError: git push exited 1', printed)
        self.assertEqual(self.gh_calls(), [])

    def test_publish_fails_on_any_other_refused_push_to_the_open_branch(self) -> None:
        """The branch there with its pull request open, a push refused for anything but the workflows permission
        fails the run too: the branch is not deleted and pushed afresh, which would close that pull request."""
        self.update()
        proposal = str(self.tmp / 'proposal')
        self.main('body', proposal, '--audit-outcome', 'success')
        self.assertEqual(self.main('publish', proposal)[0], 0)
        tip = self.git(self.origin, 'rev-parse', upv.BRANCH)
        self.git(self.root, 'reset', '--quiet', '--hard', 'HEAD~1')
        self.pre_receive(STALE_HOOK)
        self.gh_calls()
        # Another date, so this run's commit is not the branch's and the push would move it.
        status, printed = self.main('publish', proposal, GIT_COMMITTER_DATE='2001-01-01T00:00:00Z')
        self.assertEqual(status, 1, printed)
        self.assertIn('RuntimeError: git push exited 1', printed)
        self.assertNotIn('Recreating', printed)
        self.assertEqual([call[:2] for call in self.gh_calls()], [['pr', 'list']])
        self.assertEqual(self.git(self.origin, 'rev-parse', upv.BRANCH), tip)
        self.assertEqual(json.loads(self.state_path.read_text(encoding='utf-8'))['open'], [7])

    def test_publish_fails_where_gh_fails(self) -> None:
        """A ``gh pr create`` or ``gh pr edit`` that exits non-zero fails the run, rather than reading as a pull
        request opened at an empty URL, or one updated."""
        self.update()
        proposal = str(self.tmp / 'proposal')
        self.main('body', proposal, '--audit-outcome', 'success')
        for command, state, notice in (('pr create', {'open': []}, 'Opened the proposal'),
                                       ('pr edit', {'open': [7]}, 'Updated the proposal')):
            with self.subTest(command=command):
                self.state_path.write_text(json.dumps(dict(state, repo=REPO, refused=[command.split()])),
                                           encoding='utf-8')
                status, printed = self.main('publish', proposal)
                self.assertEqual(status, 1, printed)
                self.assertIn(f'::error title=Cannot publish the Python version tiers::RuntimeError: gh {command} '
                              f'exited 1: stand-in gh refuses {command}', printed)
                self.assertNotIn(notice, printed)
                self.assertEqual(self.gh_calls()[-1][:2], command.split())
                self.git(self.root, 'reset', '--quiet', '--hard', 'HEAD~1')

    def test_publish_refuses_a_hand_commit_and_a_file_it_does_not_write(self) -> None:
        self.update()
        proposal = self.tmp / 'proposal'
        self.branch('a hand edit')
        self.state_path.write_text(json.dumps({'repo': REPO, 'open': [5]}), encoding='utf-8')
        status, printed = self.main('publish', str(proposal))
        self.assertEqual(status, 1, printed)
        self.assertIn(f'::error title=Not overwriting {upv.BRANCH}::', printed)
        plan = json.loads((proposal / 'plan.json').read_text(encoding='utf-8'))
        for path in ('.github/workflows/unit-tests.yml', 'setup.py'):
            (proposal / 'plan.json').write_text(json.dumps(dict(plan, changed_files=[path])), encoding='utf-8')
            with self.subTest(path=path):
                status, printed = self.main('publish', str(proposal))
                self.assertEqual(status, 1)
                self.assertIn('::error title=Cannot publish the Python version tiers::ValueError: '
                              f'{path!r} is not a file this script writes', printed)
        (proposal / 'plan.json').write_text(json.dumps(plan), encoding='utf-8')
        status, printed = self.main('publish', str(proposal), APP_SLUG='not a slug')
        self.assertEqual(status, 1)
        self.assertIn("APP_SLUG 'not a slug' is not an App slug", printed)
        del self.env['APP_SLUG']
        status, printed = self.main('publish', str(proposal))
        self.assertEqual(status, 1)
        self.assertIn("APP_SLUG '' is not an App slug", printed)

    def test_body_needs_the_audit_outcome(self) -> None:
        """The workflow passes the audit step's outcome; a body without one would say an audit passed that never
        ran."""
        self.update()
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
            self.main('body', str(self.tmp / 'proposal'), '--run-url', 'https://example.com/run')
        self.assertEqual(raised.exception.code, 2)
        self.assertIn('the following arguments are required: --audit-outcome', stderr.getvalue())
        self.assertFalse((self.tmp / 'proposal' / 'pr-body.md').exists())

    def test_body_with_no_run_url_names_the_run_without_a_link(self) -> None:
        self.update()
        status, printed = self.main('body', str(self.tmp / 'proposal'), '--audit-outcome', 'success')
        self.assertEqual(status, 0, printed)
        body = (self.tmp / 'proposal' / 'pr-body.md').read_text(encoding='utf-8')
        self.assertIn('The weekly Python Versions run recomputed', body)
        self.assertNotIn('[Python Versions run](', body)

    def test_an_audit_log_not_in_utf_8_is_still_read(self) -> None:
        self.update()
        log = self.tmp / 'audit.log'
        log.write_bytes(b'FAIL: test_x (tests.project.test_ci_python_versions.TestY.test_x) caf\xe9\n')
        status, _ = self.main('body', str(self.tmp / 'proposal'), '--audit-outcome', 'failure',
                              '--audit-log', str(log), '--run-url', 'https://example.com/run')
        self.assertEqual(status, 0)
        self.assertIn('- `tests.project.test_ci_python_versions.TestY.test_x`',
                      (self.tmp / 'proposal' / 'pr-body.md').read_text(encoding='utf-8'))

    def test_the_body_fills_the_template(self) -> None:
        self.update()
        log = self.tmp / 'audit.log'
        # A test failing in two subtests is one failure.
        log.write_text('FAIL: test_x (tests.project.test_ci_python_versions.TestY.test_x) (case=1)\n'
                       'FAIL: test_x (tests.project.test_ci_python_versions.TestY.test_x) (case=2)\n'
                       'ERROR: test_z (tests.project.test_ci_python_versions.FloorTest)\n', encoding='utf-8')
        summary = self.tmp / 'summary.md'
        status, _ = self.main('body', str(self.tmp / 'proposal'), '--audit-outcome', 'failure',
                              '--audit-log', str(log), '--run-url', 'https://example.com/run',
                              GITHUB_STEP_SUMMARY=str(summary))
        self.assertEqual(status, 0)
        body = (self.tmp / 'proposal' / 'pr-body.md').read_text(encoding='utf-8')
        # The run's summary is the title, then the body's description.
        title = json.loads((self.tmp / 'proposal' / 'plan.json').read_text(encoding='utf-8'))['title']
        written = summary.read_text(encoding='utf-8')
        self.assertTrue(written.startswith(f'## {title}\n\nThe weekly [Python Versions run](https://example.com/run) '),
                        written[:200])
        self.assertIn(written.removeprefix(f'## {title}\n\n').rstrip('\n'), body)
        self.assertIn('- [x] `ci`', body)
        self.assertEqual(body.count('- [x]'), 1)
        self.assertIn('`python -m unittest discover -s tests -t . -v` passes, and a test case covers the change -- '
                      'not run; the audit failed (below)', body)
        self.assertNotIn('Explanation of your *pull request*', body)
        self.assertIn('| `3.16` | -- | supported | python.org status `bugfix` |', body)
        self.assertIn(f'**Before merging, edit rulesets {RULESETS}**', body)
        self.assertIn('- add `Compat Python 3.16`', body)
        self.assertEqual(body.count('- `tests.project.test_ci_python_versions.TestY.test_x`'), 1)
        self.assertIn('- `tests.project.test_ci_python_versions.FloorTest.test_z`', body)

    def test_the_report_names_what_became_of_the_proposal(self) -> None:
        self.update()
        plan = self.tmp / 'proposal' / 'plan.json'
        base = {'UPDATE': 'success', 'CHANGED': 'true', 'PUBLISH': 'true', 'AUDIT': 'success', 'APP': 'true',
                'ON_MAIN': 'true'}
        cases = (
            ({}, 'success', '- Pull request: the `pr` job opens or updates it'),
            ({'AUDIT': 'failure'}, 'warning', '- Audit: failure'),
            ({'APP': 'false'}, 'warning', '`vars.RELEASE_APP_CLIENT_ID` is unset'),
            ({'ON_MAIN': 'false'}, 'success', 'this run is not on `main`'),
            ({'PUBLISH': 'false'}, 'success', f'`{upv.BRANCH}` already proposes these versions'),
            ({'CHANGED': 'false', 'PUBLISH': 'false'}, 'success', 'none needed, as nothing changed'),
            ({'UPDATE': 'failure'}, 'success', 'as Recompute the Python versions failed'),
        )
        report = self.tmp / 'report' / 'report.md'
        for change, status, needle in cases:
            with self.subTest(change=change):
                self.assertEqual(self.main('report', str(plan), str(report), **dict(base, **change))[0], 0)
                self.assertEqual(self.outputs()['status'], status)
                text = report.read_text(encoding='utf-8')
                self.assertTrue(text.startswith('### Python Versions\n\n- Versions moved:\n  - `3.16`: -- -> '
                                                'supported (python.org status `bugfix`)\n  - `latest`: 3.15 -> 3.16\n'))
                self.assertIn(f'- Rulesets {RULESETS}, by hand: add `Compat Python 3.16`', text)
                self.assertIn(needle, text)
        # Run by hand, with no $GITHUB_OUTPUT, it writes the report and no output.
        self.assertEqual(self.main('report', str(plan), str(report), GITHUB_OUTPUT='', **base)[0], 0)
        self.main('report', str(self.tmp / 'missing.json'), str(report), UPDATE='failure')
        self.assertEqual(self.outputs()['status'], 'success')
        self.assertIn('- Versions: not computed, as the job stopped first', report.read_text(encoding='utf-8'))
        manual = {'changes': [], 'latest': ['3.15', '3.15'], 'changed_files': [], 'required': {'add': [], 'remove': []},
                  'notes': [{'kind': 'manual', 'text': 'SECURITY.md: a problem'}]}
        text, warned = upv.render_report(manual, dict(base, CHANGED='false'))
        self.assertTrue(warned)
        self.assertIn('- Versions: unchanged\n- manual: SECURITY.md: a problem\n', text)

    def test_legs_read_through_no_output_of_the_script_are_one_error(self) -> None:
        """Each way the compatibility legs' matrix ends at no output of the script stops ``update`` by name."""
        path = self.root / upv.WORKFLOW_DIR / upv.REQUIRED_JOB[0]
        text = path.read_text(encoding='utf-8')
        read = 'compatibility: ${{ steps.read.outputs.compatibility }}'
        cases = {
            'a job output read through fromJSON': (read,
                                                   'compatibility: ${{ fromJSON(steps.read.outputs.compatibility) }}'),
            'a job output that is no expression': (read, 'compatibility: steps.read.outputs.compatibility'),
            'a step running another command': (f'run: {upv.SCRIPT_STEP}', 'run: python3 util/python_versions.py'),
        }
        for label, (old, new) in cases.items():
            with self.subTest(case=label):
                self.assertEqual(text.count(old), 1)
                path.write_text(text.replace(old, new), encoding='utf-8')
                status, printed = self.main('update', '--sources', str(self.saved))
                self.assertEqual((status, printed), (1, '::error title=Cannot update the Python version tiers::'
                                                        f'ValueError: {NO_MATRIX}\n'))

    def test_a_command_is_required(self) -> None:
        with self.assertRaises(SystemExit) as caught, contextlib.redirect_stderr(io.StringIO()):
            self.main()
        self.assertEqual(caught.exception.code, 2)

    def test_a_failure_is_one_error_and_exit_1(self) -> None:
        status, printed = self.main('update', '--sources', str(self.tmp / 'nowhere'))
        self.assertEqual(status, 1)
        self.assertRegex(printed, r'^::error title=Cannot update the Python version tiers::FileNotFoundError: ')
        status, printed = self.main('update', '--sources', str(self.saved), '--github-output', GITHUB_OUTPUT='')
        self.assertEqual(status, 1)
        self.assertIn('--github-output needs $GITHUB_OUTPUT', printed)


class TestTheGitAndGhChecks(unittest.TestCase):
    """git, ``git ls-remote`` and ``gh`` exiting non-zero, and a ``$GITHUB_REPOSITORY`` naming no repository, are
    each refused by name, with stand-ins for git and ``gh`` on ``PATH``. Unchecked, a failed git command would
    pass for done, and a failed ``gh pr create`` for a pull request opened at an empty URL."""

    def setUp(self) -> None:
        if os.name == 'nt':  # pragma: no cover
            self.skipTest('the stand-ins are POSIX scripts')
        self.tmp = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(prefix='lorem-137-')))
        bin_dir = self.tmp / 'bin'
        bin_dir.mkdir()
        (bin_dir / 'git.py').write_text(FAKE_GIT, encoding='utf-8')
        for name, text in (('git', f'#!/bin/sh\nexec \'{sys.executable}\' "$(dirname "$0")/git.py" "$@"\n'),
                           ('gh', '#!/bin/sh\necho "stand-in gh refuses $1 $2" >&2\nexit 3\n')):
            (bin_dir / name).write_text(text, encoding='utf-8')
            (bin_dir / name).chmod(0o755)
        self.env = {key: value for key, value in os.environ.items() if not key.startswith(('GITHUB_', 'GH_', 'GIT_'))}
        self.env['PATH'] = f'{bin_dir}{os.pathsep}{self.env.get("PATH", "")}'

    def environ(self, **env: str) -> Any:
        return mock.patch.dict(os.environ, dict(self.env, **env), clear=True)

    def test_a_failed_git_command_is_refused_by_name(self) -> None:
        """Where it is checked, as by default; unchecked, its exit status is the caller's to read."""
        with self.environ(FAKE_GIT_FAIL='rev-parse:3'):
            with self.assertRaisesRegex(RuntimeError, '^git rev-parse HEAD exited 3: stand-in git refuses rev-parse$'):
                upv.git(self.tmp, 'rev-parse', 'HEAD')
            self.assertEqual(upv.git(self.tmp, 'rev-parse', 'HEAD', check=False).returncode, 3)

    def test_a_failed_ls_remote_is_refused_by_name(self) -> None:
        """Exit status 2 is no such branch; any other, as 128 where ``origin`` cannot be read, fails the run."""
        with self.environ(FAKE_GIT_FAIL='ls-remote:128'):
            with self.assertRaisesRegex(RuntimeError, '^git ls-remote exited 128: stand-in git refuses ls-remote$'):
                upv.ahead(self.tmp, upv.BRANCH)
        with self.environ(FAKE_GIT_FAIL='ls-remote:2'):
            self.assertIsNone(upv.ahead(self.tmp, upv.BRANCH))

    def test_a_failed_gh_command_is_refused_by_name(self) -> None:
        with self.environ(), self.assertRaisesRegex(RuntimeError, '^gh pr create exited 3: stand-in gh refuses pr '
                                                                  'create$'):
            upv.gh('pr', 'create', '--repo', REPO)

    def test_a_repository_that_names_none_is_refused_by_name(self) -> None:
        for env in ({}, {'GITHUB_REPOSITORY': 'x'}, {'GITHUB_REPOSITORY': 'a/b/c'}):
            repo = env.get('GITHUB_REPOSITORY', '')
            with (self.subTest(repo=repo), self.environ(**env),
                  self.assertRaisesRegex(RuntimeError, '^' + re.escape(f'$GITHUB_REPOSITORY {repo!r} names no '
                                                                       'repository') + '$')):
                upv.repository()
        with self.environ(GITHUB_REPOSITORY=REPO):
            self.assertEqual(upv.repository(), REPO)


class TestTheAppCommitter(unittest.TestCase):
    """#193: the email the release App commits under, which ``publish`` builds from its slug and bot id and
    ``update``, with no App token, from the bot id alone, by ``gh``'s lookup of the bot's login."""

    def test_the_bot_id_names_the_noreply_email_and_its_absence_falls_back(self) -> None:
        """As :file:`util/issue_pr_kinds.py`'s ``--publish`` builds it."""
        self.assertEqual(upv.app_email(SLUG, BOT_ID), APP_EMAIL)
        for bot_id in ('', 'x42'):
            with self.subTest(bot_id=bot_id):
                self.assertEqual(upv.app_email(SLUG, bot_id), f'{SLUG}[bot]@users.noreply.github.com')

    def test_update_reads_the_bots_login_by_its_id(self) -> None:
        with (mock.patch.dict(os.environ, {'APP_BOT_ID': BOT_ID}),
              mock.patch.object(upv, 'gh', return_value=f'{SLUG}[bot]\n') as gh):
            self.assertEqual(upv.app_committer(), APP_EMAIL)
        self.assertEqual(gh.call_args_list, [mock.call('api', f'user/{BOT_ID}', '--jq', '.login')])

    def test_with_no_bot_id_only_the_trailer_counts(self) -> None:
        """``vars.RELEASE_APP_BOT_ID`` unset reads as empty; nothing is looked up."""
        for bot_id in (None, '', 'abc'):
            with self.subTest(bot_id=bot_id), mock.patch.dict(os.environ), mock.patch.object(upv, 'gh') as gh:
                os.environ.pop('APP_BOT_ID', None)
                if bot_id is not None:
                    os.environ['APP_BOT_ID'] = bot_id
                self.assertIsNone(upv.app_committer())
                self.assertEqual(gh.call_args_list, [])

    def test_a_login_that_is_no_app_bot_is_refused_by_name(self) -> None:
        for login in ('octocat', '[bot]', 'a b[bot]', ''):
            with (self.subTest(login=login), mock.patch.dict(os.environ, {'APP_BOT_ID': BOT_ID}),
                  mock.patch.object(upv, 'gh', return_value=login + '\n'),
                  self.assertRaisesRegex(ValueError,
                                         '^' + re.escape(f'user {BOT_ID} is {login!r}, not an App bot') + '$')):
                upv.app_committer()


class TestFetching(unittest.TestCase):
    """:func:`fetch`, with :mod:`requests` stood in for."""

    def test_fetch_retries_then_names_the_source(self) -> None:
        calls = []

        class Response:  # pylint: disable=too-few-public-methods
            content = b'{}'

            @staticmethod
            def raise_for_status() -> None:
                calls.append('status')
                if len(calls) < 2:
                    raise OSError('503')

        requests = mock.Mock(get=mock.Mock(return_value=Response()))
        with mock.patch.dict(sys.modules, requests=requests), mock.patch.object(upv.time, 'sleep'):
            self.assertEqual(upv.fetch('pypy'), '{}')
            calls.clear()
            Response.raise_for_status = staticmethod(mock.Mock(side_effect=OSError('down')))
            with self.assertRaisesRegex(OSError, r'^https://downloads\.python\.org/pypy/versions\.json: down$'):
                upv.fetch('pypy')
        self.assertEqual(requests.get.call_args.kwargs['headers'], {'User-Agent': 'lorem cron-python-versions (#137)'})
        self.assertGreater(requests.get.call_args.kwargs['timeout'], 0, 'requests waits forever without one')

    def test_fetch_tries_as_many_times_as_it_is_given(self) -> None:
        """And waits longer before each try."""
        requests = mock.Mock(get=mock.Mock(side_effect=OSError('down')))
        with mock.patch.dict(sys.modules, requests=requests), mock.patch.object(upv.time, 'sleep') as sleep:
            with self.assertRaises(OSError):
                upv.fetch('pypy', attempts=2)
        self.assertEqual(requests.get.call_count, 2)
        self.assertEqual(sleep.call_args_list, [mock.call(5)])
        requests.get.reset_mock()
        with mock.patch.dict(sys.modules, requests=requests), mock.patch.object(upv.time, 'sleep') as sleep:
            with self.assertRaises(OSError):
                upv.fetch('pypy')
        self.assertEqual(requests.get.call_count, 3)
        self.assertEqual(sleep.call_args_list, [mock.call(5), mock.call(10)])

    def test_with_no_directory_every_source_is_fetched(self) -> None:
        with mock.patch.object(upv, 'fetch', side_effect=lambda name: f'{name} text'):
            self.assertEqual(upv.read_sources(), {name: f'{name} text' for name in upv.SOURCES})


if __name__ == '__main__':
    unittest.main()
