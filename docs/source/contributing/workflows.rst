GitHub Actions Workflows
========================

.. important::

   The workflows under :file:`.github/workflows/` trigger each other, and no single
   ``on:`` block shows what another workflow's completion starts. This page is the
   repository-wide picture; the release process, step by step, is on
   :doc:`releasing`. Each workflow's header comment, and the docstring of the
   :file:`util/` script it runs, is the authority on its details. lorem's CI is
   ported from DictDumper's (:issue:`137`).

At a Glance
-----------

.. list-table::
   :header-rows: 1

   * - Workflow
     - File
     - ``push``
     - ``pull_request``
     - ``schedule``
     - other
   * - Unit Tests
     - :file:`unit-tests.yml`
     - ``main``, ``develop``
     - ``main``, ``develop``
     - --
     - ``workflow_call``
   * - Python Compatibility
     - :file:`python-compatibility.yml`
     - ``main``, ``develop``
     - ``main``, ``develop``
     - Sat 04:00
     - --
   * - Lint
     - :file:`lint.yml`
     - --
     - ``main``, ``develop``
     - Sat 06:00
     - ``workflow_dispatch``
   * - CodeQL
     - :file:`codeql-analysis.yml`
     - ``main``, ``develop``
     - ``main``, ``develop``
     - Sat 02:00
     - --
   * - GitHub Pages
     - :file:`deploy-pages.yml`
     - --
     - ``main``, ``develop``
     - Sat 02:00
     - ``workflow_run`` of Unit Tests, ``workflow_dispatch``
   * - Coverage Comment
     - :file:`coverage-comment.yml`
     - --
     - --
     - --
     - ``workflow_run`` of Unit Tests
   * - CI Reports
     - :file:`ci-reports.yml`
     - --
     - --
     - --
     - ``workflow_run`` of Unit Tests and Python Compatibility
   * - Unit Tests Re-run
     - :file:`unit-tests-rerun.yml`
     - --
     - --
     - --
     - ``workflow_run`` of Unit Tests
   * - Python Versions
     - :file:`cron-python-versions.yml`
     - --
     - --
     - Mon 05:41
     - ``workflow_dispatch``
   * - Issue and PR Kinds
     - :file:`cron-issue-pr-kinds.yml`
     - --
     - --
     - Mon 06:17
     - ``workflow_dispatch``
   * - Milestone
     - :file:`milestone.yml`
     - --
     - --
     - --
     - ``issues``, ``pull_request_target``, ``workflow_dispatch``
   * - Project Status
     - :file:`project-status.yml`
     - --
     - --
     - daily 00:37
     - ``issues``, ``pull_request_target``, ``workflow_dispatch``
   * - Project Status on Release
     - :file:`project-status-on-release.yml`
     - --
     - --
     - --
     - ``release``
   * - Sync Develop
     - :file:`sync-develop.yml`
     - ``main``
     - --
     - --
     - ``workflow_dispatch``
   * - Stable Branch
     - :file:`stable-branch.yml`
     - ``main``
     - --
     - --
     - ``workflow_dispatch``
   * - Create Release
     - :file:`create-release.yml`
     - tags ``v*``
     - --
     - --
     - ``workflow_run`` of Unit Tests, ``workflow_dispatch``
   * - Conda Dry Run
     - :file:`conda-dry-run.yml`
     - --
     - any branch
     - --
     - ``workflow_dispatch``, ``workflow_call``

Every schedule runs on ``main``, the default branch, and the times are UTC. The test
workflows run on both branches, since ``develop`` carries the next minor or major
release (:ref:`process`).
:file:`tests/project/test_workflows_at_a_glance.py` holds this table and the graph
below to the files.

The Graph
---------

The runs one workflow starts in another. Thick arrows are ``workflow_run`` edges, a
separate run started once the upstream run has completed. Solid ones are events a
job raises: a ``workflow_dispatch``, or an event raised through the maintenance
deploy key or the release App's token, which starts runs where one raised with
``GITHUB_TOKEN`` would start none. Through the deploy key, Sync Develop's ``merge``
pushes ``develop``, which starts the push runs of Unit Tests, Python Compatibility and
CodeQL there. Through the App's token, Create Release publishes its ``release``
(`Create Release`_), and the ``pr`` job of Sync Develop, Python Versions or Issue and
PR Kinds opens a pull request or moves its head. Its ``pull_request`` event starts
its checks, the workflows `At a Glance`_ lists under ``pull_request``, and Milestone
and Project Status through ``pull_request_target``.

.. mermaid::

   flowchart TD
       accTitle: Runs one workflow starts in another
       accDescr: Flowchart: a completed Unit Tests run starts Coverage Comment, CI Reports, GitHub Pages, Unit Tests Re-run and Create Release, and a completed Python Compatibility run starts CI Reports. Create Release's release starts Project Status on Release, which dispatches Project Status. Sync Develop's push of develop starts the push runs there, and the pull requests of Sync Develop, Python Versions and Issue and PR Kinds start the pull-request checks, Milestone and Project Status.

       UT["Unit Tests"] ==>|"workflow_run"| CC["Coverage Comment"]
       UT ==>|"workflow_run"| CR["CI Reports"]
       UT ==>|"workflow_run"| GP["GitHub Pages"]
       UT ==>|"workflow_run"| RR["Unit Tests Re-run"]
       UT ==>|"workflow_run"| REL
       PC["Python Compatibility"] ==>|"workflow_run"| CR
       CC ~~~ REL
       CR ~~~ REL
       GP ~~~ REL
       RR ~~~ REL
       REL["Create Release"] -->|"release"| PSR["Project Status on Release"]
       PSR -->|"workflow_dispatch"| PS["Project Status"]
       PS ~~~ SD
       PS ~~~ PV
       PS ~~~ IK
       SD["Sync Develop"] -->|"push"| DPR["Push runs on develop"]
       SD -->|"pull_request"| PRC["Pull-request checks,<br/>Milestone and Project Status"]
       PV["Python Versions"] -->|"pull_request"| PRC
       IK["Issue and PR Kinds"] -->|"pull_request"| PRC

``workflow_run`` fires for every completion of the named workflow, whatever started
it, and runs the default branch's copy of the downstream file. So each downstream job
filters on the run itself: Coverage Comment acts on a ``pull_request`` run, CI
Reports on a ``push`` or ``schedule`` run, which has no pull request to comment on,
GitHub Pages on a green ``push`` run of ``main`` (`GitHub Pages`_), Create Release on
one too (`Create Release`_), and Unit Tests Re-run on a ``push`` run of ``main`` or
``develop`` that did not pass (`Unit Tests Re-run`_). Only Unit Tests Re-run filters
in its ``on:`` block too, by ``branches:``, which a fork's branch of the same name
passes, so its job checks the event and the branch again. Coverage Comment, CI
Reports and Unit Tests Re-run check out or execute nothing from the run's head, and
GitHub Pages builds it and Create Release releases it only where it is ``main``'s tip.

Concurrency
-----------

**In the validation workflows -- Unit Tests, Python Compatibility, Lint, CodeQL and
Conda Dry Run -- only pull-request runs may be superseded.** GitHub cancels a
*pending* run whenever a newer one joins its group, whatever ``cancel-in-progress``
says, so a group shared by a branch's pushes would leave a pushed commit untested.
They key a pull request's group on its ref and every other event's on its run id.
Sync Develop, Stable Branch, Python Versions and Issue and PR Kinds each keep one
group, and GitHub Pages' ``deploy-pages`` and ``publish-pages`` jobs one per ref
outside a dispatch, so a pending run or job there gives way to the next, which reads
its branch afresh.

Only a pull request's runs are cancelled in progress, and of those only CodeQL's
writes: a pull request's CodeQL upload is superseded along with its run. Lint's and
CodeQL's report jobs, ``discussion``, write only outside a pull request, as GitHub
Pages' ``publish-pages`` and ``discussion`` do. The other workflows that write never
cancel a run in progress, and Milestone and Project Status queue every run with
``queue: max``, an item's runs in a group of their own.

Required Status Checks
----------------------

Ruleset ``30924141``, ``develop branch``, refuses a force-push or a deletion of
``develop`` and requires a pull request, which needs no approval but every review
thread resolved, and these checks, on a branch up to date with its base:
``Required checks passed``, one ``Compat Python 3.N`` per supported CPython, and
``Lint``. Ruleset ``30924138``, ``main``, carries the same rules and checks. A deploy
key, such as the maintenance one, the admin role and the agent App
(:ref:`maintenance-workflow`) bypass both. Rulesets ``30924140``, ``main history``,
and ``30924142``, ``develop history``, refuse a force-push or a deletion of their
branch too, and only a deploy key and the admin role bypass them, so the agent App can
push to either branch but neither force-push nor delete it. Ruleset ``30925242``,
``release tags``, leaves creating, moving and deleting a ``v*`` tag to the admin role,
the agent App and the release App, whose token Create Release's ``github`` creates one
with (:doc:`releasing`). Ruleset ``30925244`` leaves ``stable`` to the release App
alone (`Stable Branch`_).

*  ``Required checks passed``, Unit Tests' ``required-checks`` job, aggregates
   ``changes``, ``test``, ``coverage``, ``project-tests``, ``docs``, ``sdist-tests``,
   ``installed-package`` and ``changelog``, since a ruleset matches check names
   literally and cannot name every matrix leg. It runs on ``always()``, because GitHub
   counts a skipped required check as passing, and accepts ``skipped`` from ``test``
   and ``coverage`` only when ``changes`` succeeded and called the diff docs-only. It
   leaves out ``test-ktlo`` and ``platforms``, which never block (`The KTLO Tier`_,
   `Windows and macOS`_), and ``gate``, which runs only when called.
*  **The supported Compat legs are required one by one**, because a job cannot
   ``needs:`` a job in another workflow file. A KTLO leg is named
   ``Compat Python 3.N (KTLO)``, which no required context matches.
*  ``Lint`` blocks on pycodestyle and actionlint; its bandit, mypy, vermin and pylint
   steps are advisory (`Lint`_).

A change to :file:`.github/python-versions.toml` changes the Compat contexts, so the
rulesets are edited by hand to match; Python Versions' pull request body lists the
contexts to change.

Unit Tests
----------

**Unit Tests** runs the suite on every push to ``main`` and ``develop`` and every pull
request into either. Each leg but the coverage one runs
``python -m unittest discover -s tests -t . -v`` from the checkout with nothing
installed, as the suite needs only the standard library (:doc:`testing`); the
coverage leg installs coverage alone and runs the same discovery under
``coverage run --parallel-mode`` (`Coverage`_). Every step that runs the tests
runs them under :file:`util/cap_file_size.py`, which caps each file they write at
2 GiB, so a test writing without bound errors rather than filling the runner's disk
(:issue:`166`); the Windows leg runs without it, as Windows has no ``RLIMIT_FSIZE``.

.. _unit-tests-tiers:

Test Tiers on Each Leg
~~~~~~~~~~~~~~~~~~~~~~

A leg off ``latest`` runs the ``ALL`` test tier alone, and every other job running
the suite runs both tiers (:ref:`test-tiers`, :issue:`172`). The legs off ``latest``
set ``LOREM_TEST_TIER`` on their ``Run unit tests`` step; no other step sets it.

.. list-table::
   :header-rows: 1

   * - Job
     - ``LOREM_TEST_TIER``
     - Tiers
   * - ``test``, each leg off ``latest``
     - ``ALL``
     - ``ALL``
   * - ``test-ktlo``, every leg
     - ``ALL``
     - ``ALL``
   * - ``test``'s ``latest`` leg, ``coverage``'s base, ``platforms``, ``gate``,
       ``sdist-tests``
     - unset
     - ``ALL`` and ``LATEST``
   * - ``project-tests``
     - unset
     - :file:`tests/project/`, both tiers

``test``'s step sets it from an expression, ``ALL`` where ``matrix.python-version``
is not ``latest`` and empty where it is. Python Compatibility runs no tests.

Light Pull Requests
~~~~~~~~~~~~~~~~~~~

The ``changes`` job runs :file:`util/classify_changes.py` on the workflow's own pull
request run, which fails safe: anything it cannot classify is code.

*  **A docs-only diff** -- files under :file:`docs/` or ending in ``.md``, outside
   :file:`.github/`, :file:`lorem/`, :file:`tests/` and :file:`util/` -- skips
   ``test``, ``test-ktlo``, ``coverage`` and ``platforms`` by their own ``if:``.
*  **A test-only diff** -- files under :file:`tests/`, with docs or without -- runs
   ``test``'s ``latest`` leg alone, which measures coverage as on any other diff, and
   skips ``test-ktlo``.

.. _ktlo-tier:

The KTLO Tier
~~~~~~~~~~~~~

:file:`.github/python-versions.toml` sorts each version into a tier
(:issue:`132`): ``supported``, which ``test`` runs and which blocks, and ``ktlo``, the
end-of-life versions lorem also runs on, which ``test-ktlo`` runs and which never
blocks. ``test-ktlo`` is outside ``required-checks``, and it continues on error, as
each of its steps does, so a failed leg fails no run and ``KTLO summary``, from
:file:`util/leg_summary.py`, names every failed step as a warning rather than only
the first. A leg runs on the runner the tier file names, or ``ubuntu-latest``; the
weekly job drops an end-of-life version setup-python builds for no hosted image
(:issue:`185`). No job needs ``test-ktlo``, or Create Release's ``pypi-ktlo``
(`Create Release`_), so neither ``required-checks`` nor a release step waits on a
KTLO leg (:issue:`225`).

A leg below the checked-out tree's ``requires-python`` is skipped by name
(:issue:`225`, after PyPCAPKit's): Sync Develop merges ``main`` into ``develop``,
and the two lines' floors need not agree, so the tier file may list a version below
the floor of the tree a leg checked out. :file:`util/python_floor.py` compares the
leg's ``major.minor.micro`` with that floor as pip does and, below it, writes a
notice naming both and a line of the job summary, and sets ``below``, so the leg
skips its install and its tests and the job succeeds. Its step, ``Check the tree's
Python floor``, runs ahead of the install or the tests of each job on a matrix
Python:

*  ``test`` and ``test-ktlo``, Python Compatibility's ``compatibility`` and Create
   Release's ``pypi-ktlo``, on the leg's own interpreter; and
*  the ``conda-test`` jobs of Create Release and Conda Dry Run, whose install creates
   the leg's interpreter, on conda's base Python, with ``--python-version`` naming the
   leg's.

Where it cannot read the floor or the leg's version, it warns and sets
``below=false``, so the install runs as before. It needs Python 3.7 or later: a 3.5
or 3.6 leg fails this step with a ``SyntaxError`` instead of skipping, which on a
KTLO leg blocks nothing. It runs before anything is installed, so it keeps to the
util floor's grammar and standard library, reading the TOML and the specifier
itself. ``Compile the util scripts`` waits on the interpreter check rather than the
install, so it still runs on a leg the floor check skips.
:file:`tests/project/test_ci_workflows.py` pins the steps, and
:file:`tests/project/test_ci_scripts.py` the verdict and the fail-open cases.

Coverage
~~~~~~~~

Coverage is measured in the ``latest`` leg of ``test``, under
``coverage run --parallel-mode``, over the whole suite. The ``coverage`` job combines
the data with :file:`util/coverage_report.py`, which fails, posting no number, unless
the data arrived, writes the total to the job summary, partial where the tests
failed, and fails a total below :file:`.coveragerc`'s ``fail_under``, 100
(:issue:`166`). On
the workflow's own pull request run, its ``Compare with the base`` step measures the
base, the merge commit's first parent, as ``test`` measured the head, and fails a
lower total (:ref:`test-coverage`). A base with no :file:`tests/` directory predates
the suite's layout, as 1.3.0.post3 does, so it has no total to drop from, and the
step passes with a notice. ``required-checks`` needs ``coverage``, so both gate
through it.

.. _project-pins:

Project Tests
~~~~~~~~~~~~~

The modules under :file:`tests/project/` are ``LATEST``, but for the few that test
what runs on the older Pythons too (:ref:`test-tiers`), so ``test``'s ``latest`` leg
runs them with the unit tests. Those reading a workflow need PyYAML, the isort check
isort, the bump-version and Get Version tests packaging, the tests that measure
with :file:`util/coverage_report.py` coverage, and the tests of the Sphinx build and of
furo's and Jinja2's templates the pins of :file:`docs/requirements.txt`; the test legs
install none of these but coverage, on the coverage leg, so the rest skip there.
``project-tests`` runs :file:`tests/project/` once more, on ``latest`` with PyYAML,
packaging, isort, coverage and those pins, on every diff, and ``required-checks``
needs it.
``gate-only: true``, the input a calling workflow passes, runs the ``gate`` job alone
instead: the full suite, with the same installs, on ``latest``. GitHub Pages calls it so
on a scheduled or manual run, and
Create Release as its release test gate (`Create Release`_).

``docs``, ``Docs build``, builds the Sphinx project with ``-W -n`` on the pins of
:file:`docs/requirements.txt`, on every diff, and ``required-checks`` needs it.

Sdist Tests
~~~~~~~~~~~

``sdist-tests`` builds the sdist, extracts it outside the checkout and runs
:file:`tests/` from it, installing nothing but ``build``, once, on ``latest``, on
every diff. A test reading a file the sdist leaves out, such as one under
:file:`docs/` or :file:`.github/`, fails there unless it skips, naming the file, as
:file:`MANIFEST.in` says it does.

Installed Package
~~~~~~~~~~~~~~~~~

``installed-package`` sees what the wheel, or pip's install from either
distribution, leaves out, which no job importing a tree can (:issue:`166`). It builds
the sdist and a wheel from it, as Create Release's ``pypi`` job does, installs each
into a venv of its own outside the checkout, and :file:`util/installed_package.py`
imports each install under ``-I`` from outside the tree and finds its
:file:`py.typed`. It runs once, on ``latest``, on every diff, and ``required-checks``
needs it.

Changelog Drift
~~~~~~~~~~~~~~~

``changelog``, ``Changelog drift``, runs ``python util/changelog_md.py --check``, so
a :file:`CHANGELOG.md` out of step with the newest entry under
:file:`docs/source/changelog/` fails as a job of its own, with the diff
(:issue:`166`). It runs on every diff, docs-only included, and ``required-checks``
needs it. Under ``gate-only``, ``gate``'s full suite checks the same through
:file:`tests/project/test_changelog_md.py`.

Windows and macOS
~~~~~~~~~~~~~~~~~

``platforms`` runs the whole suite on ``windows-latest`` and ``macos-latest`` under
``latest``, as ``Python <latest> on Windows`` and ``Python <latest> on macOS``, on the
diffs ``test`` runs on, its tests step under bash, Git Bash on Windows. **It is
non-blocking:** ``required-checks`` does not need it, and the job continues on error,
so a failure on either system holds no pull request and is fixed in a change of its
own. Its check run fails, and CI Reports names it on a push run. A job past its
``timeout-minutes`` is cancelled, which ``continue-on-error`` is not documented to
contain, so setup-python and the tests each have a cap under the job's, and a hang
fails that step instead. Python Versions reads none of its labels.

Python Compatibility
--------------------

**Python Compatibility** checks that the wheel installs and imports on every CPython
version of both tiers, on every push to ``main`` and ``develop``, every pull request
into either and every Saturday. ``wheel`` builds the one wheel, on ``latest``, and each
``compatibility`` leg installs it with ``--no-index --no-deps``. ``Verify package``
compiles :file:`lorem/` with ``PYTHONWARNINGS=error::SyntaxWarning`` and imports
:mod:`lorem` from outside the checkout, failing on the checkout's copy, and
``Compile the util scripts`` compiles :file:`util/` with each leg's own parser: every
script on a supported leg, and on a KTLO leg those that run there,
:file:`util/_actions.py`, :file:`util/cap_file_size.py`, :file:`util/leg_summary.py`
and :file:`util/python_floor.py`. A leg below the tree's floor installs and verifies
nothing (`The KTLO Tier`_).

A supported leg is ``Compat Python 3.N``, a required context. A KTLO leg is
``Compat Python 3.N (KTLO)``, and each of its steps continues on error, so its check
run passes and ``KTLO summary`` names each failed step as a warning (`The KTLO
Tier`_). Its ``changes`` job runs :file:`util/classify_changes.py` as Unit Tests'
does: on a docs-only or test-only diff, each supported leg runs by name and skips
every step that sets up, installs or checks, since a job-level ``if:`` would report a
skipped matrix job under its unexpanded name, which matches no required context. The
KTLO legs are left out of the matrix there.

Lint
----

**Lint** runs the Python linters over :file:`lorem/`, vermin over what every test leg
imports from :file:`tests/` too (:ref:`test-tiers`), then actionlint over the
workflows, on every pull request into ``main`` or
``develop``, every Saturday and on dispatch. Each linter step runs its
:file:`Makefile` target as ``make <target> RUN=``, so CI and a local run share its
flags (:issue:`165`). Lint runs no isort:
:file:`tests/project/test_isort_clean.py` fails on an import ``make isort`` would
move. bandit, mypy, vermin and pylint are advisory, with ``continue-on-error``;
pycodestyle and actionlint block a merge, and the workflow's header says how an
advisory step is promoted. actionlint runs after the Python linters, so a finding
skips none of them, and its ``-ignore`` flags hide the pinned release's false
positives, each named in the step's comment. No push runs Lint. Its ``discussion`` job
posts each linter's verdict outside a pull request (`CI Reports`_).

CodeQL
------

**CodeQL** scans the Python and the workflows on every push to ``main`` and
``develop``, on a pull request into either that changes more than :file:`docs/`,
:file:`tests/` and Markdown, through ``paths-ignore``, and every Saturday, with the
configuration in :file:`.github/codeql/codeql-config.yml`, which leaves
:file:`tests/` out of the database: the wheel leaves it out, so an alert there is
noise. No ruleset requires one of its checks, so a run that never starts holds
nothing pending. Its ``discussion`` job posts the open code-scanning alerts, from
:file:`util/codeql_report.py`, on ``main``'s push and scheduled runs.

GitHub Pages
------------

**GitHub Pages** builds the site after a green Unit Tests run on a push to ``main``,
on a pull request into ``main`` or ``develop`` that changes more than :file:`tests/`,
every Saturday and on dispatch, and publishes ``main``'s build alone; the hosting is
on :ref:`documentation-hosting`. ``gate``, ``Docs gate``, calls Unit Tests with
``gate-only`` on the schedule and a dispatch, and ``deploy-pages`` builds only on a
result of ``success`` or ``skipped`` from it. ``deploy-pages`` holds ``contents:
read``, and ``publish-pages``, which alone holds ``contents: write``, runs no project
code and never on a pull request or a dispatch. Its ``discussion`` job posts the
run's report (`CI Reports`_). Every build writes the version redirects
(:ref:`documentation-hosting`).

Coverage Comment
----------------

**Coverage Comment** posts the total `Coverage`_ reports on the pull request. Not from
Unit Tests itself: that file is also a reusable workflow, a called workflow can only
narrow its caller's token, and a ``pull-requests: write`` there would break every
caller. So it runs on ``workflow_run``, with a token of its own, which comments on a
fork's pull request too. It treats the run's artifact as untrusted: it takes the pull
request number from the API rather than the artifact, and renders its own Markdown
from validated numbers.

CI Reports
----------

**A run with no pull request to comment on reports to Discussions**, in the
``CI reports`` category, one thread per report (:issue:`137`).
:file:`util/discussion_report.py` posts it:

*  **CI Reports** relays Unit Tests and Python Compatibility runs on a push or the
   schedule. :file:`util/check_suite_report.py` writes the report from the run's check
   suite, so neither workflow's own jobs gain a write scope, and its ``thread()`` keys
   the thread on the relayed workflow, branch and mode: ``<workflow file stem>:
   <branch> push runs`` for a push, as ``unit-tests: develop push runs``, and
   ``<workflow file stem>: <branch> scheduled runs`` for the schedule.
*  **CodeQL**, **Lint**, **GitHub Pages** and **Python Versions** each post their own
   from a ``discussion`` job, never on a pull request.

A job's summary reaches the report through its ``job-summary-*`` artifact, since
GitHub serves no job summary through its API: a step that writes one through a
:file:`util/` script sets ``JOB_SUMMARY_COPY``, and :file:`util/_actions.py` copies
what it writes. Reporting never turns a run red: a missing category or token, or a
failed API call, is one warning.

Unit Tests Re-run
-----------------

**Unit Tests Re-run** re-runs the failed jobs of a push run of Unit Tests on ``main``
or ``develop`` that did not pass, because a leg GitHub gives no runner is cancelled
with no step run, its annotation reading "The job was not acquired by Runner of type
hosted even after multiple attempts", and ``continue-on-error`` cannot help a job
that never starts (:issue:`137`). It re-runs only while the run's attempt is below
``MAX_ATTEMPTS``, three, and only where every job that did not pass ran no step and
carries an annotation holding ``NO_RUNNER``, "not acquired by Runner". It passes over
a run re-run since, or one whose commit a newer push superseded, as that push's own
run tests the branch's tip. Its job holds ``actions: write`` and ``checks: read``,
checks nothing out, and reads the run and its annotations through :program:`gh`; a
failed call passes the run over with a warning. A pull request's run is its author's
to re-run.

Python Versions
---------------

:file:`.github/python-versions.toml` declares every Python version CI runs, by tier,
and ``latest``, the newest supported CPython, which every single-interpreter job
runs. :file:`util/python_versions.py` gives every matrix and every
single-interpreter job its version from it.

**Python Versions** proposes the edits. Every Monday, or on dispatch, its ``detect``
job runs :file:`util/update_python_versions.py`, which recomputes the versions by the
rules in its docstring and rewrites the file and the prose that restates it; the job
then runs the audit tests on the rewritten tree. ``pr`` runs only on ``main`` with the
release App configured, and only when the rewrite changes something the open pull
request from ``bot/python-versions`` does not already propose: with the App's token,
it pushes that branch and opens or updates one pull request, whose body lists each
change, why, and the ruleset contexts to edit by hand. Its checkout keeps no token,
so the push goes through ``gh auth setup-git`` (`Workflow Hardening`_). It never
pushes ``main`` or edits a ruleset. Where ``bot/python-versions`` holds commits it did
not make and its open pull request proposes something else, ``detect`` fails rather
than overwrite the branch. A commit is the workflow's own only with its trailer and
the release App as committer, so a fix amended into it, or GitHub's "Update with
rebase" of it, holds the branch once the versions move (:issue:`193`). With no pull
request open, ``pr`` recreates the branch from ``main``, and it does so too where
moving it would push a workflow file ``main`` changed since, which the App's token
cannot push, closing its open pull request and opening a new one.

Issue and PR Kinds
------------------

**Issue and PR Kinds** keeps :file:`tests/project/issue_pr_roles_fixtures/kinds.json`
current, the snapshot of the tracker
:file:`tests/project/test_docs_issue_pr_roles_unit.py` checks each ``:issue:``,
``:pr:`` and ``:discussion:`` role against (:issue:`167`,
:doc:`conventions/documentation`). The snapshot records no Discussion, so a
``:discussion:`` role fails on a number it records. Every Monday, or on dispatch, its
``detect`` job runs ``python3 util/issue_pr_kinds.py --github-output`` on a checkout
of ``develop``, which carries the tests, with a read-only token and no secret. It
proposes nothing when the file is unchanged, or when the open pull request from
``bot/issue-pr-kinds`` already holds it, so an unmerged proposal is not re-pushed
every week. Otherwise ``pr``, on ``main`` with the release App configured, mints the
App's token with contents and pull requests write and runs the script with
``--publish`` after ``gh auth setup-git``: it commits the file on the ``develop``
commit ``detect`` read, force-pushes ``bot/issue-pr-kinds``, and opens that branch's
one pull request into ``develop`` if none is open. It never pushes ``develop`` or
``main``, and the next proposal replaces a hand edit to the branch, so edit
``develop`` instead. Where moving the branch would change a workflow file
``develop`` changed since, which that token cannot push, it deletes the branch and
pushes it afresh, which closes its open pull request, if any, and opens a new one.

Milestone and Project Status
----------------------------

**Milestone** and **Project Status** run on ``pull_request_target``, which runs the
default branch's copy of a workflow with a write token on an event a fork can cause,
so neither runs anything the pull request supplies. Both take only the item number
from the payload and re-read the item through the API. Whatever the pull request's
base, GitHub runs ``main``'s copy, at its tip (`Events that trigger workflows
<https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request_target>`__),
so a change to either workflow, or to a script it runs, reaches that event once it is
on ``main``.

*  **Milestone** writes with ``GITHUB_TOKEN``, scoped to ``issues: write`` and
   ``pull-requests: write``. It checks out ``github.sha`` without persisted
   credentials, and reads the version from :file:`lorem/__init__.py` as text,
   importing nothing. Dispatched by hand, it backfills only with its ``dry_run``
   input unticked, else reporting what it would change. A backfill takes the items
   without a milestone above ``backfill_bound`` in :file:`util/milestone.py`, and
   none where no release precedes. The rule is on :ref:`process`.
*  **Project Status** writes the board's Status field, and each open issue's own
   status, with ``PROJECT_TOKEN``, a classic token with the ``project`` and ``repo``
   scopes, since ``GITHUB_TOKEN`` cannot write a user-owned project. It never checks
   out the repository and has no ``uses:`` step: it fetches
   :file:`util/project_status.py` and :file:`util/_actions.py` through the API at
   ``github.sha``. Without the secret it skips with a notice. A nightly run reconciles
   every open item and the recently closed ones.

Both depend on the repository's Actions policy for ``pull_request_target``
(:issue:`131`): without it, a run on that event ends ``startup_failure`` with no jobs.
:file:`tests/project/test_ci_workflows.py` pins each of these.

Project Status on Release
-------------------------

**Project Status on Release** carries a published release to Project Status as a
dispatch on ``main``, holding ``actions: write`` alone, so the line the release starts
moves at once rather than on the nightly run. It is a file of its own because the
Actions policy lists the events Project Status may run on, and ``release`` is not
one.

Sync Develop
------------

**Sync Develop** keeps ``develop`` level with ``main``, so a change merged to the
released line reaches the next minor or major release. On each push to ``main``, its
``check`` job compares the two with a read-only token. Where ``develop`` lacks commits
of ``main``, ``merge`` merges ``main`` into ``develop`` with a merge commit,
``chore: merge main into develop``, and pushes it through the maintenance deploy key,
which bypasses ``develop``'s ruleset, so no pull request opens. A push refused because
``develop`` moved is merged afresh and retried once.

**Only a merge that conflicts opens a pull request.** ``pr`` resets ``sync/main`` to
``main``'s head, unless ``sync/main`` already holds it, so a resolution pushed there
survives until ``main`` moves, and opens or updates the one pull request from it into
``develop``, for a person to resolve. Its head is a mirror rather than ``main``
because "Update branch" merges a pull request's base into its head, which would write
``develop`` into ``main``. It merges with a merge commit, never a squash, so
``develop`` keeps ``main``'s history. :file:`util/sync_develop.py` holds the rule.

Stable Branch
-------------

**Stable Branch** keeps the ``stable`` branch at ``main``'s head, since Read the Docs
builds its ``stable`` version from a branch of that name where one exists, rather
than from the newest release tag. On each push to ``main``, its ``mirror`` job runs
:file:`util/stable_branch.py` with the release App's token: it reads ``main``'s head
afresh, so a re-run of an older push cannot move ``stable`` back, then creates
``stable`` there or force-updates it. The ``stable`` ruleset restricts its creation,
updates and deletion, with the release App as its only bypass actor, so a change
meant for ``stable`` goes to ``main``.

Create Release
--------------

**Create Release** publishes a release from a ``v*`` tag push, from Unit Tests passing
on a push to ``main``, or from a dispatch on ``main`` (:issue:`138`). On a dispatch or
a ``workflow_run`` its ``github`` job creates a missing ``v*`` tag at the run's commit
once approved, and a ``workflow_run`` releases only an untagged version, so a push to
``main`` whose ``v<version>`` is tagged already skips the gate and the dry run and
asks for no approval; the release steps are on :doc:`releasing`. Its release test gate
calls Unit Tests with ``gate-only`` (`Project Tests`_), its ``conda-dry-run`` job
calls Conda Dry Run (`Conda Dry Run`_), and its ``github`` job needs both, so the
``github-release`` approval is requested only once both have passed (:issue:`203`). No
job publishes before that approval. Every job checks out ``github.sha``,
``conda-test`` only the files its floor check reads, so it tests the package
``conda-build`` built, and each publisher first checks that the tags it publishes
under name that commit. ``pypi-ktlo`` installs and imports the wheel ``pypi``
built on each KTLO version, and no job needs it (`The KTLO Tier`_). ``tag``, declaring
``conda-tag``, pushes ``conda-<version>+0`` alone through the maintenance deploy key,
and no job pushes a branch. ``pypi`` declares ``pypi``, which PyPI's trusted publisher
matches, and ``conda`` declares ``anaconda``. Spending the release App's token,
``github``'s release fires ``release``, which Project Status on Release listens for.
Its generated notes start from the newest final release below its version, as the
changelog folds each pre- and post-release into the next final release's page
(:issue:`241`).
One run per tag, or on ``main`` for a dispatch or a ``workflow_run`` that goes ahead,
runs at a time, and none is cancelled in progress.

Conda Dry Run
-------------

**Conda Dry Run** runs Create Release's conda build and install test before a release,
publishing nothing (:issue:`138`). Create Release calls it as its ``conda-dry-run``
job, which ``github`` needs, so the release's approval is requested only once it has
passed (:issue:`203`). Its jobs are Create Release's ``python-versions``,
``version_check``, ``conda-build`` and ``conda-test``, less the steps checking the
release tags, which name no commit before the release, and with none of the jobs a
dry run has no use for: the test gate, ``github``'s approval and ``tag``. A called
workflow uploads into its caller's run, so its package is the
``conda-dry-run-package-<attempt>`` artifact, apart from the
``conda-package-<attempt>`` that Create Release's conda jobs upload and read.
:file:`tests/project/test_ci_conda_dry_run.py` holds each job to Create Release's, so
an edit to one goes in both, and fails anything that tags, pushes, uploads to an
index or a release, posts or refers to a secret or the job's token, a job naming an
environment or passing on secrets, and a scope beyond ``contents: read``.

Called, it sees Create Release's ``github`` context, so it builds the commit that run
releases, and its concurrency group keys on that run's id. A dispatch runs it alone,
on the commit to be tagged. It also runs on a pull request into any branch that
changes a file its jobs read: :file:`conda/`, the :file:`LICENSE` the recipe names,
:file:`pyproject.toml`, the package's modules (:file:`lorem/*.py`), which it builds
and the test imports, with :file:`lorem/__init__.py` holding the ``__version__`` the
package is built and tested at, either workflow, :file:`.github/python-versions.toml`,
and the :file:`util/` scripts the jobs run with :file:`util/_actions.py`, which they
import. No ruleset requires its checks: a pull request it does not run on would wait
on them.

Workflow Hardening
------------------

Every workflow follows these rules, which :file:`tests/project/test_workflow_hardening.py`,
:file:`tests/project/test_actions_pinned.py` and :file:`tests/project/test_sparse_checkout_retry.py`
check over each file under :file:`.github/workflows/`:

*  **Each action is pinned to a commit**, written ``uses: owner/repo@<sha> # vX.Y.Z``,
   since a tag is a reference its owner can move.
*  **No persisted token.** Each ``actions/checkout`` sets ``persist-credentials:
   false``, keeping the job's token out of :file:`.git/config`, where any later step
   could reuse it. Sync Develop's ``merge`` and Create Release's ``tag`` push through
   the maintenance deploy key over ssh, which needs none. Python Versions' and Issue
   and PR Kinds' ``pr`` push with the release App's token after
   ``gh auth setup-git``, which makes :program:`gh` git's credential helper, reading
   the token from ``GH_TOKEN`` rather than from disk. Stable Branch's ``mirror`` and
   Sync Develop's ``pr`` move their branch through the API and push nothing.
*  **A cap on every job.** Each job that runs steps sets ``timeout-minutes``, where
   GitHub's default is six hours. A job-level ``uses:`` cannot take one, so it calls
   a workflow here held to the same rule.
*  **Scopes per job.** A workflow grants ``permissions: {}`` at the top and each job
   the scopes it uses. Only Unit Tests, which Create Release and GitHub Pages call,
   and Python Compatibility grant ``contents: read`` at the top, and none of their
   jobs asks for a write scope: a called job may ask no more than its caller grants,
   and Python Compatibility runs a pull request's code. Each call grants every scope
   its called jobs ask, as Create Release's ``conda-dry-run`` grants Conda Dry Run's
   ``contents: read``.
*  **No expression in a script.** A ``run:`` reads a value through ``env:``, never
   through ``${{ }}`` in its text, where a branch name or a matrix value would become
   code.
*  **A sparse checkout is a pair**: the first attempt, with the ``id`` ``checkout``,
   continues on error under a ``timeout-minutes`` of its own, and ``Retry the
   checkout``, with the same inputs, runs only when it failed, since the action
   retries its fetch but not the blob fetch a sparse checkout makes.

Deployment ``environment:``
---------------------------

The jobs holding the release App's key declare the environment it is stored in:
Python Versions' ``pr``, Issue and PR Kinds' ``pr``, Sync Develop's ``pr`` and
Stable Branch's ``mirror`` declare ``environment: release-app``, and Create Release's
``github`` declares ``github-release``, so the key reaches it only once the release is
approved. Sync Develop's ``merge`` and Create Release's ``tag`` declare ``conda-tag``,
for the deploy key they push with. GitHub gives an environment's secrets only to a
job that names it. Where ``vars.RELEASE_APP_CLIENT_ID`` is unset, ``github`` spends
``GITHUB_TOKEN`` and the ``release-app`` jobs are skipped. A skipped job logs
nothing, so a job that runs warns instead: the job each ``pr`` needs, from its
``Say why no pull request opens`` step, and Stable Branch's ``explain``. Where the
variable is set but ``release-app`` holds no key, each job naming it warns from its
``Check for the release App's key`` step and skips its other steps.

:file:`tests/project/test_secret_environments.py` holds each job reading a stored secret to the
environment holding it.
