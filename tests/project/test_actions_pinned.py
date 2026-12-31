# -*- coding: utf-8 -*-
"""#137: every action the workflows run is pinned to a commit.

A tag or a branch is a reference the action's owner can move, so ``uses:
owner/repo@v4`` runs whatever that reference names on the day of the run. Each
``uses:`` outside this repository therefore names a full commit and carries the
release that commit is as a trailing comment::

    uses: actions/checkout@<40-hex sha> # v7.0.1

which is the form Dependabot's ``github-actions`` ecosystem rewrites on a bump,
commit and comment together. A local ``./`` reference and a ``docker://`` image
are not actions fetched by tag, so they are left alone.

The check reads the raw text of every workflow under :file:`.github/workflows`, and
of any composite action under :file:`.github`, since YAML drops the comment, so a
file added there is held to it. The source distribution ships no :file:`.github/`,
so each test reading it skips there; the one parsing the workflows skips without
PyYAML too.

"""

from __future__ import annotations

#: Test tier (#172): reads every workflow's text, a question about the tree.
__tier__ = 'LATEST'

import pathlib
import re
import tempfile
import unittest
from unittest import mock

from tests import _workflows
from tests.project.test_workflow_hardening import paths

#: Every ``uses:`` key, quoted or not, with whatever follows it on the line.
USES = re.compile(r'''(?m)^\s*(?:-\s+)?uses:\s*(?P<ref>['"]?[^\s'"#]+['"]?)(?P<rest>.*)$''')
#: What must follow a non-local reference's ``@``: a commit, then its version.
PIN = re.compile(r'[0-9a-f]{40}')
COMMENT = re.compile(r'\s+# v\d[\w.-]*\s*')


def files() -> list[pathlib.Path]:
    """Every workflow and any composite action, or the caller skipped where :file:`.github/` is missing."""
    found = paths()
    for name in ('action.yml', 'action.yaml'):
        found.extend(sorted(_workflows.WORKFLOWS.parent.rglob(name)))
    return found


def unpinned(text: str) -> list[str]:
    """Each non-local ``uses:`` line of ``text`` not pinned to a commit with a version comment."""
    bad = []
    for match in USES.finditer(text):
        ref = match['ref'].strip('\'"')
        if ref.startswith(('./', 'docker://')):
            continue
        _, _, version = ref.partition('@')
        if PIN.fullmatch(version) is None or COMMENT.fullmatch(match['rest']) is None:
            bad.append(match.group(0).strip())
    return bad


class TestEveryActionIsPinned(unittest.TestCase):
    """No ``uses:`` of a workflow or a composite action names a tag or a branch."""

    def test_there_are_files_to_read(self) -> None:
        self.assertTrue(files())

    def test_a_workflow_or_an_action_added_is_read(self) -> None:
        """The directory is read, not a list: a new file of either suffix, and a composite action."""
        with tempfile.TemporaryDirectory(prefix='lorem-137-') as tmp:
            github = pathlib.Path(tmp) / '.github'
            (github / 'workflows').mkdir(parents=True)
            (github / 'actions' / 'setup').mkdir(parents=True)
            for name, line in (('workflows/late.yaml', '- uses: actions/checkout@v7'),
                               ('workflows/later.yml', f'- uses: actions/checkout@{"0" * 40} # v7.0.1'),
                               ('actions/setup/action.yml', '  uses: actions/setup-python@main')):
                (github / name).write_text(f'steps:\n  {line}\n', encoding='utf-8')
            with mock.patch.object(_workflows, 'WORKFLOWS', github / 'workflows'):
                found = {path.relative_to(github).as_posix(): unpinned(path.read_text(encoding='utf-8'))
                         for path in files()}
        self.assertEqual(found, {'workflows/late.yaml': ['- uses: actions/checkout@v7'], 'workflows/later.yml': [],
                                 'actions/setup/action.yml': ['uses: actions/setup-python@main']})

    def test_every_action_is_a_commit_with_its_version(self) -> None:
        # By the path under .github/, as every composite action is an action.yml.
        texts = {path.relative_to(_workflows.WORKFLOWS.parent).as_posix(): path.read_text(encoding='utf-8')
                 for path in files()}
        self.assertTrue(any(USES.search(text) for text in texts.values()))
        for name, text in texts.items():
            with self.subTest(file=name):
                self.assertEqual(unpinned(text), [])

    def test_the_parsed_reference_is_the_commit(self) -> None:
        """What GitHub runs is what YAML reads, and the comment is not part of it."""
        for path in files():
            for job_id, job in (_workflows.load(path).get('jobs') or {}).items():
                for entry in job.get('steps') or []:
                    uses = str(entry.get('uses', ''))
                    if not uses or uses.startswith(('./', 'docker://')):
                        continue
                    with self.subTest(file=path.name, job=job_id, uses=uses):
                        action, _, sha = uses.partition('@')
                        self.assertRegex(sha, r'^[0-9a-f]{40}$')
                        self.assertTrue(_workflows.pinned(uses, action))
                        self.assertTrue(_workflows.versions(path, action))

    def test_each_action_is_pinned_to_one_release(self) -> None:
        """A bump moves every pin of an action, so no two workflows run different ones."""
        pins: dict[str, set[tuple[str, str]]] = {}
        for path in files():
            for match in _workflows.PINNED.finditer(path.read_text(encoding='utf-8')):
                pins.setdefault(match['action'], set()).add((match['sha'], match['version']))
        self.assertTrue(pins)
        for action, found in pins.items():
            with self.subTest(action=action):
                self.assertEqual(len(found), 1, found)

    def test_the_check_refuses_a_tag_a_branch_and_a_missing_comment(self) -> None:
        sha = '0' * 40
        for line in ('- uses: actions/checkout@v7',
                     '  uses: pypa/gh-action-pypi-publish@release/v1',
                     f'- uses: actions/checkout@{sha}',
                     f'- uses: actions/checkout@{sha} # latest',
                     f'- uses: actions/checkout@{sha[:7]} # v7.0.1',
                     "- uses: 'actions/checkout@v7' # v7.0.1"):
            with self.subTest(line=line):
                self.assertEqual(unpinned(line + '\n'), [line.strip()])
        for line in (f'- uses: actions/checkout@{sha} # v7.0.1',
                     f'  uses: github/codeql-action/init@{sha} # v4.39.0',
                     '  uses: ./.github/workflows/unit-tests.yml',
                     '  uses: docker://alpine:3.20',
                     '#   uses: some/action@master'):
            with self.subTest(line=line):
                self.assertEqual(unpinned(line + '\n'), [])


if __name__ == '__main__':
    unittest.main()
