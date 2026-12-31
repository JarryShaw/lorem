# -*- coding: utf-8 -*-
"""#137: every sparse ``actions/checkout`` has a second attempt for when a stall fails the first.

A sparse checkout fetches with ``--filter=blob:none``, so its blobs come from the
promisor remote in ``git checkout``, which the action runs once, outside the
retry its ``git fetch`` gets. A second run of the action recovers: its
``prepareExistingDirectory`` resets the ``.git`` the first left, or deletes it
for ``getSource`` to initialise afresh. PyPCAPKit's rule, from its #3977.

:class:`TestPairs`: each sparse checkout is a first attempt with the ``id``
``checkout``, ``continue-on-error: true`` and a ``timeout-minutes`` of its own,
followed by ``Retry the checkout``, of the same ``uses`` and ``with``, with the
``id`` ``checkout-retry`` and run only when the first attempt failed, on
the first's own ``if:``, which a job's other steps may name. It has no cap of its
own and does not continue on error, so a checkout that fails twice still fails
its job. Twice the first attempt's cap, with every other step's cap, fits in its
job's.

The source distribution does not ship :file:`.github/`, so each test skips there, as
it does without PyYAML.

"""

from __future__ import annotations

#: Test tier (#172): reads every workflow, a question about the tree.
__tier__ = 'LATEST'

import re
import unittest
from typing import TYPE_CHECKING

from tests import _workflows
# The name of every second attempt.
from tests.project.test_sync_develop import RETRY

if TYPE_CHECKING:
    from typing import Any

#: An ``if:`` with its ``${{ }}`` wrapper, if any.
WRAPPED = re.compile(r'\$\{\{\s*(?P<expr>.*?)\s*\}\}')


def sparse(step: dict[str, Any]) -> bool:
    """Whether ``step`` is a sparse ``actions/checkout``."""
    return (_workflows.pinned(step.get('uses'), 'actions/checkout')
            and 'sparse-checkout' in (step.get('with') or {}))


def condition(step: dict[str, Any]) -> str:
    """The step's ``if:``, unwrapped from ``${{ }}``."""
    text = str(step.get('if', '')).strip()
    match = WRAPPED.fullmatch(text)
    return match['expr'] if match else text


def jobs() -> list[tuple[str, str, dict[str, Any]]]:
    """``(workflow, job, job)`` for every job of every workflow that runs steps, or the caller skipped where
    :file:`.github/` is not shipped."""
    if not _workflows.WORKFLOWS.is_dir():
        raise unittest.SkipTest('.github/ is not shipped in the source distribution')
    return [(path.name, job_id, job)
            for path in sorted(_workflows.WORKFLOWS.glob('*.y*ml'))
            for job_id, job in _workflows.load(path.name)['jobs'].items() if 'steps' in job]


def firsts(job: dict[str, Any]) -> list[int]:
    """The index of each first attempt of a sparse checkout in ``job``."""
    return [index for index, step in enumerate(job['steps']) if sparse(step) and step.get('name') != RETRY]


class TestPairs(unittest.TestCase):

    def test_found(self) -> None:
        self.assertTrue(any(firsts(job) for _, _, job in jobs()), 'no sparse checkout found')

    def test_first_attempt(self) -> None:
        for workflow, job_id, job in jobs():
            for index in firsts(job):
                step = job['steps'][index]
                with self.subTest(workflow=workflow, job=job_id, step=index):
                    self.assertEqual(step.get('id'), 'checkout')
                    self.assertIs(step.get('continue-on-error'), True)
                    self.assertIsInstance(step.get('timeout-minutes'), int)

    def test_second_attempt(self) -> None:
        for workflow, job_id, job in jobs():
            for index in firsts(job):
                first = job['steps'][index]
                with self.subTest(workflow=workflow, job=job_id, step=index):
                    self.assertLess(index + 1, len(job['steps']), 'no second attempt')
                    second = job['steps'][index + 1]
                    self.assertEqual(second.get('name'), RETRY)
                    self.assertEqual(second.get('id'), f"{first.get('id')}-retry")
                    retry = f"steps.{first.get('id')}.outcome == 'failure'"
                    gate = condition(first)
                    self.assertEqual(condition(second), f'{gate} && {retry}' if gate else retry)
                    self.assertEqual(second.get('uses'), first.get('uses'))
                    self.assertEqual(second.get('with'), first.get('with'))

    def test_second_attempt_fails_its_job_uncapped(self) -> None:
        for workflow, job_id, job in jobs():
            for index in firsts(job):
                second = job['steps'][index + 1]
                with self.subTest(workflow=workflow, job=job_id, step=index + 1):
                    self.assertNotIn('continue-on-error', second)
                    self.assertNotIn('timeout-minutes', second)

    def test_every_second_attempt_follows_a_first(self) -> None:
        for workflow, job_id, job in jobs():
            for index, step in enumerate(job['steps']):
                if step.get('name') == RETRY:
                    with self.subTest(workflow=workflow, job=job_id, step=index):
                        self.assertIn(index - 1, firsts(job))

    def test_caps_fit(self) -> None:
        for workflow, job_id, job in jobs():
            pairs = firsts(job)
            if not pairs:
                continue
            seconds = {index + 1 for index in pairs}
            first = sum(2 * job['steps'][index].get('timeout-minutes', 0) for index in pairs)
            other = sum(step.get('timeout-minutes', 0) for index, step in enumerate(job['steps'])
                        if index not in pairs and index not in seconds)
            with self.subTest(workflow=workflow, job=job_id):
                self.assertLessEqual(first + other, job['timeout-minutes'])


if __name__ == '__main__':
    unittest.main()
