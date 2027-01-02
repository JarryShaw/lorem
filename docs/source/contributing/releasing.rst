Release Process
===============

.. important::

   The **operational contract** for cutting a release: what a maintainer touches by
   hand, and what is left to Create Release, :file:`.github/workflows/create-release.yml`.

   **The manual steps are the central changelog pull request and any follow-up one,
   the docs sweep, the version bump, the release's approval and, at a minor or major
   release, the test-suite audit and merging** ``develop`` **into** ``main`` **from a**
   ``merge/develop-X.Y.0`` **copy**, with the milestones opened and closed around
   them. A patch release adds turning ``PATCH_PLANNED`` on as its scope issue is filed
   and off once it is published, unless another is planned. Create Release publishes
   the release, started by the bump's push once it passes Unit Tests on ``main``, by a
   pushed ``v<version>`` tag, or by a dispatch on ``main``. Every publisher waits for
   a reviewer of the ``github-release`` environment to approve the run, which Create
   Release asks for only once its test gate and its Conda Dry Run have passed. On a
   dispatch or a ``workflow_run`` the approved run creates a missing ``v<version>``
   tag at the commit it releases.

.. _release-lines:

Release Lines
-------------

A minor release, ``X.Y.0``, opens a line, and its patch releases, ``X.Y.Z``, ship
fixes to it, plus the upkeep ``main`` needs to keep CI and the release running; a
feature waits for the next minor. A line is planned on its milestone and its scope
issue (:ref:`process`). ``main`` **is the released line, and** ``develop`` **carries
only the next minor or major release** (:issue:`130`): a fix to the released line or
that upkeep goes to ``main`` and is merged into ``develop`` from there; ``develop``
merges into ``main`` only at a minor or major release.

A final release runs these steps in order (:issue:`130`):

#. **At a patch release,** ``PATCH_PLANNED`` **in** :file:`util/milestone.py` **turns
   on as the patch's scope issue is filed**, by a one-line commit to ``main``:
   ``main``'s pull requests then take the line's milestone, as their work ships in the
   patch (:ref:`process`).
#. **The release's other issues and pull requests close.**
#. **One central changelog pull request** carries the release's entries, in
   :file:`docs/source/changelog/<version>.rst`, with :file:`CHANGELOG.md` regenerated
   from the newest by ``python util/changelog_md.py``: feature pull requests carry
   none (``CONTRIBUTING.md``), and each one's entry is folded into it once it merges.
   Work that merges after it has merged takes its entries in a follow-up changelog
   pull request, as 2.0.0's for :issue:`225` and :issue:`226` did, never in its own
   pull request.
#. **A docs sweep** runs once they have closed and before the bump: the documentation
   re-checked against the code and the rules on :ref:`documentation`.

   .. _sweep-rounds:

   It runs in rounds over the scope the release's scope issue sets, each on
   ``develop``'s tip, ``main``'s for a patch release and for 2.0.0 from ``develop``'s
   merge into ``main`` (:ref:`process`), once the previous round's fixes have landed,
   and each reviewing those fixes too. The rounds end at the first one that finds
   nothing, or once two rounds in a row find only nits, whose nits are fixed before the
   release goes on. A finding is **substantive** when the package, CI, a workflow, a
   bot or the release does the wrong thing; when a user page, docstring or changelog
   entry states wrongly what a typical call does; when it is a security exposure; or
   when its fix needs the owner's decision or a change to the repository's settings.
   Any other finding, such as an edge case worded loosely, a comment, help text or a
   missing test pin, is a **nit**.
#. **At a minor or major release, a test-suite audit** runs beside the docs sweep.
   Its changes land in ``develop`` before ``develop`` merges into ``main``, or in
   ``main`` after it for 2.0.0 (:ref:`process`), each keeping the coverage of what it
   touches, and drop a test only where a named mutation shows another still catches
   what it guarded (:ref:`test-coverage`).
#. **At a minor or major release,** ``develop`` **merges into** ``main``, once
   everything the scope issue lists as holding before that merge does. The merge's
   pull request is opened from ``merge/develop-X.Y.0``, a copy of ``develop`` kept at
   its tip until the merge, so that deleting the merged head branch leaves
   ``develop``.
#. **At a minor or major release, the next line's milestone opens** unless it is open
   already, with that line's scope issue in it. For 2.0.0 that is milestone
   ``lorem v2.1`` with :issue:`234`, both closed until 2.0.0 is published (ruled on
   :issue:`234` and :issue:`211`).
#. **The version-bump push, which dates the release's changelog entry**
   (`The Version Bump`_), with the changelog pull requests, a follow-up's included,
   merged no later, **which starts Create Release once it passes Unit Tests on**
   ``main``, **then the approval**, which the run asks for once its Conda Dry Run of
   that commit has passed (:issue:`203`). Pushing the ``v<version>`` tag on that
   commit, or dispatching Create Release on ``main``, starts Create Release by hand. A
   Unit Tests start whose ``v<version>`` is tagged already, at any commit, releases
   nothing.

   .. _release-freeze:

   **The release freeze** holds ``main`` from the bump until the release has started:
   nothing else lands on it, so the release ships the commit the docs sweep checked.
   If the bump leaves ``main`` red, reject the approval its run asks for, if it asks
   for one, since the next run on ``main`` waits behind it. The fix goes straight to
   ``main`` where it is :ref:`a direct change <maintenance-direct-changes>` and
   through a pull request otherwise, and the freeze restarts from that fix. Where the
   commit is not at fault for a failed test gate or dry run, re-run that run's failed
   jobs, which test the same commit, and reject the approval a later commit's run
   asks for meanwhile, since an ended run does not hold it back.
#. **At a minor or major release, the line's milestone closes once the release is
   published.**
#. **At a patch release,** ``PATCH_PLANNED`` **turns off once the release is
   published**, by a one-line commit to ``main``, unless another patch of the line is
   planned: ``main``'s next pull requests then take the next release's milestone, as
   their work ships there (PyPCAPKit's `issue 4265
   <https://github.com/JarryShaw/PyPCAPKit/issues/4265>`__).

**A pre-release**, where the line's scope issue plans one, as 1.4.0's does
(:issue:`130`), comes between ``develop``'s merge into ``main`` and the release's own
bump:

#. **The merge's pull request**, from ``merge/develop-X.Y.0``, merges with a merge
   commit. Create Release releases nothing on that push, since ``__version__`` is
   tagged already.
#. **The bump's pull request** into ``main`` sets the pre-release's version
   (`The Version Bump`_). :ref:`The release freeze <release-freeze>` holds ``main``
   from this bump too.
#. **Unit Tests passes on the bump's push**, which starts Create Release, asking for
   the ``github-release`` approval once its Conda Dry Run has passed, as for a final
   release. The approved run creates the ``v<version>`` tag and the GitHub
   pre-release, and uploads to PyPI and to conda's ``dev`` label: no tag is pushed
   by hand. :file:`CHANGELOG.md` opens with the undated ``X.Y.0`` entry, so
   ``github``'s "Select release body" step warns "Release body generated", as
   expected, and the pre-release's body is the generated notes alone.

From the merge until ``X.Y.0``, the ``stable`` branch mirrors ``main``, so ``stable``
documents the new line ahead of the newest final release (`Documentation Hosting`_).

The Version Bump
----------------

:file:`util/bump_version.py` bumps ``lorem.__version__``, its code being the
authority: a ``devN``, pre-release or ``postN`` counter goes up by one, and a final
release gains ``.post1``. It moves :file:`CITATION.cff`'s ``version`` and
``date-released`` with it, the latter to the bump's UTC date. **A new final release
or a first pre-release is a hand edit**, since the script takes no target version:
one commit sets ``__version__`` and moves :file:`CITATION.cff`'s ``version`` and
``date-released`` to match. :file:`tests/project/test_packaging.py` fails where the
citation names another version.

**The same commit dates the release's changelog entry**, which reads ``unreleased``
until then, with the commit's UTC date:

*  :file:`docs/source/changelog/<version>.rst`'s title goes from
   ``<version> -- unreleased`` to ``<version> -- YYYY-MM-DD``;
*  the version's line in :file:`docs/source/changelog.rst` goes from
   ``(unreleased)`` to ``(YYYY-MM-DD)``;
*  ``python util/changelog_md.py`` regenerates :file:`CHANGELOG.md` from the entry.

**The entry is dated before the tag**, since the release ships the tagged commit:
the source distribution's :file:`CHANGELOG.md` and the tag's Read the Docs build both
come from its tree. :file:`tests/project/test_changelog_md.py` fails a half-dated
entry, where a version's line is out of step with its page's title, and a stale
:file:`CHANGELOG.md`.

**An** ``X.Y.0`` **release's commit also moves the supported versions in**
:file:`SECURITY.md`: its ``current stable`` row names the new ``X.Y.x`` line, and its
``no longer patched`` row the line before it and older. A patch release leaves the
table as it is. **2.0.0's commit keeps a 1.4.x row** (`The 1.x Line`_): its note
becomes ``security fixes only``, and its ``YYYY-MM-DD`` the date 12 months after the
bump's. The first final release on or after that date moves 1.4.x into the ``no
longer patched`` row. ``RepositoryCitationTests`` in
:file:`tests/project/test_bump_version.py` fails any release from 2.0.0 on whose row
keeps the placeholder, names another date or leaves early.

**A pre-release's bump dates no changelog entry and moves no** :file:`SECURITY.md`
**row**, since a pre-release has no page of its own (:doc:`/changelog`). Once it is
published, the line's page names it in its *Includes* sentence, dated by its GitHub
Release's publication, and :ref:`a direct change <maintenance-direct-changes>` to
``main`` adds ``v<version>`` to ``UNBUILT`` in :file:`util/pages_versions.py` and to
the pinned copy in :file:`tests/project/test_pages_versions.py`, or GitHub Pages'
version switch links it to a page Read the Docs never builds
(`Documentation Hosting`_).

The 1.x Line
------------

**1.4.x gets security fixes only, for 12 months after 2.0.0 ships** (:issue:`185`),
and a user on a Python older than 2.0.0's floor pins ``python-lorem<2``, as
:file:`README.md`, :file:`SECURITY.md` and the :doc:`front page </index>` say.

**A** ``maint/1.x`` **branch is cut only when an accepted report needs a 1.4.N
release**, from the newest ``v1.4.N`` tag. No workflow names ``maint/1.x``, so before
that release:

#. **CI's branch filters.** Unit Tests and Python Compatibility filter ``push`` and
   ``pull_request`` to ``main`` and ``develop``, CodeQL both and Lint
   ``pull_request``, so neither a push to ``maint/1.x`` nor a pull request into it
   runs them. A ``push`` or ``pull_request`` run reads the workflow files of the
   commit it tests, so ``maint/1.x``'s copies change.
#. **The other branch filters**, in Create Release, Sync Develop, Stable Branch, Unit
   Tests Re-run and GitHub Pages: each takes ``maint/1.x`` or is shown to skip it. A
   ``workflow_run`` runs ``main``'s copy of its file, so the ``workflow_run`` filters
   of Unit Tests Re-run and GitHub Pages change there.
#. **Their test pins** under :file:`tests/project/`, ``BRANCHES`` in
   :file:`tests/project/test_workflow_hardening.py` among them.
#. **The table on** :doc:`workflows`, under *At a Glance*, which
   :file:`tests/project/test_workflows_at_a_glance.py` holds to the files.
#. **The release starts from a pushed** ``v1.4.N`` **tag.** Create Release's
   ``workflow_run`` start goes ahead only for a push run of ``main``, as
   ``python-versions``'s ``if:`` checks, and ``version_check`` refuses a dispatch off
   ``main``. A tag's ``push`` runs the tagged commit's copy of
   :file:`create-release.yml`, so ``maint/1.x``'s copy sets ``make_latest: false`` on
   ``github``'s "Create Release" step, or GitHub marks 1.4.N its latest release over
   2.x.
#. **Its milestones, by hand.** Milestone runs ``main``'s :file:`util/milestone.py`
   against ``main``'s ``__version__`` whatever a pull request's base, so a pull
   request into ``maint/1.x`` and the issue it fixes get the 2.x line's milestone.
   Both move to ``lorem v1.4`` by hand. Later runs keep it, since Milestone replaces
   a milestone only on a pull request into ``main`` while ``PATCH_PLANNED`` is on,
   and on the issues it closes. A pull request closed unmerged, or an issue closed as
   not planned or as a duplicate, loses it, as any item does.

The Release App
---------------

**A release made with** ``GITHUB_TOKEN`` **starts no workflow**, so it would not fire
the ``release`` event Project Status on Release listens for (:doc:`workflows`), and
``GITHUB_TOKEN`` cannot be allowed to modify workflows, which GitHub requires of a
token creating a release whose target changes a workflow file. So ``github``'s "Mint
the release App's token" step mints a GitHub App token, with contents and workflows
write, scoped to this repository and revoked when the job ends, and its "Create
Release" step spends it. While ``vars.RELEASE_APP_CLIENT_ID`` is unset the mint
skips and ``GITHUB_TOKEN`` is spent instead.

One-time setup (:issue:`131`), which also serves the App's other jobs, Python
Versions', Issue and PR Kinds' and Sync Develop's ``pr`` and Stable Branch's
``mirror`` (:doc:`workflows`):

#. A GitHub App with the **Contents**, **Pull requests** and **Workflows** repository
   permissions at read and write, installed on this repository. Each job mints its
   token with only the scopes it needs: contents and workflows write for ``github``
   and ``mirror``, contents and pull requests write for Python Versions' ``pr`` and
   Issue and PR Kinds' ``pr``, and contents, pull requests and workflows write for
   Sync Develop's ``pr``.
#. The repository variables ``RELEASE_APP_CLIENT_ID``, the App's Client ID, and
   ``RELEASE_APP_BOT_ID``, its bot's user id
   (``gh api "/users/<app-slug>[bot]" --jq .id``), which Python Versions' and Issue
   and PR Kinds' ``pr`` write into the author email of their commits, leaving it out
   while unset; by which Python Versions' ``detect`` tells its own commits on
   ``bot/python-versions`` from a hand fix amended into them (:issue:`193`), counting
   the trailer alone while it is unset; and by which Create Release releases nothing
   on the push of a ``v*`` tag the App creates.
#. The release App as a bypass actor of the *release tags* ruleset, an entry of its
   own: on a dispatch or a ``workflow_run``, ``github`` creates the ``v*`` tag with
   the App's token, and the ruleset leaves creating one to its bypass actors. Another
   App on that list, the agent App included, does not stand in for it, nor does the
   ``GITHUB_TOKEN`` fallback; a run on a tag push creates no tag. The App is the
   *stable* ruleset's only bypass actor too, as ``mirror`` moves ``stable`` with its
   token (:doc:`workflows`).
#. The App's private key as the ``RELEASE_APP_PRIVATE_KEY`` secret of each
   environment below, the same value in each, since an environment's secrets reach
   only the jobs naming it:

   *  ``github-release``, for ``github``, which reads it only once the release is
      approved;
   *  ``release-app``, for the other jobs, created with no required reviewer and its
      deployment branches limited to ``main``, where they run. Where it holds no key,
      or ``RELEASE_APP_CLIENT_ID`` is unset, each skips with a warning.

A refused release, a 404 or a 403 "Resource not accessible by integration", is
explained by "Explain a refused release" according to the token spent. For a final
release, delete any draft ``v<version>`` the refused run left before re-running
``github``: ``action-gh-release`` creates a final release as a draft and publishes it
in the same step, and a re-run would reuse the draft.

Environments and Credentials
----------------------------

Each publisher names an environment, and a credential stored in one reaches only the
jobs naming it: its publisher alone, but for ``conda-tag``, which Sync Develop's
``merge`` names too, to push ``develop`` with the same deploy key. The release's
approval is ``github-release``'s required reviewer, and no other environment needs
one. The environments of the jobs outside Create Release are on :doc:`workflows`.

.. list-table::
   :header-rows: 1

   * - Job
     - Environment
     - Credential
   * - ``github``
     - ``github-release``
     - ``RELEASE_APP_PRIVATE_KEY``, or ``GITHUB_TOKEN`` with ``contents: write``
   * - ``tag``
     - ``conda-tag``
     - ``LOREM_ACTIONS_DEPLOY_KEY``, the maintenance deploy key, which pushes;
       its ``GITHUB_TOKEN`` only reads
   * - ``pypi``
     - ``pypi``, the name PyPI's and TestPyPI's trusted publishers match
     - an OIDC token, and ``GITHUB_TOKEN`` with ``contents: write`` for the assets
   * - ``conda``
     - ``anaconda``
     - ``ANACONDA_TOKEN``, and ``GITHUB_TOKEN`` with ``contents: write`` for the
       assets

Settings no test can check, which Create Release's header comment repeats:

*  **Create each environment before the first tag**, ``github-release`` with its
   required reviewer: an ``environment:`` naming one that does not exist creates
   it with no protection rules, and its job runs unapproved.
*  **Leave each one's** *Deployment branches and tags* **at** *No restriction*: these
   jobs run on the ``v*`` tag, and on ``main`` for a dispatch or a ``workflow_run``,
   and a policy not listing it fails the job rather than holding it for approval.
   ``conda-tag`` keeps it too, though Sync Develop's ``merge`` names it on ``main``
   alone: the ``main``-only policy ``release-app`` has (`The Release App`_) would fail
   ``tag``.

.. _documentation-hosting:

Documentation Hosting
---------------------

No release job publishes the documentation.

**GitHub Pages** serves ``main``'s build at https://jarryshaw.github.io/lorem/, from
the ``gh-pages`` branch. :file:`.github/workflows/deploy-pages.yml` builds the site with
:file:`docs/requirements.txt`, on the newest Python of
:file:`.github/python-versions.toml`:

*  after a green Unit Tests run on a push to ``main``, for ``main``'s tip, and on the
   Saturday schedule, once the full suite has passed on ``main``. These two publish to
   ``gh-pages``, unless it already holds the build of a newer commit of ``main``;
*  on a pull request into ``main`` or ``develop`` that changes more than
   :file:`tests/`, as a check that publishes nothing;
*  on a dispatch, once the full suite has passed, keeping its site as the
   ``pages-html-<attempt>`` artifact rather than publishing it.

:file:`util/pages_versions.py` also writes ``versions.json`` and ``404.html`` into each
build, which send a missing page under ``latest/``, ``stable/`` or a release tag's slug
to the same page on Read the Docs. A release tag Read the Docs serves no documentation
for, a pre-release or ``.devN`` one included,
joins ``UNBUILT`` in :file:`util/pages_versions.py`.

**Read the Docs** serves https://lorem.jarryshaw.me/, building each version from the
:file:`.readthedocs.yaml` in its own tree: ``latest`` from the Read the Docs
project's default branch, ``develop``, and ``stable`` from the ``stable`` branch
where one exists, and otherwise from the newest release tag. It builds each final or
``.postN`` release tag, the tags ``AUTOMATED_RELEASE`` in :file:`docs/source/conf.py`
matches (:issue:`131`).
A tag whose tree carries no :file:`.readthedocs.yaml`, or one Read the Docs can no
longer build, is built from an ``rtd/<tag>`` branch instead: the tag plus a
:file:`.readthedocs.yaml` matched to that tag's own toolchain, served under the tag's
slug. :file:`docs/source/conf.py` takes the canonical URL from
``READTHEDOCS_CANONICAL_URL``, and :file:`tests/project/test_docs_readthedocs.py`
pins the configuration.

**A page's edit button edits the branch its build came from**: ``main`` on
``stable``, on GitHub Pages and on a release tag; ``develop`` on ``latest``, as
``LATEST_BRANCH`` in :file:`docs/source/conf.py` names it, on any other tag and on a
pull request, whose branch Read the Docs does not expose; and its own branch on any
other branch build, an ``rtd/<tag>`` one included.

**The version switch** under the sidebar brand opens the same page in another version:
``latest`` and the build's own release on Read the Docs, and ``stable`` on the other
host, as GitHub Pages and Read the Docs' ``stable`` both serve ``main``'s build.
:file:`docs/source/conf.py` sets its ``html_context`` from ``READTHEDOCS_VERSION``,
``READTHEDOCS_VERSION_TYPE`` and ``READTHEDOCS_GIT_IDENTIFIER``, and
:file:`docs/source/_templates/sidebar/versions.html` renders it.
