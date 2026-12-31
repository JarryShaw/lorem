# -*- coding: utf-8 -*-
"""#138: a secret stored in an environment is read only by a job naming that environment.

GitHub hands an environment's secrets only to a job that names it, so a job reading
one without that ``environment:`` gets an empty string. The workflows keep each as
below, and :file:`docs/source/contributing/workflows.rst`, under *Deployment*
``environment:`` and *Create Release*, names the environment of each job reading one:

* ``ANACONDA_TOKEN`` in ``anaconda``, and the maintenance deploy key,
  ``LOREM_ACTIONS_DEPLOY_KEY``, in ``conda-tag``;
* the release App's key, ``RELEASE_APP_PRIVATE_KEY``, in ``github-release``, whose
  required reviewer approves the release and which Create Release's ``github``
  alone names, and in ``release-app`` for every other job reading it.

:class:`TestSecretsReachTheirJobs` scans every workflow through
:func:`tests._workflows.job_reads`, so a secret is read by name or by index, in any
case, in any key of a job or of its workflow. No workflow reads every secret at
once, as ``toJSON(secrets)``, ``secrets: inherit`` or a computed index would. Its
fault rows break each rule. Which environments exist, and what each holds, are
repository settings, which no test here can read. The source distribution ships no
:file:`.github/`, so each test reading it skips there, as it does without PyYAML.

"""

from __future__ import annotations

#: Test tier (#172): reads every workflow, a question about the tree.
__tier__ = 'LATEST'

import unittest
from typing import TYPE_CHECKING

from tests import _workflows
from tests.project.test_workflow_hardening import caught, setting, specs, workflow

if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import Any

#: Each secret stored in an environment, as :func:`tests._workflows.reads` names a
#: read of it, and the environment holding it.
STORED = {
    'secrets.ANACONDA_TOKEN': 'anaconda',
    'secrets.LOREM_ACTIONS_DEPLOY_KEY': 'conda-tag',
    'secrets.RELEASE_APP_PRIVATE_KEY': 'release-app',
}
#: The environment approving the release, and the one job naming it, which reads the
#: release App's key there rather than in ``release-app``.
GATE, GATED = 'github-release', ('create-release.yml', 'github')
APP_KEY = 'secrets.RELEASE_APP_PRIVATE_KEY'
#: The jobs reading a stored secret, each with the environment it names: the release's
#: publishers, the release App's other readers and Sync Develop's push.
KNOWN = {
    ('create-release.yml', 'conda'): 'anaconda',
    ('create-release.yml', 'github'): GATE,
    ('create-release.yml', 'tag'): 'conda-tag',
    ('cron-issue-pr-kinds.yml', 'pr'): 'release-app',
    ('cron-python-versions.yml', 'pr'): 'release-app',
    ('stable-branch.yml', 'mirror'): 'release-app',
    ('sync-develop.yml', 'merge'): 'conda-tag',
    ('sync-develop.yml', 'pr'): 'release-app',
}


def environment(job: dict[str, Any]) -> str | None:
    """The environment ``job`` names, given bare or as a mapping with a ``name``."""
    given = job.get('environment')
    return given.get('name') if isinstance(given, dict) else given


def readers(found: dict[str, dict[str, Any]]) -> dict[tuple[str, str], set[str]]:
    """Each ``(workflow, job)`` of ``found`` reading a stored secret, with the environments holding what it reads."""
    needed: dict[tuple[str, str], set[str]] = {}
    for name, spec in sorted(found.items()):
        for job_id in spec.get('jobs') or {}:
            homes = {GATE if (name, job_id) == GATED and read == APP_KEY else STORED[read]
                     for read in _workflows.job_reads(spec, job_id) & set(STORED)}
            if homes:
                needed[(name, job_id)] = homes
    return needed


def problems(found: dict[str, dict[str, Any]]) -> list[str]:
    """Every way ``found``, the parsed workflows by file name, breaks the rule; empty where it holds."""
    bad = [f'{name} reads every secret at once' for name, spec in sorted(found.items())
           if 'secrets' in _workflows.reads(spec)]
    gated = sorted((name, job_id) for name, spec in found.items()
                   for job_id, job in (spec.get('jobs') or {}).items() if environment(job) == GATE)
    if gated != [GATED]:
        bad.append(f"the jobs naming {GATE} are {gated}, not {GATED[0]}'s {GATED[1]} alone")
    for (name, job_id), homes in sorted(readers(found).items()):
        named = environment(found[name]['jobs'][job_id])
        if len(homes) > 1:
            bad.append(f"{name}'s {job_id} reads secrets of {sorted(homes)}, and a job names one environment")
        elif named not in homes:
            bad.append(f"{name}'s {job_id} reads a secret of {next(iter(homes))} in {named!r}")
    return bad


def probe(name: str, read: str, where: str = 'step',
          named: Any = None) -> Callable[[dict[str, dict[str, Any]]], None]:
    """A fault: a job ``probe`` in workflow ``name``, naming ``named``, in either spelling, if given, whose
    ``where``'s ``env:`` holds ``read``: its step's, its own, or the workflow's."""
    def mutate(found: dict[str, dict[str, Any]]) -> None:
        job: dict[str, Any] = {'runs-on': 'ubuntu-latest', 'steps': [{'run': 'true'}]}
        if named is not None:
            job['environment'] = named
        {'step': job['steps'][0], 'job': job, 'workflow': found[name]}[where]['env'] = {'X': read}
        found[name]['jobs']['probe'] = job
    return mutate


class TestSecretsReachTheirJobs(unittest.TestCase):
    """Each stored secret is read by a job naming the environment holding it, and no job reads them all."""

    def setUp(self) -> None:
        workflow('unit-tests.yml')  # skips the test, not each subtest, without .github/

    def test_the_rule_holds(self) -> None:
        self.assertEqual(problems(specs()), [])

    def test_the_scan_finds_the_known_readers(self) -> None:
        self.assertLessEqual({where: {named} for where, named in KNOWN.items()}.items(), readers(specs()).items())

    def test_both_spellings_of_environment(self) -> None:
        self.assertIsNone(environment({}))
        self.assertEqual(environment({'environment': 'anaconda'}), 'anaconda')
        self.assertEqual(environment({'environment': {'name': 'anaconda', 'url': 'x'}}), 'anaconda')

    def test_a_read_where_its_secret_is_stored_passes(self) -> None:
        """By index, with the environment as a mapping; a repository secret needs none."""
        for label, mutate in {
            'by index in anaconda': probe('lint.yml', "${{ secrets['ANACONDA_TOKEN'] }}", named={'name': 'anaconda'}),
            'a repository secret': probe('lint.yml', '${{ secrets.PROJECT_TOKEN }}'),
        }.items():
            with self.subTest(read=label):
                found = specs()
                mutate(found)
                self.assertEqual(problems(found), [])

    def test_each_fault_is_caught(self) -> None:
        def environment_of(name: str, job_id: str, value: Any) -> Callable[[dict[str, dict[str, Any]]], None]:
            return setting(name, 'jobs', job_id, 'environment', value=value)

        caught(self, problems, {
            "Create Release's conda naming no environment": environment_of('create-release.yml', 'conda', None),
            "Create Release's conda in conda-tag": environment_of('create-release.yml', 'conda', 'conda-tag'),
            "Create Release's tag in anaconda": environment_of('create-release.yml', 'tag', {'name': 'anaconda'}),
            "Sync Develop's merge naming no environment": environment_of('sync-develop.yml', 'merge', None),
            "Python Versions' pr pointed at the gate": environment_of('cron-python-versions.yml', 'pr', GATE),
            "Stable Branch's mirror naming no environment": environment_of('stable-branch.yml', 'mirror', None),
            "Create Release's github moved off the gate": environment_of('create-release.yml', 'github', 'release-app'),
            'a second job naming the gate': environment_of('stable-branch.yml', 'explain', GATE),
            'ANACONDA_TOKEN by index in lower case, in no environment': probe(
                'lint.yml', "${{ secrets['anaconda_token'] }}"),
            "the deploy key in a job's env, in no environment": probe(
                'lint.yml', '${{ SECRETS.lorem_actions_deploy_key }}', 'job'),
            "the release App's key in conda-tag": probe(
                'lint.yml', '${{ secrets.RELEASE_APP_PRIVATE_KEY }}', named='conda-tag'),
            "the deploy key in Sync Develop's own env, which every job inherits": probe(
                'sync-develop.yml', '${{ secrets.LOREM_ACTIONS_DEPLOY_KEY }}', 'workflow', named='conda-tag'),
            "two environments' secrets in one job": probe(
                'lint.yml', '${{ secrets.ANACONDA_TOKEN }} ${{ secrets.LOREM_ACTIONS_DEPLOY_KEY }}',
                named='anaconda'),
            'every secret at once': probe('lint.yml', '${{ toJSON(secrets) }}'),
            'every secret at once, spaced and upper-cased': probe('lint.yml', '${{ toJSON( SECRETS ) }}'),
            'a computed index': probe('lint.yml', '${{ secrets[matrix.name] }}'),
            "secrets: inherit on the release's test gate": setting(
                'create-release.yml', 'jobs', 'unit-tests', 'secrets', value='inherit'),
        })


if __name__ == '__main__':
    unittest.main()
