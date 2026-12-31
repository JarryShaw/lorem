"""Recompute the Python version tiers in :file:`.github/python-versions.toml` (#137).

:file:`.github/workflows/cron-python-versions.yml` runs this weekly. It reads
these sources:

``release-cycle``
    python.org's release cycle, ``https://peps.python.org/api/release-cycle.json``:
    each CPython branch's ``status``.
``pypy``
    PyPy's releases, ``https://downloads.python.org/pypy/versions.json``.
``manifest``
    setup-python's builds, ``actions/python-versions``' ``versions-manifest.json``,
    per ``platform``, ``platform_version`` and ``arch``.
``runner-images``
    ``actions/runner-images``' README, whose image table says which images GitHub
    hosts and which one each label is. The manifest alone cannot say: it still
    lists builds for retired images.

The labels whose builds count are read from the workflows, not written here
(:func:`workflow_labels`): the label the matrix jobs fall back to (``matrix.os ||
'ubuntu-latest'``), each label of a literal ``os`` axis, and the ``runs-on`` of
each job installing ``latest``, but a job with ``continue-on-error: true``, whose
failure fails no run. A ``-latest`` label counts as its image and every newer one
in the table, since GitHub moves the label to the newest image.

The rules, from the owner's ruling on #132:

supported
    ``bugfix`` and ``security``. A version the file does not list yet is held,
    reported rather than written, until setup-python has a stable build of it
    for every ``supported`` label; a listed one lacking one stays, with a warning.
``latest``
    The newest supported CPython, as :func:`python_versions.load` requires, so a
    new version is held the same way for every label a job installs ``latest`` on.
KTLO
    ``end-of-life``, for a version the file lists, since an end-of-life version at
    or above the floor stays until 3.0.0 (#185). A version setup-python builds for
    every image ``ubuntu-latest`` may mean has no ``runner``; otherwise it names the
    newest hosted Ubuntu image that has a build. A version with none leaves CI, as
    the ruling allows once setup-python can no longer build it.
pre-release
    ``feature`` or ``prerelease`` once setup-python has a build. No workflow runs
    pre-release legs, and :func:`python_versions.load` refuses the tier, so such
    a version is reported (:data:`HELD`) rather than written.

PyPy has no release cycle of its own: the Python versions of its newest stable
release are supported, an older one the file lists stays KTLO while a stable
build of it remains, and one found only in a numbered pre-release is a
pre-release. A version enters the file as supported or pre-release; an
end-of-life version the file does not list is never added.

The tier file is rewritten line by line: a version whose entry is unchanged keeps
its line byte for byte, so comments and the layout survive, and a run that changes
nothing writes nothing. The prose that restates the tiers is regenerated with it
(:data:`CLAIMS`, :data:`REWRITERS`), but nothing under :file:`.github/workflows/`:
an App installation token needs the ``workflows`` permission to push a change
there, and the job's token has contents and pull requests only. Nor does it retire
a job whose matrix the new tiers leave empty: the proposal names the job as a
manual step.

Its commands:

``update``
    Recompute, print what changed, and with ``--write`` rewrite the files.
    ``--out`` writes the proposal (the changed files, the plan, the commit
    message) for the ``pr`` job. Where the rewrite changes something,
    ``--proposal-branch`` reads every commit that branch holds ahead of
    :data:`BASE`, merges of :data:`BASE` left out, while its pull request is open:
    when one carries this proposal, hand edits on top or not, it is not proposed
    again, and when the branch holds commits this job did not make and proposes
    something else, ``update`` refuses as ``publish`` would, rather than start
    ``pr`` for a refusal. A commit is this job's by :data:`TRAILER` and the release
    App's committer (:func:`app_committer`), so a fix amended into it, or GitHub's
    "Update with rebase" of it, is not (#193): the branch is read by trailer, and
    again by that committer only where its open pull request holds one commit,
    whose trailer proposes something else. A branch with no open pull request was
    merged or closed, and is proposed afresh.
``body``
    Render the pull request body from a proposal, with the audit's result.
``report``
    Write the run's report for the ``discussion`` job, from the plan ``update``
    wrote and the outcomes the step passes in its environment.
``publish``
    In the ``pr`` job: commit the proposal on :data:`BRANCH`, force-push that
    branch only, or recreate it from :data:`BASE` when it has no open pull
    request, and open its pull request or update the open one. Where GitHub
    refuses the push because moving the branch would change a workflow file
    :data:`BASE` changed since, it deletes the branch and pushes it afresh, which
    closes the open pull request and opens a new one.

"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import importlib.util
import itertools
import json
import os
import pathlib
import re
import shutil
import subprocess  # nosec: B404
import sys
import tempfile
import time
import tomllib
from typing import TYPE_CHECKING, NamedTuple

try:  # run as `python util/<script>.py`, with util/ first on sys.path
    import _actions
except ImportError:  # imported as util.<script>, or loaded by path, from the repository root
    from util import _actions

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping
    from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[1]
#: Repository-relative paths.
TIER_FILE = '.github/python-versions.toml'
WORKFLOW_DIR = '.github/workflows'
TEMPLATE = '.github/PULL_REQUEST_TEMPLATE.md'

#: The branch the proposal lives on, and the pull request's base.
BRANCH = 'bot/python-versions'
BASE = 'main'
#: The commit trailer naming the proposal, by :func:`fingerprint`.
TRAILER = 'Python-Versions-Proposal'
#: The audit the ``detect`` job runs on the rewritten tree: the module that holds
#: the workflows and the prose to the file.
AUDIT = ('tests.project.test_ci_python_versions',)
#: Tiers :func:`python_versions.load` refuses, so a version in one is reported, not written.
HELD = ('pre-release',)
#: The job whose blocking legs :data:`RULESETS` require by name, besides the aggregate.
REQUIRED_JOB = ('python-compatibility.yml', 'compatibility')
REQUIRED_AGGREGATE = 'Required checks passed'
#: The rulesets requiring those contexts, by id, with the branch each protects.
RULESETS = (('30924138', 'main'), ('30924141', 'develop'))
#: What GitHub answers a push that changes a workflow file without the permission.
WORKFLOWS_REFUSAL = 'without `workflows` permission'

#: How a workflow runs :file:`util/python_versions.py`, and reads its outputs and labels.
SCRIPT_STEP = 'python3 util/python_versions.py --github-output'
READ = re.compile(r'\$\{\{\s*(fromJSON\(\s*)?((?:needs|steps)\.[\w-]+\.outputs\.[\w-]+)\s*\)?\s*\}\}')
REF = re.compile(r'(needs|steps)\.([\w-]+)\.outputs\.([\w-]+)')
DEFAULT_LABEL = re.compile(r"\$\{\{\s*matrix\.os\s*\|\|\s*'([^']+)'\s*\}\}")
AXIS_LABEL = re.compile(r'\$\{\{\s*matrix\.os\s*\}\}')


def _load_python_versions() -> Any:
    """:file:`util/python_versions.py`, the tier file's reader, beside this script."""
    spec = importlib.util.spec_from_file_location('python_versions', pathlib.Path(__file__).with_name(
        'python_versions.py'))
    assert spec is not None and spec.loader is not None  # nosec: B101
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pv = _load_python_versions()


###############################################################################
# Sources
###############################################################################


class Source(NamedTuple):
    """Where one source is fetched from, the file it is saved as, and its format."""

    url: str
    filename: str
    kind: str


SOURCES = {
    'release-cycle': Source('https://peps.python.org/api/release-cycle.json', 'release-cycle.json', 'json'),
    'pypy': Source('https://downloads.python.org/pypy/versions.json', 'pypy-versions.json', 'json'),
    'manifest': Source('https://raw.githubusercontent.com/actions/python-versions/main/versions-manifest.json',
                       'versions-manifest.json', 'json'),
    'runner-images': Source('https://raw.githubusercontent.com/actions/runner-images/main/README.md',
                            'runner-images-readme.md', 'text'),
}


def fetch(name: str, attempts: int = 3) -> str:
    """Source ``name``'s text, retried on a network error or an HTTP error status.

    :mod:`requests` is imported here rather than at the top: ``detect`` installs
    it, but ``pr`` runs ``publish`` on the runner's own ``python3`` with nothing
    installed, and ``publish`` never fetches.

    """
    import requests  # pylint: disable=import-outside-toplevel

    source = SOURCES[name]
    for attempt in range(attempts):
        try:
            response = requests.get(source.url, timeout=60,
                                    headers={'User-Agent': 'lorem cron-python-versions (#137)'})
            response.raise_for_status()
            return response.content.decode('utf-8')
        except OSError as error:  # every requests.RequestException is one
            if attempt + 1 == attempts:
                raise OSError(f'{source.url}: {error}') from error
            time.sleep(5 * (attempt + 1))
    raise AssertionError('unreachable')  # pragma: no cover


def read_sources(directory: pathlib.Path | None = None) -> dict[str, str]:
    """Every source's text: from ``directory``'s saved files, or fetched."""
    if directory is None:
        return {name: fetch(name) for name in SOURCES}
    return {name: (directory / source.filename).read_text(encoding='utf-8') for name, source in SOURCES.items()}


def parse_sources(texts: dict[str, str]) -> dict[str, Any]:
    return {name: json.loads(texts[name]) if source.kind == 'json' else texts[name]
            for name, source in SOURCES.items()}


###############################################################################
# Runner images and labels
###############################################################################


class Image(NamedTuple):
    """One hosted image: ``('ubuntu', '24.04', 'x64', ('ubuntu-latest', 'ubuntu-24.04'))``."""

    family: str
    version: str
    arch: str
    labels: tuple[str, ...]


class Target(NamedTuple):
    """What a setup-python build is for: the manifest's ``platform``, ``platform_version`` and ``arch``.

    macOS and Windows builds carry no ``platform_version``, so their target's is :data:`None`.

    """

    platform: str
    version: str | None
    arch: str


#: An image's family and version, at the start of the table's Image cell:
#: ``Windows Server 2025`` reads as ``windows`` 2025.
IMAGE = re.compile(r'(Ubuntu|macOS|Windows)(?:\s+Server)?\s+(\d+(?:\.\d+)?)\b')
#: setup-python's manifest ``platform`` for each family.
PLATFORM = {'ubuntu': 'linux', 'macos': 'darwin', 'windows': 'win32'}
#: A table's delimiter row, between its header and its body.
DELIMITER = re.compile(r'\s*:?-+:?\s*')


def numeric(version: str) -> tuple[int, ...]:
    """``'24.04'`` as ``(24, 4)``, ``'7.3.12rc1'`` as ``(7, 3, 12)``."""
    match = re.match(r'\d+(?:\.\d+)*', version)
    if match is None:
        raise ValueError(f'not a version: {version!r}')
    return tuple(map(int, match.group(0).split('.')))


def cells(line: str) -> list[str]:
    """A table row's cells, as GFM splits it.

    The row splits at each ``|`` no backslash escapes, and ``\\|`` then reads as
    ``|``. GFM applies that before any inline parse, so an escaped pipe stays in
    its cell, in a code span too.

    """
    row = line.strip()
    row = row.removeprefix('|')
    row = row[:-1] if row.endswith('|') and not row.endswith('\\|') else row
    return [cell.strip().replace('\\|', '|') for cell in re.split(r'(?<!\\)\|', row)]


def markdown_tables(text: str) -> list[list[list[str]]]:
    """Each GFM table in ``text``: its rows, header first and without the delimiter row, each a list of cells."""
    tables: list[list[list[str]]] = []
    block: list[str] = []
    for line in [*text.splitlines(), '']:
        if line.lstrip().startswith('|'):
            block.append(line)
            continue
        if len(block) > 1 and all(DELIMITER.fullmatch(cell) for cell in cells(block[1])):
            tables.append([cells(row) for row in [block[0], *block[2:]]])
        block = []
    return tables


def parse_images(text: str) -> list[Image]:
    """The Ubuntu, macOS and Windows rows of the runner-images README's image table.

    The labels are the code spans of the YAML Label cell.

    """
    table = next((rows for rows in markdown_tables(text) if 'YAML Label' in rows[0]), None)
    if table is None:
        raise ValueError('the runner-images README has no table with a "YAML Label" column')
    columns = table[0]
    try:
        image, arch, label = columns.index('Image'), columns.index('Architecture'), columns.index('YAML Label')
    except ValueError as error:
        raise ValueError(f'the runner-images table has columns {columns}') from error
    images = []
    for row in table[1:]:
        if len(row) <= max(image, arch, label):
            continue
        match = IMAGE.match(row[image])
        if match is None:
            continue
        labels = tuple(re.findall(r'`([^`]+)`', row[label]))
        images.append(Image(match.group(1).lower(), match.group(2), row[arch], labels))
    if not any(found.family == 'ubuntu' for found in images):
        raise ValueError('the runner-images README lists no Ubuntu image')
    return images


def target_of(image: Image) -> Target:
    return Target(PLATFORM[image.family], image.version if image.family == 'ubuntu' else None, image.arch)


def label_targets(label: str, images: list[Image]) -> list[Target]:
    """What a job on ``label`` installs from: its image, and for ``-latest`` every newer one."""
    image = next((found for found in images if label in found.labels), None)
    if image is None:
        raise ValueError(f'{label!r} is a label the runner-images README does not list')
    chosen = [image]
    if label.endswith('-latest'):
        chosen += [found for found in images if (found.family, found.arch) == (image.family, image.arch)
                   and numeric(found.version) > numeric(image.version)]
    return sorted({target_of(found) for found in chosen}, key=lambda t: (t.platform, t.version or '', t.arch))


def runner_images(images: list[Image], arch: str) -> list[tuple[Image, str]]:
    """The hosted Ubuntu images a version may name as its ``runner``, newest first, with that label."""
    found = []
    for image in images:
        label = next((name for name in image.labels if pv.RUNNER.fullmatch(name)), None)
        if image.family == 'ubuntu' and image.arch == arch and label is not None:
            found.append((image, label))
    return sorted(found, key=lambda pair: numeric(pair[0].version), reverse=True)


def describe(target: Target) -> str:
    return f'{target.platform} {target.version} {target.arch}' if target.version else \
        f'{target.platform} {target.arch}'


###############################################################################
# The workflows
###############################################################################


def load_workflows(root: pathlib.Path) -> dict[str, dict[str, Any]]:
    """Every workflow under ``root``, parsed, with the top-level ``on`` key spelt ``'on'``."""
    import yaml  # pylint: disable=import-outside-toplevel

    found = {}
    for path in sorted((root / WORKFLOW_DIR).glob('*.yml')):
        spec = yaml.safe_load(path.read_text(encoding='utf-8'))
        found[path.name] = {('on' if key is True else key): value for key, value in spec.items()}
    return found


def script_output(workflows: dict[str, Any], name: str, job_id: str, ref: str) -> str | None:
    """The :file:`util/python_versions.py` output reference ``ref`` in job ``job_id`` ends at, if any."""
    jobs = workflows[name].get('jobs') or {}
    match = REF.fullmatch(ref)
    assert match is not None  # nosec: B101
    kind, target, output = match.groups()
    if kind == 'needs':
        value = ((jobs.get(target) or {}).get('outputs') or {}).get(output)
        inner = READ.fullmatch(str(value).strip()) if value is not None else None
        if inner is None or inner.group(1):
            return None
        return script_output(workflows, name, target, inner.group(2))
    step = next((step for step in (jobs.get(job_id) or {}).get('steps', []) if step.get('id') == target), None)
    if step is None or str(step.get('run', '')).strip() != SCRIPT_STEP:
        return None
    return output


#: :func:`resolve`'s answer for text that reads no script output.
NOTHING = object()


def resolve(workflows: dict[str, Any], name: str, job_id: str, text: Any, values: dict[str, str]) -> Any:
    """What ``text`` reads from the script's outputs ``values``, or :data:`NOTHING`."""
    match = READ.fullmatch(str(text).strip())
    if match is None:
        return NOTHING
    output = script_output(workflows, name, job_id, match.group(2))
    if output is None:
        return NOTHING
    return json.loads(values[output]) if match.group(1) else values[output]


#: A matrix a docs-only or test-only pull request cuts,
#: ``fromJSON(<light> && <cut matrix> || <full matrix>)``; group 1 is the full one.
LIGHT = re.compile(r"\$\{\{\s*fromJSON\(\s*needs\.changes\.outputs\.[\w-]+\s*==\s*'true'\s*&&\s*"
                   r"(?:needs|steps)\.[\w-]+\.outputs\.[\w-]+\s*\|\|\s*((?:needs|steps)\.[\w-]+\.outputs\.[\w-]+)"
                   r"\s*\)\s*\}\}")


def matrix_spec(workflows: dict[str, Any], name: str, job_id: str, values: dict[str, str]) -> dict[str, Any] | None:
    """Job ``job_id``'s ``strategy.matrix`` read from ``values``, or :data:`None` if it reads none.

    A :data:`LIGHT` matrix is read as a push expands it, its full one.

    """
    raw = (workflows[name]['jobs'][job_id].get('strategy') or {}).get('matrix')
    if not isinstance(raw, str):
        return None
    light = LIGHT.fullmatch(raw.strip())
    if light is not None:
        raw = '${{ fromJSON(%s) }}' % light.group(1)
    found = resolve(workflows, name, job_id, raw, values)
    return found if isinstance(found, dict) else None


def expand(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """The legs GitHub expands ``spec`` to, in its order.

    The original combinations are the base axes' product. Each ``include``
    entry, by GitHub's documented rule, is merged into every original
    combination whose axes' values it matches, or, matching none, added as a
    combination of its own after the originals. The script writes no
    ``exclude``.

    """
    spec = dict(spec)
    include = spec.pop('include', [])
    originals: list[dict[str, Any]] = [{}] if spec else []
    for key, axis in spec.items():
        originals = [dict(combo, **{key: str(value)}) for combo in originals for value in axis]
    added: list[dict[str, Any]] = []
    for entry in include:
        entry = {key: str(value) if key in spec else value for key, value in entry.items()}
        matched = [combo for combo in originals if all(combo[key] == value for key, value in entry.items()
                                                       if key in spec)]
        for combo in matched:
            combo.update(entry)
        if not matched:
            added.append(dict(entry))
    return originals + added


EXPRESSION = re.compile(r'\$\{\{\s*(.*?)\s*\}\}')
#: What :data:`REQUIRED_JOB`'s name gives each leg by, without which every leg's context is alike.
LEG = re.compile(r'\$\{\{\s*matrix\.python-version\s*\}\}')


def evaluate(expression: str, leg: dict[str, Any]) -> str:
    """The expression shapes job names use: ``matrix.K``, ``matrix.K && 'A' || 'B'``, ``matrix.K || 'A'``."""
    match = re.fullmatch(r'matrix\.([\w-]+)', expression)
    if match:
        value = leg.get(match.group(1))
        return '' if value is None else str(value)
    match = re.fullmatch(r"matrix\.([\w-]+)\s*&&\s*'([^']*)'\s*\|\|\s*'([^']*)'", expression)
    if match:
        return match.group(2) if leg.get(match.group(1)) not in (None, False, '', 0) else match.group(3)
    match = re.fullmatch(r"matrix\.([\w-]+)\s*\|\|\s*'([^']*)'", expression)
    if match:
        value = leg.get(match.group(1))
        return match.group(2) if value in (None, False, '', 0) else str(value)
    raise ValueError(f'cannot evaluate ${{{{ {expression} }}}} in a job name')


def render_name(template: str, leg: dict[str, Any]) -> str:
    return EXPRESSION.sub(lambda match: evaluate(match.group(1), leg), template)


def matrix_legs(workflows: dict[str, Any], values: dict[str, str]) -> dict[tuple[str, str], list[dict[str, Any]]]:
    """Every job whose matrix reads the script, as ``(workflow, job)``: its legs."""
    found = {}
    for name, spec in workflows.items():
        for job_id in (spec.get('jobs') or {}):
            matrix = matrix_spec(workflows, name, job_id, values)
            if matrix is not None:
                found[(name, job_id)] = expand(matrix)
    return found


#: The suffix of a job holding only the KTLO legs of the job named without it.
KTLO_JOB_SUFFIX = '-ktlo'


def leg_names(workflows: dict[str, Any], values: dict[str, str]) -> dict[tuple[str, str], dict[str, str]]:
    """Each such job's check-run names, by leg version, a KTLO job's under its gating twin's.

    A version moving to KTLO moves from ``test`` to ``test-ktlo``; keyed together,
    its check run reads as renamed.

    """
    found: dict[tuple[str, str], dict[str, str]] = {}
    for (name, job_id), legs in matrix_legs(workflows, values).items():
        template = str(workflows[name]['jobs'][job_id].get('name', job_id))
        twin = job_id.removesuffix(KTLO_JOB_SUFFIX)
        found.setdefault((name, twin), {}).update(
            (str(leg.get('python-version')), render_name(template, leg)) for leg in legs)
    return found


def required_contexts(workflows: dict[str, Any], values: dict[str, str]) -> list[str]:
    """:data:`RULESETS`' required contexts for ``values``: the aggregate, and :data:`REQUIRED_JOB`'s blocking legs.

    A KTLO leg never blocks (#132), so it is never proposed as required. A job whose
    name gives no leg's version is refused, as one whose legs come from no matrix the
    tier file writes is.

    """
    name, job_id = REQUIRED_JOB
    found = matrix_legs(workflows, values)
    if (name, job_id) not in found or not LEG.search(str(workflows[name]['jobs'][job_id].get('name', ''))):
        raise ValueError(f'{name} {job_id} names its legs from no matrix the tier file writes')
    template = str(workflows[name]['jobs'][job_id]['name'])
    return [REQUIRED_AGGREGATE] + [render_name(template, leg) for leg in found[(name, job_id)]
                                   if leg.get('ktlo') is not True]


def needed_by(workflow: dict[str, Any], job_id: str) -> list[str]:
    """The jobs of ``workflow`` whose ``needs:`` lists ``job_id``."""
    found = []
    for other, job in (workflow.get('jobs') or {}).items():
        needs = job.get('needs') or []
        if job_id in ([needs] if isinstance(needs, str) else needs):
            found.append(other)
    return found


def emptied_jobs(workflows: dict[str, Any], before: dict[str, str], after: dict[str, str],
                 why: dict[str, str]) -> list[str]:
    """A manual step for each job whose matrix the tiers ``after`` leave with no leg.

    The updater retires nothing: dropping a job is a workflow edit, which ``pr``'s
    token cannot push, and the owner's call. So the tiers are written as computed,
    and the job is named here, with each version ``why`` says leaves it and the
    jobs that need it. A matrix that was empty already is not one this update
    empties.

    """
    old, new = matrix_legs(workflows, before), matrix_legs(workflows, after)
    found = []
    for name, job_id in sorted(job for job, legs in old.items() if legs and not new.get(job)):
        versions = dict.fromkeys(str(leg.get('python-version')) for leg in old[(name, job_id)])
        reasons = ' and '.join(why.get(version, f'{version} leaves it') for version in versions)
        needs = needed_by(workflows[name], job_id)
        needed = f' (and its `needs:` in {", ".join(f"`{job}`" for job in needs)})' if needs else ''
        found.append(f'{name}: `{job_id}` would have no leg left once {reasons}; retire or remove the '
                     f'job{needed} before merging this update')
    return found


def setup_steps(job: dict[str, Any]) -> list[dict[str, Any]]:
    return [step for step in job.get('steps', []) if str(step.get('uses', '')).startswith('actions/setup-python@')]


def workflow_labels(workflows: dict[str, Any]) -> dict[str, list[str]]:
    """The runner labels each tier is installed on, read from the jobs' ``runs-on``.

    ``default``
        Where a version without ``runner`` runs: the label a ``matrix.os || '...'``
        falls back to, or the literal ``runs-on`` of a job installing a matrix leg.
    ``supported``
        ``default``, plus each label of a literal ``os`` axis.
    ``latest``
        The ``runs-on`` of every job whose setup-python reads ``latest``, or the
        label its ``matrix.os || '...'`` falls back to, but a job with
        ``continue-on-error: true``, which fails no run.

    A setup-python step installing neither a matrix leg nor a script output is a
    pin the tier file exempts, and counts in none of them.

    """
    default: set[str] = set()
    axis: set[str] = set()
    latest: set[str] = set()
    for name, spec in workflows.items():
        for job_id, job in (spec.get('jobs') or {}).items():
            runs_on = str(job.get('runs-on', ''))
            for step in setup_steps(job):
                text = str((step.get('with') or {}).get('python-version', '')).strip()
                read = READ.fullmatch(text)
                output = None if read is None else script_output(workflows, name, job_id, read.group(2))
                if output is None and 'matrix.python-version' not in text:
                    continue
                if output == 'latest':
                    if job.get('continue-on-error') is True:
                        continue
                    match = DEFAULT_LABEL.fullmatch(runs_on)
                    if match:
                        latest.add(match.group(1))
                    elif '${{' in runs_on:
                        raise ValueError(f'{name} {job_id} installs latest on {runs_on!r}, which this cannot read')
                    else:
                        latest.add(runs_on)
                    continue
                match = DEFAULT_LABEL.fullmatch(runs_on)
                if match:
                    default.add(match.group(1))
                elif AXIS_LABEL.fullmatch(runs_on):
                    labels = ((job.get('strategy') or {}).get('matrix') or {}).get('os')
                    if not isinstance(labels, list) or any('${{' in str(label) for label in labels):
                        raise ValueError(f'{name} {job_id} runs on matrix.os, which is not a literal list')
                    axis.update(map(str, labels))
                elif '${{' not in runs_on:
                    default.add(runs_on)
                else:
                    raise ValueError(f'{name} {job_id} runs on {runs_on!r}, which this cannot read')
    if not default or not latest:
        raise ValueError('found no job installing the tiers, or none installing latest')
    return {'default': sorted(default), 'supported': sorted(default | axis), 'latest': sorted(latest)}


###############################################################################
# The tiers
###############################################################################


class Note(NamedTuple):
    """Something a run reports: ``held`` (a version not written), ``warning``, or ``manual``."""

    kind: str
    text: str


class Result(NamedTuple):
    """One implementation's tiers: each version's entry, the reason for it, what to report, and ``latest``."""

    entries: dict[str, dict[str, str]]
    reasons: dict[str, str]
    notes: list[Note]
    latest: str | None = None


class Context(NamedTuple):
    """What every implementation's rule reads: the parsed sources, the images, the labels by tier."""

    sources: dict[str, Any]
    images: list[Image]
    labels: dict[str, list[str]]

    def targets(self, kind: str) -> list[Target]:
        found: set[Target] = set()
        for label in self.labels[kind]:
            found.update(label_targets(label, self.images))
        return sorted(found, key=lambda t: (t.platform, t.version or '', t.arch))


def cpython_builds(manifest: list[dict[str, Any]]) -> dict[str, dict[Target, bool]]:
    """Each minor version's build targets, each mapped to whether a stable build exists."""
    builds: dict[str, dict[Target, bool]] = {}
    for release in manifest:
        match = re.match(r'(\d+)\.(\d+)\.\d+', str(release.get('version', '')))
        if match is None:
            continue
        found = builds.setdefault(f'{match.group(1)}.{match.group(2)}', {})
        for file in release.get('files', []):
            platform = file.get('platform')
            target = Target(platform, file.get('platform_version') if platform == 'linux' else None, file.get('arch'))
            found[target] = found.get(target, False) or bool(release.get('stable'))
    return builds


def has(builds: dict[str, dict[Target, bool]], version: str, targets: Iterable[Target],
        stable: bool = True) -> bool:
    """Whether setup-python builds ``version`` for every target, stable or, with ``stable=False``, any."""
    found = builds.get(version, {})
    return all(target in found and (found[target] or not stable) for target in targets)


def compute_cpython(current: dict[str, dict[str, str]], context: Context) -> Result:
    """CPython's tiers, from python.org's statuses and setup-python's builds."""
    cycle = context.sources['release-cycle']
    builds = cpython_builds(context.sources['manifest'])
    default, supported = context.targets('default'), context.targets('supported')
    arch = {target.arch for target in default if target.platform == 'linux'}
    if len(arch) != 1:
        raise ValueError(f'the default labels {context.labels["default"]} are not one Linux architecture')
    candidates = runner_images(context.images, arch.pop())
    entries: dict[str, dict[str, str]] = {}
    reasons: dict[str, str] = {}
    notes: list[Note] = []
    for version in current:
        if version not in cycle:
            raise ValueError(f'CPython {version} is not in python.org\'s release cycle')
    for version, info in cycle.items():
        if not pv.SPELLING['cpython'].fullmatch(version):
            continue
        status = info.get('status')
        if status in ('bugfix', 'security'):
            reasons[version] = f'python.org status `{status}`'
            missing = ', '.join(describe(target) for target in supported if not has(builds, version, [target]))
            if missing and version not in current:
                notes.append(Note('held', f'{version} ({reasons[version]}) is not added until setup-python has a '
                                          f'stable build of it for {missing}'))
                continue
            entries[version] = {'tier': 'supported'}
            if missing:
                notes.append(Note('warning', f'setup-python has no stable build of supported {version} for {missing}'))
        elif status == 'end-of-life':
            if version not in current:
                continue
            if has(builds, version, default):
                entries[version] = {'tier': 'ktlo'}
                reasons[version] = 'end-of-life; setup-python builds it for `ubuntu-latest`'
                continue
            image = next(((found, label) for found, label in candidates
                          if has(builds, version, [target_of(found)])), None)
            if image is not None:
                entries[version] = {'tier': 'ktlo', 'runner': image[1]}
                reasons[version] = (f'end-of-life; setup-python builds it for {image[1]} but not for every image '
                                    '`ubuntu-latest` may mean')
                continue
            # A leg leaves once setup-python can no longer build it (#185).
            reasons[version] = 'end-of-life, and setup-python builds it for no hosted Ubuntu image, so it leaves'
        elif status in ('feature', 'prerelease'):
            if has(builds, version, default, stable=False):
                entries[version] = {'tier': 'pre-release'}
                reasons[version] = f'python.org status `{status}`, and setup-python has a build'
        else:
            raise ValueError(f'CPython {version}: unknown status {status!r}')

    # The newest version written is `latest`, so where a job installs `latest` holds it.
    latest = None
    newest = [target for target in context.targets('latest') if target not in supported]
    for version in sorted((found for found, entry in entries.items() if entry['tier'] == 'supported'),
                          key=pv.key, reverse=True):
        missing = ', '.join(describe(target) for target in newest if not has(builds, version, [target]))
        if missing and version not in current:
            del entries[version]
            notes.append(Note('held', f'{version} ({reasons[version]}) is not added until setup-python has a '
                                      f'stable build of it for {missing}'))
            continue
        if missing:
            notes.append(Note('warning', f'setup-python has no stable build of `latest` {version} for {missing}'))
        latest = version
        break
    if latest is None:
        raise ValueError('no CPython version would be supported')
    return Result(entries, reasons, notes, latest)


def pypy_line(release: dict[str, Any]) -> str | None:
    """A PyPy release's Python version as ``'3.11'``, or :data:`None` for Python 2."""
    match = re.match(r'3\.(\d+)', str(release.get('python_version', '')))
    return f'3.{match.group(1)}' if match else None


def compute_pypy(current: dict[str, dict[str, str]], context: Context) -> Result:
    """PyPy's tiers, from its releases: the newest stable release's versions are supported."""
    def usable(release: dict[str, Any]) -> bool:
        numbered = re.fullmatch(r'\d+(?:\.\d+)*(?:(?:a|b|rc)\d+)?', str(release.get('pypy_version', '')))
        linux = any(file.get('platform') == 'linux' and file.get('arch') == 'x64' for file in release.get('files', []))
        return pypy_line(release) is not None and numbered is not None and linux

    releases = [release for release in context.sources['pypy'] if usable(release)]
    stable = [release for release in releases if release.get('stable')]
    if not stable:
        raise ValueError('PyPy lists no stable Linux x64 release')
    newest = max(stable, key=lambda release: numeric(release['pypy_version']))['pypy_version']
    last: dict[str, str] = {}
    for release in stable:
        line = str(pypy_line(release))
        if line not in last or numeric(release['pypy_version']) > numeric(last[line]):
            last[line] = release['pypy_version']
    entries: dict[str, dict[str, str]] = {}
    reasons: dict[str, str] = {}
    for line, pypy_version in last.items():
        if numeric(pypy_version) == numeric(newest):
            entries[f'pypy{line}'] = {'tier': 'supported'}
            reasons[f'pypy{line}'] = f'in PyPy {newest}, the newest stable release'
    for version in current:
        if version in entries:
            continue
        line = version[len('pypy'):]
        if line in last:
            entries[version] = {'tier': 'ktlo'}
            reasons[version] = f'not in PyPy {newest}; its newest stable build is PyPy {last[line]}'
        else:
            reasons[version] = 'PyPy has no stable Linux x64 build of it'
    for release in releases:
        line = str(pypy_line(release))
        if not release.get('stable') and line not in last and f'pypy{line}' not in entries:
            entries[f'pypy{line}'] = {'tier': 'pre-release'}
            reasons[f'pypy{line}'] = f'only in PyPy {release["pypy_version"]}, a pre-release'
    return Result(entries, reasons, [])


#: One rule per implementation, keyed as in :data:`python_versions.SPELLING`.
IMPLEMENTATIONS: dict[str, Callable[[dict[str, dict[str, str]], Context], Result]] = {
    'cpython': compute_cpython,
    'pypy': compute_pypy,
}


###############################################################################
# The tier file
###############################################################################


ENTRY = re.compile(r'^"(?P<version>[^"]+)" = \{[^{}]*\}(?P<comment>[ \t]*#.*)?$')
SECTION = re.compile(r'^\[versions\.(?P<impl>[\w-]+)\]$')
LATEST = re.compile(r'^latest = "[^"]*"(?P<rest>.*)$')
#: The optional keys of an entry, in the order the file spells them.
OPTIONAL = ('runner', 'container')


def entry_line(version: str, entry: dict[str, str], comment: str = '') -> str:
    """One version's line, as the file spells it: ``"3.8" = { tier = "ktlo", runner = "ubuntu-24.04" }``."""
    fields = [f'tier = {json.dumps(entry["tier"])}']
    fields += [f'{key} = {json.dumps(entry[key])}' for key in OPTIONAL if key in entry]
    return f'"{version}" = {{ {", ".join(fields)} }}{comment}'


def render_tier_file(text: str, latest: str, versions: dict[str, dict[str, dict[str, str]]]) -> str:
    """``text`` with ``latest`` and each implementation's versions replaced, every other line kept.

    A version whose entry is unchanged keeps its line byte for byte, the file's last
    line without a line ending too, which takes its block's line ending only where a
    line is written after it. ``latest`` is written on the ``latest = "<version>"``
    line, and each ``[versions.<impl>]`` table's entries must be the lines right below
    it; a new version is placed in order among them.

    """
    old = tomllib.loads(text)
    lines = text.splitlines(keepends=True)
    result = []
    seen: set[str] = set()
    index = 0
    while index < len(lines):
        line = lines[index]
        bare = line.rstrip('\r\n')
        ending = line[len(bare):]
        match = LATEST.match(bare)
        if match and not seen:
            if old.get('latest') != latest:
                line = f'latest = {json.dumps(latest)}{match["rest"]}{ending}'
            result.append(line)
            index += 1
            continue
        section = SECTION.match(bare)
        if section is None:
            result.append(line)
            index += 1
            continue
        impl = section['impl']
        result.append(line)
        index += 1
        block: dict[str, tuple[str, str]] = {}
        eol = ending or '\n'
        while index < len(lines):
            found = ENTRY.match(lines[index].rstrip('\r\n'))
            if found is None:
                break
            block[found['version']] = (lines[index], found['comment'] or '')
            eol = lines[index][len(lines[index].rstrip('\r\n')):] or eol
            index += 1
        for number, (version, entry) in enumerate(versions[impl].items(), 1):
            kept = block.get(version)
            if kept is not None and old['versions'][impl].get(version) == entry:
                # Only the file's last line has no ending, and needs one only where a line follows it.
                last = number == len(versions[impl])
                result.append(kept[0] if last or kept[0].endswith(('\n', '\r')) else kept[0] + eol)
            else:
                result.append(entry_line(version, entry, kept[1] if kept else '') + eol)
        seen.add(impl)
    if seen != set(versions):
        raise ValueError(f'{TIER_FILE} has tables for {sorted(seen)}, not {sorted(versions)}')
    rendered = ''.join(result)
    try:
        parsed = tomllib.loads(rendered)
    except tomllib.TOMLDecodeError as error:  # a kept entry outside its block, written twice
        raise ValueError(f'{TIER_FILE}: a version entry sits outside the line block below its table') from error
    if parsed.get('latest') != latest:
        raise ValueError(f'{TIER_FILE} has no line spelt latest = "<version>" to write {latest} on')
    if parsed.get('versions') != versions:
        raise ValueError(f'{TIER_FILE}: a version entry sits outside the line block below its table')
    return rendered


def validate(rendered: str) -> dict[str, Any]:
    """``rendered`` through :func:`python_versions.load`, which every workflow runs."""
    with tempfile.TemporaryDirectory(prefix='python-versions-') as tmp:
        path = pathlib.Path(tmp) / 'python-versions.toml'
        path.write_text(rendered, encoding='utf-8')
        return pv.load(path)


def fingerprint(latest: str, versions: dict[str, Any]) -> str:
    """A proposal's identity: the tiers alone, whatever else moved on :data:`BASE`."""
    canonical = json.dumps({'latest': latest, 'versions': versions}, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:16]


###############################################################################
# The prose that restates the tiers
###############################################################################


#: A line break and the indent after it, which the prose view joins as one space.
SEPARATOR = re.compile(r'[ \t]*\n[ \t]*')


def prose_view(text: str) -> tuple[str, list[int]]:
    """``text`` with its line breaks joined, and each character's offset in ``text`` (-1 for a joined break)."""
    pieces: list[str] = []
    origin: list[int] = []
    position = 0
    for match in SEPARATOR.finditer(text):
        pieces.append(text[position:match.start()])
        origin.extend(range(position, match.start()))
        pieces.append(' ')
        origin.append(-1)
        position = match.end()
    pieces.append(text[position:])
    origin.extend(range(position, len(text)))
    return ''.join(pieces), origin


class Claim(NamedTuple):
    """A sentence restating the tiers: its pattern on the prose view, and each group's value."""

    pattern: str
    values: Callable[[dict[str, Any]], tuple[str, ...] | None]


def apply_claims(text: str, claims: Iterable[Claim], facts: dict[str, Any]) -> tuple[str, list[str]]:
    """``text`` with each claim's groups rewritten, and what could not be."""
    view, origin = prose_view(text)
    edits: list[tuple[int, int, str]] = []
    problems: list[str] = []
    for claim in claims:
        matches = list(re.finditer(claim.pattern, view))
        if len(matches) != 1:
            problems.append(f'`{claim.pattern}` matches {len(matches)} times')
            continue
        values = claim.values(facts)
        if values is None:
            problems.append(f'`{claim.pattern}` cannot state a tier that is empty or has a gap')
            continue
        found = []
        for group, value in enumerate(values, 1):
            start, end = matches[0].span(group)
            offsets = origin[start:end]
            if -1 in offsets:
                problems.append(f'`{claim.pattern}` group {group} spans a line break')
                break
            found.append((offsets[0], offsets[0] + len(offsets), value))
        else:  # a sentence is rewritten whole or not at all
            edits += found
    for start, end, value in sorted(edits, reverse=True):
        text = text[:start] + value + text[end:]
    return text, problems


def stretch(tier: list[str], connector: str) -> str | None:
    """A tier as a sentence names it: ``'3.12'``, or ``'3.11 to 3.15'`` with ``connector`` ``' to '``.

    PyPy's versions lose their ``pypy`` prefix. "3.11 to 3.15" says 3.13 is in the
    tier, so a tier with a version dropped from its middle, or none, is
    :data:`None`, and its sentence is left for a hand edit.

    """
    minors = [pv.key(version)[1] for version in tier]
    if not minors or minors != list(range(minors[0], minors[0] + len(minors))):
        return None
    first, last = f'3.{minors[0]}', f'3.{minors[-1]}'
    return first if first == last else f'{first}{connector}{last}'


def stretches(*tiers: str, connector: str) -> Callable[[dict[str, Any]], tuple[str, ...] | None]:
    """A claim's values: each of ``tiers``, a key of :func:`make_facts`, as :func:`stretch` names it."""
    def values(facts: dict[str, Any]) -> tuple[str, ...] | None:
        named = []
        for name in tiers:
            value = stretch(facts[name], connector)
            if value is None:
                return None
            named.append(value)
        return tuple(named)
    return values


def implementations(connector: str) -> Callable[[dict[str, Any]], tuple[str, ...] | None]:
    """A claim's value naming the KTLO tier, ``'CPython 3.11 and PyPy 3.11'``, or the one implementation it holds.

    An end-of-life version at or above the floor stays KTLO until 3.0.0 (#185), so
    either implementation may have none. A tier with none at all, or with a gap, is
    :data:`None`.

    """
    def values(facts: dict[str, Any]) -> tuple[str, ...] | None:
        named = []
        for name, label in (('ktlo', 'CPython'), ('pypy-ktlo', 'PyPy')):
            if facts[name]:
                value = stretch(facts[name], connector)
                if value is None:
                    return None
                named.append(f'{label} {value}')
        return (' and '.join(named),) if named else None
    return values


def joined(*parts: Callable[[dict[str, Any]], tuple[str, ...] | None]) -> Callable[[dict[str, Any]],
                                                                                   tuple[str, ...] | None]:
    """A claim's values: each of ``parts``' in turn, or :data:`None` if any is."""
    def values(facts: dict[str, Any]) -> tuple[str, ...] | None:
        named: list[str] = []
        for part in parts:
            value = part(facts)
            if value is None:
                return None
            named.extend(value)
        return tuple(named)
    return values


#: A tier as :func:`stretch` names it, with each connector the sentences use.
TO = r'(3\.\d+(?: to 3\.\d+)?)'
THROUGH = r'(3\.\d+(?: through 3\.\d+)?)'
#: The KTLO tier as :func:`implementations` names it, or a bare version, as a hand edit may leave one.
KTLO_TO = r'((?:(?:CPython|PyPy) )?3\.\d+(?: to 3\.\d+)?(?: and PyPy 3\.\d+(?: to 3\.\d+)?)?)'
KTLO_THROUGH = r'((?:(?:CPython|PyPy) )?3\.\d+(?: through 3\.\d+)?(?: and PyPy 3\.\d+(?: through 3\.\d+)?)?)'
#: The sentences restating the tiers, by file: both tiers, for CPython and PyPy
#: (#168). Never a workflow (see the module docstring).
CLAIMS: dict[str, tuple[Claim, ...]] = {
    'SECURITY.md': (
        Claim(rf'CI blocks on CPython {THROUGH} and PyPy {THROUGH}, and tests {KTLO_THROUGH} without blocking\.',
              joined(stretches('supported', 'pypy-supported', connector=' through '),
                     implementations(' through '))),
    ),
    'docs/source/contributing/conventions/process.rst': (
        Claim(rf'holds the Pythons that are not end-of-life, CPython {TO} and PyPy {TO}\.',
              stretches('supported', 'pypy-supported', connector=' to ')),
        Claim(rf'runs the end-of-life Pythons, {KTLO_TO}\.', implementations(' to ')),
    ),
}

#: ``"Programming Language :: Python :: 3.N",``, one line per CPython version the file lists.
CLASSIFIER = re.compile(r'^(?P<indent>[ \t]*)"Programming Language :: Python :: 3\.\d+",$', re.M)
BUG_VERSIONS = re.compile(r'(Python Version: \[e\.g\. )([^\]\n]+)(\])')


def adjacent(matches: list[re.Match[str]], text: str) -> bool:
    """Whether ``matches`` are adjacent: each starts where the last one ended, or one newline after."""
    return all(text[a.end():b.start()] in ('', '\n') for a, b in itertools.pairwise(matches))


def rewrite_classifiers(text: str, facts: dict[str, Any]) -> tuple[str, list[str]]:
    """The version classifiers: every CPython version the file lists, KTLO too, as lorem keeps its floor (#132)."""
    matches = list(CLASSIFIER.finditer(text))
    if not matches or not adjacent(matches, text):
        return text, ['the version classifiers are not one run of lines']
    block = '\n'.join(f'{matches[0]["indent"]}"Programming Language :: Python :: {version}",'
                      for version in facts['cpython'])
    return text[:matches[0].start()] + block + text[matches[-1].end():], []


def rewrite_bug_template(text: str, facts: dict[str, Any]) -> tuple[str, list[str]]:
    """The bug report's examples: ``latest``, the middle supported version, the oldest."""
    supported = facts['supported']
    examples = list(dict.fromkeys([facts['latest'], supported[len(supported) // 2], supported[0]]))
    matches = list(BUG_VERSIONS.finditer(text))
    if len(matches) != 1:
        return text, [f'the Python Version line matches {len(matches)} times']
    return text[:matches[0].start(2)] + ', '.join(examples) + text[matches[0].end(2):], []


#: Rewriters for what is a list rather than a sentence, by file. Never a workflow (see the module docstring).
REWRITERS: dict[str, tuple[Callable[[str, dict[str, Any]], tuple[str, list[str]]], ...]] = {
    'pyproject.toml': (rewrite_classifiers,),
    '.github/ISSUE_TEMPLATE/bug_report.md': (rewrite_bug_template,),
}

#: Every file this script may write. :func:`command_publish` refuses any other.
TARGETS = tuple(sorted({TIER_FILE} | set(CLAIMS) | set(REWRITERS)))


def make_facts(data: dict[str, Any]) -> dict[str, Any]:
    """What the prose states, from the tier file's data: each tier, CPython's under its name, PyPy's prefixed."""
    return {'latest': data['latest'], 'supported': pv.tier(data, 'cpython', 'supported'),
            'ktlo': pv.tier(data, 'cpython', 'ktlo'), 'pypy-supported': pv.tier(data, 'pypy', 'supported'),
            'pypy-ktlo': pv.tier(data, 'pypy', 'ktlo'), 'cpython': list(data['versions']['cpython'])}


def regenerate(path: str, text: str, facts: dict[str, Any]) -> tuple[str, list[str]]:
    """``text``, the file at ``path``, with its claims and lists restating ``facts``, and what could not be."""
    text, problems = apply_claims(text, CLAIMS.get(path, ()), facts)
    for rewrite in REWRITERS.get(path, ()):
        text, more = rewrite(text, facts)
        problems += more
    return text, problems


###############################################################################
# The plan
###############################################################################


def tier_changes(before: dict[str, Any], after: dict[str, Any],
                 reasons: dict[str, dict[str, str]]) -> list[dict[str, Any]]:
    """Each version whose entry differs, oldest first per implementation."""
    found = []
    for impl in IMPLEMENTATIONS:
        old, new = before['versions'][impl], after['versions'][impl]
        for version in sorted(set(old) | set(new), key=pv.key):
            if old.get(version) != new.get(version):
                found.append({'impl': impl, 'version': version, 'before': old.get(version),
                              'after': new.get(version), 'reason': reasons[impl].get(version, '')})
    return found


def where(entry: dict[str, str]) -> str:
    """Where a version's legs run: its ``runner``, its ``container``, or ``ubuntu-latest``."""
    return entry.get('runner') or entry.get('container') or 'ubuntu-latest'


def phrase(change: dict[str, Any]) -> str:
    version, before, after = change['version'], change['before'], change['after']
    if after is None:
        return f'{version} leaves CI'
    if before is None:
        return f'{version} joins the {after["tier"]} tier'
    if before['tier'] != after['tier']:
        return f'{version} moves to {"KTLO" if after["tier"] == "ktlo" else after["tier"]}'
    return f'{version} runs on {where(after)}'


def title_of(changes: list[dict[str, Any]], latest: tuple[str, str]) -> str:
    phrases = [phrase(change) for change in changes]
    if latest[0] != latest[1]:
        phrases.append(f'latest moves to {latest[1]}')
    if not phrases:
        return 'ci(python): regenerate the prose that restates the Python version tiers (#137)'
    title = f'ci(python): {", ".join(phrases)} (#137)'
    return title if len(title) <= 100 else 'ci(python): update the Python version tiers (#137)'


def compute_plan(root: pathlib.Path, sources: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    """What a run proposes, and the new text of each file it changes."""
    old_tier_text = (root / TIER_FILE).read_bytes().decode('utf-8')
    before = validate(old_tier_text)
    workflows = load_workflows(root)
    before_values = pv.outputs(before)
    context = Context(sources, parse_images(sources['runner-images']), workflow_labels(workflows))

    versions: dict[str, Any] = {}
    reasons: dict[str, dict[str, str]] = {}
    notes: list[Note] = []
    latest = before['latest']
    for impl, compute in IMPLEMENTATIONS.items():
        result = compute(before['versions'][impl], context)
        kept = {}
        for version in sorted(result.entries, key=pv.key):
            entry = result.entries[version]
            if entry['tier'] in HELD:
                notes.append(Note('held', f'{version} ({result.reasons[version]}) is a {entry["tier"]}, which no '
                                          'workflow runs, so it is not written'))
                continue
            kept[version] = entry
        if not kept:
            raise ValueError(f'{impl}: no version would be left')
        versions[impl], reasons[impl] = kept, result.reasons
        notes.extend(result.notes)
        if result.latest is not None:
            latest = result.latest
    after = dict(before, latest=latest, versions=versions)
    new_tier_text = render_tier_file(old_tier_text, latest, versions)
    validate(new_tier_text)
    after_values = pv.outputs(after)

    facts = make_facts(after)
    texts = {TIER_FILE: new_tier_text}
    for path in TARGETS:
        if path != TIER_FILE:
            texts[path], problems = regenerate(path, (root / path).read_bytes().decode('utf-8'), facts)
            notes.extend(Note('manual', f'{path}: {problem}') for problem in problems)
    changed = [path for path in TARGETS if texts[path] != (root / path).read_bytes().decode('utf-8')]

    names_before, names_after = leg_names(workflows, before_values), leg_names(workflows, after_values)
    renamed, added, removed = [], [], []
    for job in sorted(set(names_before) | set(names_after)):
        old, new = names_before.get(job, {}), names_after.get(job, {})
        renamed += [[old[key], new[key]] for key in old if key in new and old[key] != new[key]]
        added += [new[key] for key in new if key not in old]
        removed += [old[key] for key in old if key not in new]
    required_before = required_contexts(workflows, before_values)
    required_after = required_contexts(workflows, after_values)
    changes = tier_changes(before, after, reasons)
    # Not in the fingerprint: it follows from the tiers and the base's workflows,
    # and the owner retiring the job must not make the same tiers a new proposal.
    retire = emptied_jobs(workflows, before_values, after_values,
                          {change['version']: phrase(change) for change in changes})
    notes.extend(Note('manual', text) for text in retire)
    plan = {
        'fingerprint': fingerprint(latest, versions),
        'title': title_of(changes, (before['latest'], latest)),
        'changed_files': changed,
        'changes': changes,
        'latest': [before['latest'], latest],
        'required': {'remove': [name for name in required_before if name not in required_after],
                     'add': [name for name in required_after if name not in required_before]},
        'renamed': renamed,
        'added': added,
        'removed': removed,
        'retire': retire,
        'notes': [note._asdict() for note in notes],
    }
    return plan, {path: texts[path] for path in changed}


def commit_message(plan: dict[str, Any]) -> str:
    lines = [plan['title'], '']
    lines += [f'- {phrase(change)} ({change["reason"]})' for change in plan['changes']]
    if plan['latest'][0] != plan['latest'][1]:
        lines.append(f'- latest: {plan["latest"][0]} -> {plan["latest"][1]}')
    lines += ['', 'Recomputed by .github/workflows/cron-python-versions.yml.', '', f'{TRAILER}: {plan["fingerprint"]}']
    return '\n'.join(lines) + '\n'


###############################################################################
# Pull request body and run report
###############################################################################


def tier_text(entry: dict[str, str] | None) -> str:
    if entry is None:
        return '--'
    name = 'KTLO' if entry['tier'] == 'ktlo' else entry['tier']
    return f'{name} on `{where(entry)}`' if set(entry) & set(OPTIONAL) else name


def rulesets() -> str:
    return ' and '.join(f'{number} (`{branch}`)' for number, branch in RULESETS)


def describe_plan(plan: dict[str, Any], audit: tuple[str, list[str]], run_url: str) -> str:
    """The body's description: what moved and why, what the owner edits by hand, the audit."""
    run = f'[Python Versions run]({run_url})' if run_url else 'Python Versions run'
    out = [f'The weekly {run} recomputed `{TIER_FILE}` from python.org\'s release '
           'cycle, PyPy\'s releases, setup-python\'s builds and the hosted runner images (#137), and regenerated '
           'the prose that restates it.', '']
    if plan['changes'] or plan['latest'][0] != plan['latest'][1]:
        out += ['| Version | Before | After | Why |', '|---|---|---|---|']
        out += [f'| `{c["version"]}` | {tier_text(c["before"])} | {tier_text(c["after"])} | {c["reason"]} |'
                for c in plan['changes']]
        if plan['latest'][0] != plan['latest'][1]:
            out.append(f'| `latest` | {plan["latest"][0]} | {plan["latest"][1]} | the newest supported CPython |')
        out.append('')
    if plan['retire']:
        out.append('**Before merging, retire or remove these jobs by hand** -- the workflow retires nothing and '
                   'never edits a workflow file, and these tiers leave their matrices empty:')
        out += [f'- {text}' for text in plan['retire']]
        out.append('')
    required = plan['required']
    if required['remove'] or required['add']:
        out.append(f'**Before merging, edit rulesets {rulesets()}** -- the workflow never edits them:')
        out += [f'- remove `{name}`' for name in required['remove']]
        out += [f'- add `{name}`' for name in required['add']]
    else:
        out.append(f'Rulesets {rulesets()} need no edit: their required contexts are unchanged.')
    if plan['renamed'] or plan['added'] or plan['removed']:
        out.append('')
    if plan['renamed']:
        out.append('Renamed check runs: ' + ', '.join(f'`{a}` -> `{b}`' for a, b in plan['renamed']) + '.')
    if plan['added']:
        out.append('New check runs: ' + ', '.join(f'`{name}`' for name in plan['added']) + '.')
    if plan['removed']:
        out.append('Removed check runs: ' + ', '.join(f'`{name}`' for name in plan['removed']) + '.')
    rest = [note['text'] for note in plan['notes'] if note['text'] not in plan['retire']]
    if rest:
        out += ['', 'Not done here:'] + [f'- {text}' for text in rest]
    outcome, failures = audit
    names = ', '.join(f'`{module.rsplit(".", 1)[-1]}`' for module in AUDIT)
    if outcome == 'success':
        out += ['', f'Audit ({names}): passed on this tree.']
    else:
        out += ['', f'Audit ({names}): **{outcome}** on this tree; finish the hand edits on this branch -- the '
                    'next run keeps commits that are not its own.']
        out += [f'- `{failure}`' for failure in failures[:15]]
        if len(failures) > 15:
            out.append(f'- and {len(failures) - 15} more; see the run\'s log')
    out += ['', 'Regenerated: ' + ', '.join(f'`{path}`' for path in plan['changed_files']) + '.']
    return '\n'.join(out)


#: The pull request template's test line, which the proposal answers with the audit.
TEST_LINE = re.compile(r'(?m)^(- \[ \] `python -m unittest discover -s tests -t \. -v` passes.*)$')


def fill_template(template: str, description: str, audit_outcome: str) -> str:
    """The repository's pull request template, ``ci`` ticked, the description filled in."""
    text = re.sub(r'(?m)^- \[ \] `ci`', '- [x] `ci`', template)
    audit = {'success': 'passed', 'failure': 'failed'}.get(audit_outcome, audit_outcome)
    text = TEST_LINE.sub(lambda match: f'{match.group(1)} -- not run; the audit {audit} (below)', text)
    placeholder = re.search(r'(?m)^&emsp; Explanation of your \*pull request\*.*$', text)
    if placeholder is None:
        return text.rstrip('\n') + '\n\n' + description + '\n'
    return text[:placeholder.start()] + description + text[placeholder.end():].rstrip('\n') + '\n'


def audit_failures(log: str) -> list[str]:
    """The failing tests in a ``python -m unittest`` log, as ``module.Class.test``."""
    found = []
    for match in re.finditer(r'(?m)^(?:FAIL|ERROR): (\S+) \(([\w.]+)\)', log):
        name = f'{match.group(2)}.{match.group(1)}' if not match.group(2).endswith(match.group(1)) else match.group(2)
        if name not in found:
            found.append(name)
    return found


def render_report(plan: dict[str, Any] | None, env: Mapping[str, str]) -> tuple[str, bool]:
    """The ``discussion`` job's report of a run, and whether it asks for a hand.

    ``plan`` is :data:`None` where ``update`` wrote none. ``env`` holds the step
    outcomes: ``UPDATE``, ``AUDIT``, ``CHANGED`` and ``PUBLISH`` as ``detect``'s
    steps left them, ``APP`` whether the release App is set up, and ``ON_MAIN``
    whether this run is on :data:`BASE`.

    """
    lines, warned = ['### Python Versions', ''], False
    if plan is None:
        lines.append('- Versions: not computed, as the job stopped first')
    else:
        moves = [f"  - `{change['version']}`: {tier_text(change['before'])} -> {tier_text(change['after'])} "
                 f"({change['reason']})" for change in plan['changes']]
        if plan['latest'][0] != plan['latest'][1]:
            moves.append(f"  - `latest`: {plan['latest'][0]} -> {plan['latest'][1]}")
        lines += ['- Versions moved:', *moves] if moves else ['- Versions: unchanged']
        if plan['changed_files']:
            lines.append('- Regenerated: ' + ', '.join(f'`{path}`' for path in plan['changed_files']))
        for kind in ('remove', 'add'):
            lines += [f'- Rulesets {rulesets()}, by hand: {kind} `{name}`' for name in plan['required'][kind]]
        lines += [f"- {note['kind']}: {note['text']}" for note in plan['notes']]
        warned = any(note['kind'] != 'held' for note in plan['notes'])
    lines.append(f"- Audit: {env.get('AUDIT') or 'not run'}")
    warned = warned or (env.get('CHANGED') == 'true' and env.get('AUDIT') != 'success')
    if env.get('UPDATE') != 'success':
        lines.append('- Pull request: none, as Recompute the Python versions failed')
    elif env.get('CHANGED') != 'true':
        lines.append('- Pull request: none needed, as nothing changed')
    elif env.get('PUBLISH') != 'true':
        lines.append(f'- Pull request: none, as `{BRANCH}` already proposes these versions')
    elif env.get('APP') != 'true':
        lines.append('- Pull request: none, as `vars.RELEASE_APP_CLIENT_ID` is unset')
        warned = True
    elif env.get('ON_MAIN') != 'true':
        lines.append(f'- Pull request: none, as this run is not on `{BASE}`')
    else:
        lines.append('- Pull request: the `pr` job opens or updates it')
    return '\n'.join(lines) + '\n', warned


###############################################################################
# Git
###############################################################################


def git(root: pathlib.Path, *argv: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(['git', *argv], cwd=root, capture_output=True, text=True, check=False)  # nosec: B603 B607
    if check and result.returncode:
        raise RuntimeError(f'git {" ".join(argv)} exited {result.returncode}: {result.stderr.strip()}')
    return result


def proposal_of(message: str) -> str | None:
    match = re.search(rf'(?m)^{TRAILER}: (\w+)\s*$', message)
    return match.group(1) if match else None


def proposals(root: pathlib.Path, *revisions: str, committer: str | None = None) -> list[str | None]:
    """What each commit ``git log <revisions>`` lists proposes, newest first; :data:`None` for one of none.

    Given ``committer``, a commit another email committed proposes nothing, as a
    hand fix amended into the workflow's commit keeps its trailer; ``update``
    passes :func:`app_committer` and ``publish`` :func:`app_email` (#193).
    ``update`` reads by trailer first, and passes it only where that finds one
    commit proposing something else.

    A merge with a parent the range leaves out is left out too. In
    ``main..branch`` that parent is :data:`BASE`'s: the merge is GitHub's
    "Update branch", or ``git merge main`` to resolve a conflict, so it is
    neither a proposal nor a hand edit, and what it brings in is :data:`BASE`'s.

    """
    text = git(root, 'log', '-z', '--format=%H %P%n%ce%n%B', *revisions).stdout
    commits = []
    for record in text.split('\0'):
        if record.strip():
            head, _, rest = record.partition('\n')
            email, _, message = rest.partition('\n')
            sha, *parents = head.split()
            commits.append((sha, parents, message if committer in (None, email) else ''))
    shas = {sha for sha, _, _ in commits}
    return [proposal_of(message) for _, parents, message in commits
            if len(parents) < 2 or all(parent in shas for parent in parents)]


def foreign(held: list[str | None]) -> bool:
    """Whether a branch holding these commits ahead of :data:`BASE` holds one this workflow did not make.

    The workflow's own is one commit, carrying :data:`TRAILER`, on :data:`BASE`.
    While the branch's pull request is open, ``publish`` will not overwrite
    anything else, and ``update`` refuses first.

    """
    return len(held) > 1 or None in held


def ahead(root: pathlib.Path, branch: str, committer: str | None = None) -> tuple[str, list[str | None]] | None:
    """``origin``'s ``branch``: its tip, and :func:`proposals` of what it holds ahead of :data:`BASE`, by
    ``committer``.

    :data:`None` when there is no such branch. Both branches are fetched whole
    into a scratch repository, commits only (``--filter=tree:0``), which needs no
    history in ``root``, so ``detect``'s depth-1 checkout serves and is left as it
    was. A fetch cut at :data:`BASE` (``--shallow-exclude``) would stop at a merge
    of it, and lose the proposal under that merge.

    """
    url = git(root, 'remote', 'get-url', 'origin').stdout.strip()
    with tempfile.TemporaryDirectory(prefix='update-python-versions-') as tmp:
        scratch = pathlib.Path(tmp)
        git(scratch, 'init', '--quiet', '--bare')
        # A named remote: a filtered fetch records it as the promisor, which a path cannot be.
        git(scratch, 'remote', 'add', 'origin', url)
        heads = git(scratch, 'ls-remote', '--exit-code', '--heads', 'origin', f'refs/heads/{branch}', check=False)
        if heads.returncode == 2:
            return None
        if heads.returncode:
            raise RuntimeError(f'git ls-remote exited {heads.returncode}: {heads.stderr.strip()}')
        # No maintenance left running as the directory is removed.
        git(scratch, '-c', 'maintenance.auto=false', '-c', 'gc.auto=0', '-c', 'gc.autoDetach=false', 'fetch',
            '--quiet', '--no-tags', '--filter=tree:0', 'origin', f'+refs/heads/{BASE}:refs/heads/{BASE}',
            f'+refs/heads/{branch}:refs/heads/{branch}')
        tip = git(scratch, 'rev-parse', f'refs/heads/{branch}').stdout.strip()
        return tip, proposals(scratch, f'refs/heads/{BASE}..refs/heads/{branch}', committer=committer)


def proposed(root: pathlib.Path, branch: str, committer: str | None = None) -> list[str | None] | None:
    """What each commit ``origin``'s ``branch`` holds ahead of :data:`BASE` proposes, newest first, by ``committer``
    (:func:`ahead`)."""
    found = ahead(root, branch, committer=committer)
    return None if found is None else found[1]


def app_email(slug: str, bot_id: str) -> str:
    """The noreply email of App ``slug``'s bot, whose user id is ``bot_id``, as ``publish`` commits under it."""
    return f'{bot_id}+{slug}[bot]@users.noreply.github.com' if bot_id.isdigit() else \
        f'{slug}[bot]@users.noreply.github.com'


def app_committer() -> str | None:
    """:func:`app_email` of the release App for ``update``, from its bot's user id, ``$APP_BOT_ID``.

    ``detect`` mints no App token, so it has no slug: :program:`gh` reads the
    bot's login by that id (#193). :data:`None` where the id is unset, so only
    :data:`TRAILER` counts.

    """
    bot_id = os.environ.get('APP_BOT_ID', '')
    if not bot_id.isdigit():
        return None
    login = gh('api', f'user/{bot_id}', '--jq', '.login').strip()
    match = re.fullmatch(r'([\w-]+)\[bot\]', login)
    if match is None:
        raise ValueError(f'user {bot_id} is {login!r}, not an App bot')
    return app_email(match.group(1), bot_id)


def repository() -> str:
    repo = os.environ.get('GITHUB_REPOSITORY', '')
    if not re.fullmatch(r'[\w.-]+/[\w.-]+', repo):
        raise RuntimeError(f'$GITHUB_REPOSITORY {repo!r} names no repository')
    return repo


def gh(*argv: str) -> str:
    result = subprocess.run(['gh', *argv], capture_output=True, text=True, check=False)  # nosec: B603 B607
    if result.returncode:
        raise RuntimeError(f'gh {argv[0]} {argv[1]} exited {result.returncode}: {result.stderr.strip()}')
    return result.stdout


def open_pull_requests(branch: str) -> list[str]:
    """The open pull requests from :func:`repository`'s own ``branch`` into :data:`BASE`, by number; read-only.

    ``gh pr list --head`` also matches a fork's branch of that name, which is not this one.

    """
    return gh('pr', 'list', '--repo', repository(), '--head', branch, '--base', BASE, '--state', 'open',
              '--json', 'number,isCrossRepository', '--jq', '.[] | select(.isCrossRepository | not) | .number').split()


def push(root: pathlib.Path, branch: str, lease: str) -> subprocess.CompletedProcess[str]:
    """``HEAD`` to ``origin``'s ``branch`` and nowhere else, if ``branch`` is still at ``lease`` (``''``: absent)."""
    return git(root, 'push', f'--force-with-lease=refs/heads/{branch}:{lease}', 'origin',
               f'HEAD:refs/heads/{branch}', check=False)


###############################################################################
# Commands
###############################################################################


def annotate(notes: Iterable[dict[str, str]]) -> None:
    levels = {'held': 'notice', 'warning': 'warning', 'manual': 'warning'}
    for note in notes:
        _actions.annotate(levels[note['kind']], note['text'], title='Python version tiers')


def command_update(args: argparse.Namespace, root: pathlib.Path = ROOT) -> int:
    texts = read_sources(args.sources)
    plan, new_texts = compute_plan(root, parse_sources(texts))
    for change in plan['changes']:
        print(f'{change["version"]}: {tier_text(change["before"])} -> {tier_text(change["after"])} '
              f'({change["reason"]})')
    if plan['latest'][0] != plan['latest'][1]:
        print(f'latest: {plan["latest"][0]} -> {plan["latest"][1]}')
    for old, new in plan['renamed']:
        print(f'renamed: {old} -> {new}')
    numbers = ' and '.join(number for number, _ in RULESETS)
    for kind in ('add', 'remove'):
        for name in plan['required'][kind]:
            print(f'rulesets {numbers}: {kind} {name}')
    annotate(plan['notes'])
    changed = bool(plan['changed_files'])
    publish, status = changed, 0
    if changed and args.proposal_branch:
        branch = args.proposal_branch
        trailers = proposed(root, branch)
        if trailers is not None and not open_pull_requests(branch):
            _actions.annotate('notice', f'{branch} has no open pull request, so what it holds was merged or closed; '
                              f'publish recreates it from {BASE}.', title='Proposing afresh')
            trailers = None
        held = trailers = trailers or []
        # One commit proposing other tiers is this job's only if the App committed it: a fix amended
        # into it, or GitHub's "Update with rebase", keeps the trailer under another committer (#193).
        if held and plan['fingerprint'] not in held and not foreign(held):
            committer = app_committer()
            if committer is not None:
                held = proposed(root, branch, committer=committer) or []
        if plan['fingerprint'] in trailers:
            publish = False
            _actions.annotate('notice', f'{branch} already proposes these tiers ({plan["fingerprint"]}); close '
                              'its pull request to have them proposed again.', title='Already proposed')
        elif foreign(held):
            # publish would refuse, so `pr` is not started for that.
            publish, status = False, 1
            older = ', '.join(sorted({found for found in trailers if found})) or 'none'
            _actions.annotate('error', f'it holds commits this workflow did not make and proposes {older}, not these '
                              f'tiers ({plan["fingerprint"]}); merge or close its pull request, or delete the '
                              'branch, to have them proposed.', title=f'Not overwriting {branch}')
    if args.diff:
        for path, text in new_texts.items():
            old = (root / path).read_bytes().decode('utf-8')
            sys.stdout.writelines(difflib.unified_diff(old.splitlines(True), text.splitlines(True),
                                                       f'a/{path}', f'b/{path}'))
    if args.write:
        for path, text in new_texts.items():
            (root / path).write_bytes(text.encode('utf-8'))
    if args.out is not None:
        out = pathlib.Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        for path, text in new_texts.items():
            target = out / 'files' / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(text.encode('utf-8'))
        (out / 'sources').mkdir(exist_ok=True)
        for name, source in SOURCES.items():
            (out / 'sources' / source.filename).write_text(texts[name], encoding='utf-8')
        (out / 'plan.json').write_text(json.dumps(plan, indent=1) + '\n', encoding='utf-8')
        (out / 'commit-message.txt').write_text(commit_message(plan), encoding='utf-8')
    print(f'{len(plan["changed_files"])} file(s) to change: {" ".join(plan["changed_files"]) or "none"}')
    if args.github_output:
        if not os.environ.get('GITHUB_OUTPUT'):
            raise RuntimeError('--github-output needs $GITHUB_OUTPUT')
        for name, value in (('changed', str(changed).lower()), ('publish', str(publish).lower()),
                            ('fingerprint', plan['fingerprint'])):
            _actions.set_output(name, value)
    return status


def command_body(args: argparse.Namespace, root: pathlib.Path = ROOT) -> int:
    out = pathlib.Path(args.proposal)
    plan = json.loads((out / 'plan.json').read_text(encoding='utf-8'))
    log = pathlib.Path(args.audit_log).read_text(encoding='utf-8', errors='replace') if args.audit_log else ''
    description = describe_plan(plan, (args.audit_outcome, audit_failures(log)), args.run_url)
    body = fill_template((root / TEMPLATE).read_text(encoding='utf-8'), description, args.audit_outcome)
    (out / 'pr-body.md').write_text(body, encoding='utf-8')
    _actions.summary(f'## {plan["title"]}', '', description, required=False)
    return 0


def command_report(args: argparse.Namespace, root: pathlib.Path = ROOT) -> int:  # pylint: disable=unused-argument
    source = pathlib.Path(args.plan)
    plan = json.loads(source.read_text(encoding='utf-8')) if source.is_file() else None
    report, warned = render_report(plan, os.environ)
    target = pathlib.Path(args.report)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(report, encoding='utf-8')
    print(report, end='', flush=True)
    _actions.set_output('status', 'warning' if warned else 'success', required=False)
    return 0


def check_targets(paths: Iterable[str]) -> None:
    for path in paths:
        if path not in TARGETS or path.startswith(WORKFLOW_DIR + '/'):
            raise ValueError(f'{path!r} is not a file this script writes')


def command_publish(args: argparse.Namespace, root: pathlib.Path = ROOT) -> int:
    """Commit the proposal on :data:`BRANCH`, push that branch, and open or update its pull request."""
    out = pathlib.Path(args.proposal)
    plan = json.loads((out / 'plan.json').read_text(encoding='utf-8'))
    check_targets(plan['changed_files'])
    slug = os.environ.get('APP_SLUG', '')
    if not re.fullmatch(r'[\w-]+', slug):
        raise ValueError(f'APP_SLUG {slug!r} is not an App slug')
    email = app_email(slug, os.environ.get('APP_BOT_ID', ''))
    repo = repository()

    for path in plan['changed_files']:
        shutil.copyfile(out / 'files' / path, root / path)
    git(root, 'add', '--', *plan['changed_files'])
    if not git(root, 'diff', '--cached', '--quiet', check=False).returncode:
        _actions.annotate('notice', 'this commit already holds the proposal', title='Nothing to propose')
        return 0
    git(root, '-c', f'user.name={slug}[bot]', '-c', f'user.email={email}', 'commit', '--quiet',
        '-F', str(out / 'commit-message.txt'))

    # The lease is the tip whose commits were read, so a push since fails it.
    # A hand fix amended into its commit keeps the trailer but not its committer.
    found = ahead(root, BRANCH, committer=email)
    lease = '' if found is None else found[0]
    recreate = found is not None and not open_pull_requests(BRANCH)
    if recreate:
        _actions.annotate('notice', 'it has no open pull request, so what it holds was merged or closed; it restarts '
                          f'from {BASE}.', title=f'Recreating {BRANCH}')
    elif found is not None and foreign(found[1]):
        _actions.annotate('error', 'it holds commits this workflow did not make; merge or close its pull request, '
                          'or delete the branch, and re-run.', title=f'Not overwriting {BRANCH}')
        return 1
    if not recreate:
        pushed = push(root, BRANCH, lease)
        # The base's workflows moved since the branch was cut, so moving the
        # branch would change them, which this token may not do; a new branch does not.
        recreate = bool(pushed.returncode and lease and WORKFLOWS_REFUSAL in pushed.stderr)
        if recreate:
            _actions.annotate('warning', f'moving it would change workflow files {BASE} changed since, which needs '
                              'the workflows permission; its pull request closes and a new one opens.',
                              title=f'Recreating {BRANCH}')
    if recreate:
        git(root, 'push', f'--force-with-lease=refs/heads/{BRANCH}:{lease}', 'origin', f':refs/heads/{BRANCH}')
        pushed = push(root, BRANCH, '')
    if pushed.returncode:
        raise RuntimeError(f'git push exited {pushed.returncode}: {pushed.stderr.strip()}')

    number = open_pull_requests(BRANCH)
    body = str(out / 'pr-body.md')
    if number:
        gh('pr', 'edit', number[0], '--repo', repo, '--title', plan['title'], '--body-file', body)
        _actions.annotate('notice', f'pull request #{number[0]}', title='Updated the proposal')
    else:
        url = gh('pr', 'create', '--repo', repo, '--base', BASE, '--head', BRANCH, '--title', plan['title'],
                 '--body-file', body).strip()
        _actions.annotate('notice', url, title='Opened the proposal')
    return 0


def main(argv: list[str] | None = None, root: pathlib.Path = ROOT) -> int:
    """The command line; ``root`` is the checkout it reads and writes."""
    parser = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    commands = parser.add_subparsers(dest='command', required=True)
    update = commands.add_parser('update', help='recompute the tiers and the prose')
    update.add_argument('--sources', type=pathlib.Path, help='read the sources from this directory, not the network')
    update.add_argument('--write', action='store_true', help='rewrite the files in place')
    update.add_argument('--diff', action='store_true', help='print the change as a unified diff')
    update.add_argument('--out', help='write the proposal here')
    update.add_argument('--proposal-branch', help='skip publishing while this branch has an open pull request and '
                                                  'already proposes the same tiers')
    update.add_argument('--github-output', action='store_true', help='write changed, publish, fingerprint')
    body = commands.add_parser('body', help="render a proposal's pull request body")
    body.add_argument('proposal')
    body.add_argument('--audit-outcome', required=True)
    body.add_argument('--audit-log')
    body.add_argument('--run-url', default='')
    report = commands.add_parser('report', help="write a run's report from its plan")
    report.add_argument('plan', help='the plan update wrote, which may be missing')
    report.add_argument('report', help='the Markdown report to write')
    publish = commands.add_parser('publish', help="push a proposal's branch and open or update its pull request")
    publish.add_argument('proposal')
    args = parser.parse_args(argv)
    run = {'update': command_update, 'body': command_body, 'report': command_report,
           'publish': command_publish}[args.command]
    try:
        return run(args, root)
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        _actions.annotate('error', f'{type(error).__name__}: {error}',
                          title=f'Cannot {args.command} the Python version tiers')
        return 1


if __name__ == '__main__':
    sys.exit(main())
