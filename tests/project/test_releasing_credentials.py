# -*- coding: utf-8 -*-
"""#138: the releasing page's release App setup and environments, against the workflows.

:file:`docs/source/contributing/releasing.rst` lists what the owner sets up for the
release App (#131), and which jobs a credential stored in an environment reaches.
Nothing else reads either, so either can drift from the workflow files unnoticed.

* :class:`TestTheAppSetup` -- *The Release App*'s one-time setup names, in bold as
  GitHub's settings spell it, each permission a step minting the App's token asks
  for (``permission-pull-requests`` as **Pull requests**), each
  ``vars.RELEASE_APP_*`` a workflow reads, and each job reading the App's key, by its
  environment, its id and, outside Create Release, its workflow. It names no other
  permission, variable, environment or workflow, and gives each of those jobs the
  scopes its own token asks for, naming the job as Sync Develop's ``pr``, or bare
  where it is Create Release's or the only such job of its id.
* :class:`TestTheJobNames` -- a job's workflow is read by its whole name, as the
  files give it, so Issue and PR Kinds' ``pr`` is one workflow's job.
* :class:`TestTheEnvironments` -- *Environments and Credentials* tabulates each
  Create Release job naming an environment, with that environment, and its prose
  names each job of another workflow naming one of them, as Sync Develop's
  ``merge``, and no other job, since a credential stored there reaches it too.
* :class:`TestTheEnvironmentSettings` -- that section and Create Release's header
  say what no test can read from the repository's settings: a missing environment
  is created with no protection rules, and the table's environments stay at *No
  restriction*. Each environment the page limits to ``main`` is named only by jobs
  held there, and each named by a job running elsewhere is the table's.
* :class:`TestTheReleaseDocumentation` -- *Documentation Hosting* names ``UNBUILT``
  in :file:`util/pages_versions.py`, for a tag Read the Docs does not build, and the
  ``versions.json`` it writes, and ``AUTOMATED_RELEASE`` in
  :file:`docs/source/conf.py`, which matches a final or ``.postN`` tag and no
  pre-release or ``.devN`` one, as the section says.

Each check has a fault test on a copy of the page or the files with one fact broken.
The source distribution ships neither the page nor :file:`.github/`, so these skip
there before any subtest, as the workflow checks do without PyYAML. Ported from
DictDumper's.

"""

from __future__ import annotations

#: Test tier (#172): reads the releasing page, every workflow and two scripts, a question about the tree.
__tier__ = 'LATEST'

import ast
import copy
import functools
import re
import unittest
from typing import TYPE_CHECKING

from tests import _workflows
from tests.project.test_ci_release import strings
from tests.project.test_secret_environments import environment
from tests.project.test_workflows_at_a_glance import app_tokens, named

if TYPE_CHECKING:
    from pathlib import Path
    from typing import Any

ROOT = _workflows.ROOT
DOC = ROOT / 'docs' / 'source' / 'contributing' / 'releasing.rst'
#: The workflow whose jobs the environments table lists.
RELEASE = 'create-release.yml'
#: A read of the App's key, as :func:`tests._workflows.job_reads` names it: by name
#: or by index, or every secret at once; and a read of a variable naming the App.
KEY = frozenset({'secrets.RELEASE_APP_PRIVATE_KEY', 'secrets'})
VARIABLE = re.compile(r'\bvars\.(RELEASE_APP_\w+)')
#: What the setup names: a permission in bold, a name of the App, any literal.
BOLD = re.compile(r'\*\*(?P<label>[^*]+)\*\*')
APP_NAME = re.compile(r'``(?P<name>RELEASE_APP_\w+)``')
LITERAL = re.compile(r'``(?P<text>[^`]+)``')
#: The patterns naming a job, each with ``{workflow}`` where :func:`job_patterns` puts the
#: workflows' names, since a name may hold a lower-case word, as Issue and PR Kinds does.
#: A job of another workflow, as the prose names it: Sync Develop's ``merge``.
NAMED_JOB = r"(?P<workflow>{workflow})'s? ``(?P<job>[\w-]+)``"
#: A job as the setup gives it scopes, by its workflow or bare: Sync Develop's ``pr``, or ``github``.
SCOPED_JOB = r"(?:(?P<workflow>{workflow})'s? )?``(?P<job>[\w-]+)``"
#: :data:`SCOPED_JOB` without its groups, which :data:`SCOPES` repeats.
_JOB = r"(?:(?:{workflow})'s? )?``[\w-]+``"
#: A clause giving jobs their token's scopes: contents and workflows write for ``github`` and ``mirror``.
SCOPES = (r"(?:\band )?(?P<scopes>[a-z]+(?: [a-z]+)?(?:(?:, | and )[a-z]+(?: [a-z]+)?)*) "
          r"(?P<level>read|write) for (?P<jobs>" + _JOB + r"(?:(?:,? and |, )" + _JOB + r")*)")
#: A row of the environments table: its job and that job's environment.
ROW = re.compile(r'(?m)^   \* - ``(?P<job>[\w-]+)``\n     - ``(?P<environment>[\w-]+)``')
#: GitHub's terms for what an ``environment:`` naming a missing one gets, and for the
#: deployment policy that holds no job back.
TERMS = ('no protection rules', 'No restriction')
#: A job its ``if:`` holds on ``main``.
ON_MAIN = re.compile(r"\bgithub\.ref\s*==\s*'refs/heads/main'")
#: An environment the page limits to ``main``, in one clause: ``release-app`` ... limited to ``main``.
LIMITED = re.compile(r'``(?P<environment>[\w-]+)``[^.;]*?limited to ``main``')
#: The section on where the documentation is served, and what it names of :file:`util/pages_versions.py` and
#: :file:`docs/source/conf.py`.
HOSTING = 'Documentation Hosting'
UNBUILT = '``UNBUILT`` in :file:`util/pages_versions.py`'
RULE = '``AUTOMATED_RELEASE`` in :file:`docs/source/conf.py`'
SCRIPT = ROOT / 'util' / 'pages_versions.py'
CONF = ROOT / 'docs' / 'source' / 'conf.py'
#: Tags of each kind the section says Read the Docs' automation rule builds, and of each it says it does not.
BUILT = ('v1.4.0', 'v1.3.0.post3')
NOT_BUILT = ('v1.4.0a1', 'v1.4.0b1', 'v1.3.0rc1', 'v1.4.0.dev1')


def section(page: str, title: str) -> str:
    """The body of the section ``title`` of ``page``, up to the next heading."""
    found = re.search(rf'^{re.escape(title)}\n-+\n(?P<body>.*?)(?=^[^\n]+\n-{{3,}}\n|\Z)', page, re.M | re.S)
    if found is None:
        raise AssertionError(f'{DOC.name} has no section {title!r}')
    return found['body']


def setup_text(page: str) -> str:
    """*The Release App*'s one-time setup, its lead-in and its list, on one line."""
    found = re.search(r'^One-time setup\b.*?(?=\n\n(?![ #\n])|\Z)', section(page, 'The Release App'), re.M | re.S)
    if found is None:
        raise AssertionError(f'{DOC.name}: The Release App has no one-time setup')
    return ' '.join(found[0].split())


def possessive(name: str) -> str:
    """``name``'s, or ``name``' for a name ending in *s*, as the pages write a workflow's job."""
    return f"{name}'" if name.endswith('s') else f"{name}'s"


def label(scope: str) -> str:
    """A ``permission-*`` scope as GitHub's settings spell it: ``pull-requests`` is *Pull requests*."""
    return scope.replace('-', ' ').capitalize()


def spelt(scopes: frozenset[tuple[str, str]]) -> str:
    """``scopes``, each a scope and its access, as the setup lists them: *contents and workflows write*."""
    parts: list[str] = []
    for level in sorted({level for _, level in scopes}):
        names = sorted(name for name, given in scopes if given == level)
        parts.append(' and '.join([', '.join(names[:-1]), names[-1]] if len(names) > 1 else names) + f' {level}')
    return ' and '.join(parts) or 'no scopes'


@functools.cache
def job_patterns(names: frozenset[str]) -> tuple[re.Pattern[str], re.Pattern[str], re.Pattern[str]]:
    """:data:`NAMED_JOB`, :data:`SCOPED_JOB` and :data:`SCOPES`, a workflow in each named whole by one of
    ``names``, a longer one first."""
    workflow = r'(?<!\w)(?:' + '|'.join(map(re.escape, sorted(names, key=lambda name: (-len(name), name)))) + ')'
    named_job, scoped_job, scopes = (re.compile(pattern.replace('{workflow}', workflow))
                                     for pattern in (NAMED_JOB, SCOPED_JOB, SCOPES))
    return named_job, scoped_job, scopes


def stated_scopes(text: str,
                  names: frozenset[str]) -> dict[tuple[str | None, str], frozenset[tuple[str, str]]]:
    """The scopes ``text`` gives each job a clause of :data:`SCOPES` names, keyed by its workflow, one of
    ``names``, or :data:`None` where it is named bare, and its id."""
    _, scoped_job, clauses = job_patterns(names)
    found: dict[tuple[str | None, str], frozenset[tuple[str, str]]] = {}
    for clause in clauses.finditer(text):
        scopes = frozenset((name, clause['level']) for name in re.split(r', | and ', clause['scopes']))
        for job in scoped_job.finditer(clause['jobs']):
            found[(job['workflow'], job['job'])] = found.get((job['workflow'], job['job']), frozenset()) | scopes
    return found


def setup_problems(page: str, documents: dict[str, Any]) -> list[str]:
    """Every way the setup disagrees with ``documents``, the parsed workflow files by name."""
    text: str = setup_text(page)
    problems: list[str] = []
    labels: set[str] = set()
    variables: set[str] = set()
    environments: set[str] = set()
    readers: set[tuple[str, str]] = set()
    every_environment: set[str] = set()
    minted: dict[tuple[str, str], frozenset[tuple[str, str]]] = {}
    for name, document in sorted(documents.items()):
        variables.update(found for value in strings(document) for found in VARIABLE.findall(value))
        for job_id, job in (document.get('jobs') or {}).items():
            every_environment.add(environment(job) or '')
            labels.update(label(key[len('permission-'):]) for inputs in app_tokens(job).values()
                          for key in inputs if key.startswith('permission-'))
            if KEY & _workflows.job_reads(document, job_id):
                if environment(job) is None:
                    problems.append(f"{name}: {job_id} reads the App's key in no environment")
                environments.add(environment(job) or '')
                readers.add((document['name'], job_id))
                minted[(document['name'], job_id)] = frozenset(
                    (key[len('permission-'):].replace('-', ' '), str(level)) for inputs in app_tokens(job).values()
                    for key, level in inputs.items() if key.startswith('permission-'))

    bold = {match['label'] for match in BOLD.finditer(text)}
    problems += [f'the setup names no **{found}** permission, which a token of the App asks for'
                 for found in sorted(labels - bold)]
    problems += [f'the setup names the **{found}** permission, which no token of the App asks for'
                 for found in sorted(bold - labels)]
    names = {match['name'] for match in APP_NAME.finditer(text)}
    problems += [f'the setup names no ``{found}``, which a workflow reads' for found in sorted(variables - names)]
    problems += [f'the setup names ``{found}``, which no workflow reads'
                 for found in sorted(names - variables - {'RELEASE_APP_PRIVATE_KEY'})]
    literals = {match['text'] for match in LITERAL.finditer(text)}
    problems += [f"the setup names no ``{found}``, where a job reads the App's key"
                 for found in sorted(environments - literals - {''})]
    problems += [f"the setup names ``{found}``, where no job reads the App's key"
                 for found in sorted((literals & every_environment) - environments)]

    release = documents[RELEASE]['name']
    workflow_names = frozenset(document['name'] for document in documents.values())
    workflows = named(text, set(workflow_names))
    problems += [f"the setup does not name {possessive(workflow)} ``{job_id}``, which reads the App's key"
                 for workflow, job_id in sorted(readers)
                 if job_id not in literals or (workflow != release and workflow not in workflows)]
    problems += [f"the setup names {workflow}, which has no job reading the App's key"
                 for workflow in sorted(workflows - {workflow for workflow, _ in readers})]

    given: dict[tuple[str, str], frozenset[tuple[str, str]]] = {}
    for (workflow, job_id), scopes in stated_scopes(text, workflow_names).items():
        # A job named bare is Create Release's, as elsewhere on the page, or the one reader of its id.
        if workflow is not None:
            matches = [(workflow, job_id)] if (workflow, job_id) in readers else []
        elif (release, job_id) in readers:
            matches = [(release, job_id)]
        else:
            matches = [reader for reader in sorted(readers) if reader[1] == job_id]
        if len(matches) != 1:
            named_as = f'{possessive(workflow)} ``{job_id}``' if workflow else f'``{job_id}``'
            problems.append(f"the setup gives scopes to {named_as}, which is not one job reading the App's key")
            continue
        given[matches[0]] = given.get(matches[0], frozenset()) | scopes
    for reader in sorted(readers):
        stated = given.get(reader, frozenset())
        if stated != minted[reader]:
            problems.append(f'the setup gives {possessive(reader[0])} ``{reader[1]}`` {spelt(stated)}, where its '
                            f'token asks for {spelt(minted[reader])}')
    return problems


def environment_problems(page: str, documents: dict[str, Any]) -> list[str]:
    """Every way *Environments and Credentials* disagrees with ``documents``."""
    prose, directive, table = section(page, 'Environments and Credentials').partition('.. list-table::')
    rows = {match['job']: match['environment'] for match in ROW.finditer(table)}
    if not directive or not rows:
        raise AssertionError(f'{DOC.name}: Environments and Credentials has no table this test can read')
    jobs = {job_id: environment(job) for job_id, job in documents[RELEASE]['jobs'].items() if environment(job)}
    problems: list[str] = [] if rows == jobs else [f'the table pairs {rows}, the jobs {jobs}']

    release = documents[RELEASE]['name']
    sharers = {(document['name'], job_id): environment(job) for name, document in sorted(documents.items())
               if name != RELEASE for job_id, job in (document.get('jobs') or {}).items()
               if environment(job) in rows.values()}
    named_job, _, _ = job_patterns(frozenset(document['name'] for document in documents.values()))
    found = {(match['workflow'], match['job']) for match in named_job.finditer(' '.join(prose.split()))}
    problems += [f"the prose does not name {possessive(workflow)} ``{job_id}``, which names ``{shared}`` too"
                 for (workflow, job_id), shared in sorted(sharers.items()) if (workflow, job_id) not in found]
    problems += [f"the prose names {possessive(workflow)} ``{job_id}``, which names none of the table's environments"
                 for workflow, job_id in sorted(found - set(sharers) - {(release, row) for row in rows})]
    return problems


def header(text: str) -> str:
    """The comments of a workflow file before its ``on:``, on one line."""
    lines = text.split('\non:', 1)[0].splitlines()
    return ' '.join(' '.join(line.lstrip('#').split()) for line in lines if line.startswith('#'))


def runs_on(document: dict[str, Any], job: dict[str, Any]) -> frozenset[str]:
    """Where ``job`` runs: ``main`` where its ``if:`` holds it there with no ``||`` to run it elsewhere, else each
    tag of a workflow only a tag push starts, or anywhere."""
    condition = str(job.get('if', ''))
    if ON_MAIN.search(condition) and '||' not in condition:
        return frozenset({'main'})
    triggers = document.get('on') or {}
    push = triggers.get('push') if isinstance(triggers, dict) else None
    if isinstance(push, dict) and set(triggers) == {'push'} and set(push) == {'tags'}:
        return frozenset(f'the {tag} tag' for tag in push['tags'])
    return frozenset({'any ref'})


def settings_problems(page: str, workflow: str, documents: dict[str, Any]) -> list[str]:
    """Every way *Environments and Credentials* and ``workflow``, Create Release's text, disagree with the settings
    the jobs of ``documents`` need."""
    body = section(page, 'Environments and Credentials')
    problems = [f'{where} does not say {term!r}' for where, text in (
        ('the page', ' '.join(body.split())), ("Create Release's header", header(workflow)))
        for term in TERMS if term not in text]
    rows = {match['environment'] for match in ROW.finditer(body)}
    runs: dict[str, dict[tuple[str, str], frozenset[str]]] = {}
    for document in documents.values():
        for job_id, job in (document.get('jobs') or {}).items():
            if environment(job):
                runs.setdefault(environment(job) or '', {})[(document['name'], job_id)] = runs_on(document, job)
    limited = {match['environment'] for match in LIMITED.finditer(' '.join(page.split()))}
    for name in sorted(limited & set(runs)):
        problems += [f"the page limits ``{name}`` to ``main``, where {possessive(workflow_name)} ``{job_id}`` runs "
                     f"on {', '.join(sorted(where))}" for (workflow_name, job_id), where in sorted(runs[name].items())
                     if where != {'main'}]
    for name, jobs in sorted(runs.items()):
        elsewhere = sorted(job for job, where in jobs.items() if where != {'main'})
        if elsewhere and name not in rows:
            problems.append(f"``{name}`` is not left at No restriction, where {possessive(elsewhere[0][0])} "
                            f"``{elsewhere[0][1]}`` runs on {', '.join(sorted(jobs[elsewhere[0]]))}")
    return problems


def assigned(script: str) -> dict[str, Any]:
    """The names ``script``'s module body assigns, each with its value where it is a constant."""
    found: dict[str, Any] = {}
    for node in ast.parse(script).body:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] \
            if isinstance(node, ast.AnnAssign) else []
        for target in targets:
            if isinstance(target, ast.Name):
                found[target.id] = node.value.value if isinstance(node.value, ast.Constant) else None
    return found


def compiled(script: str, name: str) -> re.Pattern[str] | None:
    """The pattern ``script``'s module body compiles as ``name = re.compile('...')``, if it does."""
    for node in ast.parse(script).body:
        if isinstance(node, ast.Assign) and [getattr(target, 'id', None) for target in node.targets] == [name] \
                and isinstance(node.value, ast.Call) and ast.unparse(node.value.func) == 're.compile' \
                and node.value.args and isinstance(node.value.args[0], ast.Constant):
            return re.compile(node.value.args[0].value)
    return None


def documentation_problems(page: str, script: str, conf: str) -> list[str]:
    """Every way *Documentation Hosting* disagrees with ``script`` and ``conf``, the text of
    :file:`util/pages_versions.py` and of :file:`docs/source/conf.py`."""
    text, names = ' '.join(section(page, HOSTING).split()), assigned(script)
    problems = [f'the section does not name {name}' for name in (UNBUILT, RULE) if name not in text]
    if 'UNBUILT' not in names:
        problems.append('util/pages_versions.py assigns no UNBUILT')
    written = names.get('VERSIONS')
    if not isinstance(written, str) or f'``{written}``' not in text:
        problems.append(f'the section does not name ``{written}``, the file util/pages_versions.py writes')
    rule = compiled(conf, 'AUTOMATED_RELEASE')
    if rule is None:
        return [*problems, 'docs/source/conf.py compiles no AUTOMATED_RELEASE']
    problems += [f'AUTOMATED_RELEASE does not build {tag}' for tag in BUILT if not rule.fullmatch(tag)]
    return problems + [f'AUTOMATED_RELEASE builds {tag}' for tag in NOT_BUILT if rule.fullmatch(tag)]


def shipped(*paths: Path) -> None:
    """Skip the caller where one of ``paths`` is missing, as the source distribution leaves each out."""
    for path in paths:
        if not path.exists():
            raise unittest.SkipTest(f'{path.relative_to(ROOT).as_posix()} is not shipped in the source distribution')


class _PageTests(unittest.TestCase):
    """Reads the page, skipping where it is not shipped."""

    def setUp(self) -> None:
        shipped(DOC)
        self.page = DOC.read_text(encoding='utf-8')

    def edited(self, old: str, new: str) -> str:
        """The page with ``old``, which it holds once, replaced by ``new``."""
        self.assertEqual(self.page.count(old), 1, f'{old!r} is not on the page once')
        return self.page.replace(old, new)


class _WorkflowTests(_PageTests):
    """Reads the page and every workflow file, skipping where either is not shipped or PyYAML is missing."""

    def setUp(self) -> None:
        super().setUp()
        shipped(_workflows.WORKFLOWS)
        files = sorted([*_workflows.WORKFLOWS.glob('*.yml'), *_workflows.WORKFLOWS.glob('*.yaml')])
        self.documents = {path.name: _workflows.load(path.name) for path in files}

    def copied(self) -> dict[str, Any]:
        """The parsed workflow files, to break one fact in."""
        return copy.deepcopy(self.documents)


class TestTheAppSetup(_WorkflowTests):
    """*The Release App*'s one-time setup, against the jobs spending the App's token."""

    def test_it_names_what_the_workflows_need(self) -> None:
        self.assertEqual(setup_problems(self.page, self.documents), [])

    def test_a_dropped_name_is_caught(self) -> None:
        cases = {
            'a permission': ('**Contents**, **Pull requests** and **Workflows**', '**Contents** and **Workflows**',
                             'the setup names no **Pull requests** permission, which a token of the App asks for'),
            'a variable': ('``RELEASE_APP_BOT_ID``, its bot', 'its bot',
                           'the setup names no ``RELEASE_APP_BOT_ID``, which a workflow reads'),
            'an environment': ('``release-app``, for the other jobs', 'another, for the other jobs',
                               "the setup names no ``release-app``, where a job reads the App's key"),
            'a job': (" and Stable Branch's\n``mirror``", '',
                      "the setup does not name Stable Branch's ``mirror``, which reads the App's key"),
        }
        for case, (old, new, want) in cases.items():
            with self.subTest(case):
                self.assertEqual(setup_problems(self.edited(old, new), self.documents), [want])

    def test_a_name_no_job_needs_is_caught(self) -> None:
        cases = {
            'a permission': ('**Contents**, **Pull', '**Contents**, **Issues**, **Pull',
                             ['the setup names the **Issues** permission, which no token of the App asks for']),
            'a variable': ('``RELEASE_APP_BOT_ID``', '``RELEASE_APP_SLUG``',
                           ['the setup names no ``RELEASE_APP_BOT_ID``, which a workflow reads',
                            'the setup names ``RELEASE_APP_SLUG``, which no workflow reads']),
            'an environment': ('``release-app``, for the other jobs',
                               '``release-app`` and ``conda-tag``, for the other jobs',
                               ["the setup names ``conda-tag``, where no job reads the App's key"]),
            'a workflow': ("Python\nVersions'", "Unit Tests', Python\nVersions'",
                           ["the setup names Unit Tests, which has no job reading the App's key"]),
        }
        for case, (old, new, want) in cases.items():
            with self.subTest(case):
                self.assertEqual(setup_problems(self.edited(old, new), self.documents), want)

    def test_a_new_reader_is_caught(self) -> None:
        """A job reading the key in a workflow the setup does not name, with a scope and a variable it lacks."""
        documents = self.copied()
        documents['milestone.yml']['jobs']['app'] = {'environment': 'release-app', 'steps': [
            {'uses': f'actions/create-github-app-token@{"0" * 40}',
             'with': {'client-id': '${{ vars.RELEASE_APP_OTHER_ID }}',
                      'private-key': '${{ secrets.RELEASE_APP_PRIVATE_KEY }}', 'permission-issues': 'write'}},
        ]}
        self.assertEqual(setup_problems(self.page, documents), [
            'the setup names no **Issues** permission, which a token of the App asks for',
            'the setup names no ``RELEASE_APP_OTHER_ID``, which a workflow reads',
            "the setup does not name Milestone's ``app``, which reads the App's key",
            "the setup gives Milestone's ``app`` no scopes, where its token asks for issues write",
        ])
        del documents['milestone.yml']['jobs']['app']['environment']
        self.assertIn("milestone.yml: app reads the App's key in no environment", setup_problems(self.page, documents))

    def test_a_reader_outside_its_steps_or_not_by_name_is_caught(self) -> None:
        """The key read in the workflow's env, by index, in any case, or with every secret, makes a reader."""
        for where, value in (('workflow', '${{ secrets.RELEASE_APP_PRIVATE_KEY }}'),
                             ('job', "${{ secrets['RELEASE_APP_PRIVATE_KEY'] }}"),
                             ('job', '${{ SECRETS.release_app_private_key }}'), ('job', '${{ toJSON(secrets) }}')):
            with self.subTest(where=where, value=value):
                documents = self.copied()
                target = documents['milestone.yml']
                target = target['jobs']['milestone'] if where == 'job' else target
                target.setdefault('env', {})['LEAK'] = value
                self.assertIn("milestone.yml: milestone reads the App's key in no environment",
                              setup_problems(self.page, documents))

    def test_a_job_given_the_wrong_scopes_is_caught(self) -> None:
        """Each job's scopes are held to its own token, so two jobs swapping theirs are caught."""
        versions, develop = "Python Versions' ``pr``", "Sync Develop's ``pr``"
        kinds = "Issue and PR Kinds' ``pr``"
        cases = {
            'two jobs swapped': (
                f'{versions} and\n   {kinds}, and contents, pull requests and workflows write for\n   {develop}',
                f'{develop} and\n   {kinds}, and contents, pull requests and workflows write for\n   {versions}',
                [f'the setup gives {versions} contents, pull requests and workflows write, where its token asks for '
                 'contents and pull requests write',
                 f'the setup gives {develop} contents and pull requests write, where its token asks for contents, '
                 'pull requests and workflows write']),
            'a job left out': ('``github``\n   and ``mirror``,', '``github``,',
                               ["the setup gives Stable Branch's ``mirror`` no scopes, where its token asks for "
                                'contents and workflows write']),
            # A workflow name holding a lower-case word.
            'a job of Issue and PR Kinds left out': (f' and\n   {kinds},', ',', [
                f'the setup gives {kinds} no scopes, where its token asks for contents and pull requests write']),
            'a bare id two jobs share': (f'write for {versions}', 'write for ``pr``', [
                "the setup gives scopes to ``pr``, which is not one job reading the App's key",
                f'the setup gives {versions} no scopes, where its token asks for contents and pull requests write']),
        }
        for case, (old, new, want) in cases.items():
            with self.subTest(case):
                self.assertEqual(setup_problems(self.edited(old, new), self.documents), want)

    def test_a_bare_id_is_create_releases_though_another_workflow_has_it(self) -> None:
        """Milestone's ``github`` also reads the key, so the setup's bare ``github`` names Create Release's."""
        documents = self.copied()
        documents['milestone.yml']['jobs']['github'] = {'environment': 'release-app', 'steps': [
            {'uses': f'actions/create-github-app-token@{"0" * 40}',
             'with': {'client-id': '${{ vars.RELEASE_APP_CLIENT_ID }}',
                      'private-key': '${{ secrets.RELEASE_APP_PRIVATE_KEY }}', 'permission-contents': 'write'}},
        ]}
        self.assertEqual(setup_problems(self.page, documents), [
            "the setup does not name Milestone's ``github``, which reads the App's key",
            "the setup gives Milestone's ``github`` no scopes, where its token asks for contents write"])

    def test_a_jobs_scopes_add_up_across_clauses(self) -> None:
        page = self.edited('write for ``github``\n   and ``mirror``,',
                           'write for ``github``,\n   contents write for ``mirror``, workflows write for ``mirror``,')
        self.assertEqual(setup_problems(page, self.documents), [])

    def test_a_scope_one_token_gains_is_caught(self) -> None:
        """Caught job by job: another token asks for the scope too, so the setup's permissions already name it."""
        documents = self.copied()
        mint = next(step for step in documents['cron-python-versions.yml']['jobs']['pr']['steps']
                    if step.get('id') == 'app')
        mint['with']['permission-workflows'] = 'write'
        self.assertEqual(setup_problems(self.page, documents), [
            "the setup gives Python Versions' ``pr`` contents and pull requests write, where its token asks for "
            'contents, pull requests and workflows write'])


class TestTheJobNames(unittest.TestCase):
    """A job is read by its workflow's whole name, which may hold a lower-case word; neither file is read."""

    NAMES = frozenset({'Issue and PR Kinds', 'Python Versions', 'Sync Develop'})

    def test_a_name_with_a_lower_case_word_is_one_workflow(self) -> None:
        named_job, scoped_job, _ = job_patterns(self.NAMES)
        for pattern in (named_job, scoped_job):
            with self.subTest(pattern=pattern.pattern):
                self.assertEqual([(found['workflow'], found['job']) for found in pattern.finditer(
                    "for Issue and PR Kinds' ``pr``")], [('Issue and PR Kinds', 'pr')])
        scopes = frozenset({('contents', 'write'), ('pull requests', 'write')})
        self.assertEqual(stated_scopes("contents and pull requests write for Python Versions' ``pr`` and Issue and "
                                       "PR Kinds' ``pr``.", self.NAMES),
                         {('Python Versions', 'pr'): scopes, ('Issue and PR Kinds', 'pr'): scopes})

    def test_the_words_before_a_name_are_not_its_own(self) -> None:
        named_job, _, _ = job_patterns(self.NAMES)
        for text, expected in (("Python Versions and Sync Develop's ``pr``", [('Sync Develop', 'pr')]),
                               ("Python Versions' and Sync Develop's ``pr``", [('Sync Develop', 'pr')]),
                               ("PySync Develop's ``pr``", [])):
            with self.subTest(text=text):
                self.assertEqual([(found['workflow'], found['job']) for found in named_job.finditer(text)], expected)


class TestTheEnvironments(_WorkflowTests):
    """*Environments and Credentials*, against the jobs naming each environment."""

    def test_it_names_every_job_an_environment_reaches(self) -> None:
        self.assertEqual(environment_problems(self.page, self.documents), [])

    def test_a_dropped_sharer_is_caught(self) -> None:
        page = self.edited("which Sync Develop's\n``merge`` names too", 'which another job names too')
        self.assertEqual(environment_problems(page, self.documents),
                         ["the prose does not name Sync Develop's ``merge``, which names ``conda-tag`` too"])

    def test_a_sharer_the_files_do_not_give_is_caught(self) -> None:
        documents = self.copied()
        del documents['sync-develop.yml']['jobs']['merge']['environment']
        self.assertEqual(environment_problems(self.page, documents),
                         ["the prose names Sync Develop's ``merge``, which names none of the table's environments"])

    def test_a_new_sharer_is_caught(self) -> None:
        documents = self.copied()
        documents['stable-branch.yml']['jobs']['mirror']['environment'] = {'name': 'anaconda'}
        self.assertEqual(environment_problems(self.page, documents),
                         ["the prose does not name Stable Branch's ``mirror``, which names ``anaconda`` too"])

    def test_a_table_off_the_jobs_is_caught(self) -> None:
        documents = self.copied()
        documents[RELEASE]['jobs']['pypi']['environment'] = 'testpypi'
        problems = environment_problems(self.page, documents)
        self.assertEqual(len(problems), 1, problems)
        self.assertTrue(problems[0].startswith('the table pairs '), problems)

    def test_a_table_it_cannot_read_is_refused(self) -> None:
        with self.assertRaisesRegex(AssertionError, 'no table this test can read'):
            environment_problems(self.edited('.. list-table::', '.. table::'), self.documents)


class TestTheEnvironmentSettings(_WorkflowTests):
    """The settings Create Release needs and no test can read, against where each environment's jobs run."""

    def setUp(self) -> None:
        super().setUp()
        self.workflow = (_workflows.WORKFLOWS / RELEASE).read_text(encoding='utf-8')

    def test_the_page_and_the_header_say_them(self) -> None:
        self.assertEqual(settings_problems(self.page, self.workflow, self.documents), [])

    def test_a_dropped_setting_is_caught(self) -> None:
        page = self.edited('creates\n   it with no protection rules', 'creates\n   it')
        self.assertEqual(self.workflow.count('at "No restriction"'), 1)
        workflow = self.workflow.replace('at "No restriction"', 'as they are')
        self.assertEqual(settings_problems(page, workflow, self.documents), [
            "the page does not say 'no protection rules'", 'Create Release\'s header does not say \'No restriction\''])

    def test_a_main_only_policy_off_main_is_caught(self) -> None:
        for condition in ("${{ vars.RELEASE_APP_CLIENT_ID != '' }}",
                          "${{ github.ref == 'refs/heads/main' || github.event_name == 'workflow_dispatch' }}"):
            with self.subTest(condition=condition):
                documents = self.copied()
                documents['stable-branch.yml']['jobs']['mirror']['if'] = condition
                self.assertEqual(settings_problems(self.page, self.workflow, documents), [
                    "the page limits ``release-app`` to ``main``, where Stable Branch's ``mirror`` runs on any ref",
                    "``release-app`` is not left at No restriction, where Stable Branch's ``mirror`` runs on any ref"])
        page = self.edited('``release-app``, for the other', '``conda-tag`` and ``release-app``, for the other')
        self.assertEqual(settings_problems(page, self.workflow, self.documents), [
            "the page limits ``conda-tag`` to ``main``, where Create Release's ``tag`` runs on any ref"])

    def test_a_job_runs_on_a_tag_only_where_a_push_of_tags_alone_starts_it(self) -> None:
        job = {'if': "${{ vars.RELEASE_APP_CLIENT_ID != '' }}"}
        for triggers, expected in (({'push': {'tags': ['v*']}}, {'the v* tag'}),
                                   ({'push': {'tags': ['v*']}, 'workflow_dispatch': None}, {'any ref'}),
                                   ({'push': {'tags': ['v*'], 'branches': ['main']}}, {'any ref'})):
            with self.subTest(triggers=triggers):
                self.assertEqual(runs_on({'on': triggers}, job), frozenset(expected))

    def test_an_environment_off_the_table_is_caught(self) -> None:
        documents = self.copied()
        documents['milestone.yml']['jobs']['milestone']['environment'] = 'testpypi'
        self.assertEqual(settings_problems(self.page, self.workflow, documents), [
            "``testpypi`` is not left at No restriction, where Milestone's ``milestone`` runs on any ref"])


class TestTheReleaseDocumentation(_PageTests):
    """*Documentation Hosting*, against :file:`util/pages_versions.py` and :file:`docs/source/conf.py`."""

    def setUp(self) -> None:
        super().setUp()
        shipped(SCRIPT, CONF)
        self.script = SCRIPT.read_text(encoding='utf-8')
        self.conf = CONF.read_text(encoding='utf-8')

    def problems(self, page: str | None = None, script: str | None = None,
                 conf: str | None = None) -> list[str]:
        """:func:`documentation_problems`, over the files but where one is given."""
        return documentation_problems(page or self.page, script or self.script, conf or self.conf)

    def test_it_names_what_keeps_an_unbuilt_tag_off_read_the_docs(self) -> None:
        self.assertEqual(self.problems(), [])

    def test_a_dropped_or_renamed_name_is_caught(self) -> None:
        page = self.edited(f'joins {UNBUILT}', "joins the script's list")
        self.assertEqual(self.problems(page=page), [f'the section does not name {UNBUILT}'])
        page = self.edited('``AUTOMATED_RELEASE`` in', '``RELEASE`` in')
        self.assertEqual(self.problems(page=page), [f'the section does not name {RULE}'])
        script = re.sub(r'(?m)^UNBUILT\b', 'NOT_BUILT', self.script)
        self.assertEqual(self.problems(script=script), ['util/pages_versions.py assigns no UNBUILT'])
        self.assertEqual(self.script.count("VERSIONS = 'versions.json'"), 1)
        script = self.script.replace("VERSIONS = 'versions.json'", "VERSIONS = 'releases.json'")
        self.assertEqual(self.problems(script=script),
                         ['the section does not name ``releases.json``, the file util/pages_versions.py writes'])
        conf = re.sub(r'(?m)^AUTOMATED_RELEASE =', 'RELEASE_TAG =', self.conf)
        self.assertEqual(self.problems(conf=conf), ['docs/source/conf.py compiles no AUTOMATED_RELEASE'])

    def test_a_rule_building_other_tags_is_caught(self) -> None:
        rule = r"re.compile(r'v\d+\.\d+\.\d+(?:\.post\d+)?')"
        self.assertEqual(self.conf.count(rule), 1)
        for pattern, found in ((r"re.compile(r'v\d+\.\d+\.\d+(?:(?:a|b|rc)\d+)?(?:\.post\d+)?')",
                                ['AUTOMATED_RELEASE builds v1.4.0a1', 'AUTOMATED_RELEASE builds v1.4.0b1',
                                 'AUTOMATED_RELEASE builds v1.3.0rc1']),
                               (r"re.compile(r'v\d+\.\d+\.\d+(?:\.dev\d+)?')",
                                ['AUTOMATED_RELEASE does not build v1.3.0.post3',
                                 'AUTOMATED_RELEASE builds v1.4.0.dev1'])):
            with self.subTest(pattern=pattern):
                self.assertEqual(self.problems(conf=self.conf.replace(rule, pattern)), found)


if __name__ == '__main__':
    unittest.main()
