# -*- coding: utf-8 -*-
"""The fixtures :mod:`tests.project.test_milestone_released_line` drives :file:`util/milestone.py` with.

Items as the REST API returns them, a pull request's branches as
:data:`milestone.PULL_QUERY` reads them, release milestones, :class:`FakeRest`, a fake
REST and GraphQL endpoint that records the script's updates, and :class:`_Runs`, which
runs the script's ``main`` against it with a ``__version__`` of its own. Nothing here
reaches GitHub, and the milestones are fixtures, not the repository's own. Ported from
DictDumper's ``tests/project/test_milestone.py``.

"""

from __future__ import annotations

import contextlib
import datetime
import io
import os
import tempfile
import unittest
from typing import TYPE_CHECKING

from tests.project.test_project_status import load_script

if TYPE_CHECKING:
    from typing import Any

REPO = 'JarryShaw/lorem'

milestone = load_script('milestone')


def created(number: int) -> str:
    """When item ``number`` was created, as the REST API writes it: a minute after the one before."""
    return (datetime.datetime(2026, 1, 1) + datetime.timedelta(minutes=number)).strftime('%Y-%m-%dT%H:%M:%SZ')


def issue(number: int, state: str = 'closed', reason: str | None = 'completed',
          current: dict[str, Any] | None = None) -> dict[str, Any]:
    """An issue as the REST API returns it."""
    return {'number': number, 'created_at': created(number), 'state': state, 'state_reason': reason,
            'milestone': current}


def pull(number: int, merged: bool, state: str = 'closed',
         current: dict[str, Any] | None = None) -> dict[str, Any]:
    """A pull request as the REST issues API returns it."""
    return {'number': number, 'created_at': created(number), 'state': state, 'state_reason': None,
            'milestone': current, 'pull_request': {'merged_at': '2026-10-25T00:00:00Z' if merged else None}}


def branches(base: str = 'develop', head: str = 'feature', repo: str | None = REPO,
             closes: tuple[int, ...] = ()) -> dict[str, Any]:
    """A pull request's branches and the issues it closes, as :data:`milestone.PULL_QUERY` reads them."""
    return {'baseRefName': base, 'headRefName': head,
            'headRepository': None if repo is None else {'nameWithOwner': repo},
            'closingIssuesReferences': {'nodes': [{'number': number, 'repository': {'nameWithOwner': REPO}}
                                                  for number in closes]}}


#: A closed release milestone, closed as its newest item, #336, was created.
V14 = {'number': 9, 'title': 'lorem v1.4', 'state': 'closed', 'closed_at': created(336)}
V15 = {'number': 10, 'title': 'lorem v1.5', 'state': 'open', 'closed_at': None}
V013 = {'number': 1, 'title': 'lorem v0.13', 'state': 'closed', 'closed_at': created(12)}
OTHER = {'number': 11, 'title': 'Backlog', 'state': 'open', 'closed_at': None}
V19_CLOSED = {'number': 20, 'title': 'lorem v1.9', 'state': 'closed', 'closed_at': created(3000)}
V110 = {'number': 21, 'title': 'lorem v1.10', 'state': 'open', 'closed_at': None}
V111 = {'number': 22, 'title': 'lorem v1.11', 'state': 'open', 'closed_at': None}


class FakeRest:
    """Answers the script's requests from fixtures and records its updates."""

    def __init__(self, items, found=(V013, V14, V15, OTHER), newest=None, pulls=None):
        self.items = {item['number']: item for item in items}
        self.found = list(found)
        #: The highest item number in each milestone, by milestone number; it bounds
        #: a backfill only where the milestone before the one given is open.
        self.newest = {9: 336, 1: 12} if newest is None else newest
        #: Each pull request's :func:`branches`, by number; one not given is a branch
        #: of this repository into ``develop`` that closes nothing.
        self.pulls = {} if pulls is None else dict(pulls)
        self.patches: list[tuple[int, Any]] = []
        self.gets: list[str] = []
        #: What GraphQL was asked about, in order: ``('pullRequest', N)`` or ``('issue', N)``.
        self.queries: list[tuple[str, int]] = []

    def __call__(self, method, path, body):
        if method == 'PATCH':
            number, value = int(path.rsplit('/', 1)[1]), body['milestone']
            self.patches.append((number, value))
            # Kept, so a later run in the same test reads what this one wrote.
            self.items[number] = dict(self.items[number], milestone=None if value is None else next(
                entry for entry in self.found if entry['number'] == value))
            return {}
        if method == 'POST' and path == 'graphql':
            variables = body['variables']
            assert (variables['owner'], variables['name']) == tuple(REPO.split('/')), variables  # nosec: B101
            number = variables['number']
            if 'closedByPullRequestsReferences' in body['query']:
                self.queries.append(('issue', number))
                nodes = {'nodes': self.closed_by(number)}
                return {'data': {'repository': {'issue': {'closedByPullRequestsReferences': nodes}}}}
            self.queries.append(('pullRequest', number))
            # GitHub resolves no pullRequest for an issue's number, and the query fails.
            assert self.items[number].get('pull_request') is not None, f'#{number} is an issue'  # nosec: B101
            return {'data': {'repository': {'pullRequest': dict(self.pulls.get(number, branches()), number=number)}}}
        assert method == 'GET', method  # nosec: B101
        self.gets.append(path)
        route, _, query = path.partition('?')
        params = dict(pair.split('=', 1) for pair in query.split('&')) if query else {}
        if route == f'repos/{REPO}/milestones':
            return self.page(self.found, params)
        if route.startswith(f'repos/{REPO}/issues/'):
            return self.items[int(route.rsplit('/', 1)[1])]
        if route == f'repos/{REPO}/issues':
            if params.get('milestone') == 'none':
                states = ('open', 'closed') if params['state'] == 'all' else (params['state'],)
                listed = [item for item in sorted(self.items.values(), key=lambda item: -item['number'])
                          if item['state'] in states and item['milestone'] is None]
                return self.page(listed, params)
            number = self.newest.get(int(params['milestone']))
            return [] if number is None else [issue(number)]
        raise AssertionError(f'unexpected request: {method} {path}')

    def closed_by(self, number):
        """The pull requests among :attr:`pulls` closing issue ``number``, leaving out those closed unmerged."""
        nodes = []
        for pull_number, read in sorted(self.pulls.items()):
            if number not in [node['number'] for node in read['closingIssuesReferences']['nodes']
                              if node['repository']['nameWithOwner'] == REPO]:
                continue
            item = self.items[pull_number]
            state = ('OPEN' if item['state'] == 'open' else
                     'MERGED' if item['pull_request']['merged_at'] else 'CLOSED')
            if state != 'CLOSED':
                nodes.append({'number': pull_number, 'state': state, 'baseRefName': read['baseRefName'],
                              'headRefName': read['headRefName'], 'headRepository': read['headRepository']})
        return nodes

    @staticmethod
    def page(entries, params):
        size, page = int(params['per_page']), int(params['page'])
        return entries[(page - 1) * size:page * size]


class _Runs(unittest.TestCase):

    def setUp(self) -> None:
        tmp = self.enterContext(tempfile.TemporaryDirectory(prefix='lorem-137-'))
        self.version = os.path.join(tmp, '__init__.py')
        self.write_version('1.5.0b14')

    def write_version(self, version: str) -> None:
        with open(self.version, 'w', encoding='utf-8') as file:
            file.write(f"__version__ = {version!r}\n")

    def run_main(self, argv: list[str], fake: FakeRest) -> tuple[int, str]:
        #: The waits the run asked for, in order; nothing here really sleeps.
        self.slept: list[float] = []
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = milestone.main(argv + ['--repo', REPO, '--version-file', self.version], rest=fake,
                                  sleep=self.slept.append)
        return code, out.getvalue()
