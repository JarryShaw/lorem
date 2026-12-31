Release Process
===============

.. important::

   The **operational contract** for cutting a release: what a maintainer touches by
   hand, and what is left to Create Release, :file:`.github/workflows/create-release.yml`.

   **The manual steps are the central changelog pull request, the docs sweep, the
   version bump, the release's approval and, at a minor or major release, the
   test-suite audit and merging** ``develop`` **into** ``main`` **from a**
   ``merge/develop-X.Y.0`` **copy**, with the milestones opened and closed around
   them. Create Release publishes the release, started by the bump's push once it
   passes Unit Tests on ``main``, by a pushed ``v<version>`` tag, or by a dispatch on
   ``main``. Every publisher waits for a reviewer of the ``github-release``
   environment to approve the run, and off a tag push the approved run creates the
   ``v<version>`` tag at the commit it releases.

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

#. **The release's other issues and pull requests close.**
#. **One central changelog pull request** carries the release's entries, in
   :file:`docs/source/changelog/<version>.rst`, with :file:`CHANGELOG.md` regenerated
   from the newest by ``python util/changelog_md.py``: feature pull requests carry
   none (``CONTRIBUTING.md``), and each one's entry is folded into it once it merges.
#. **A docs sweep** runs once they have closed and before the bump: the documentation
   re-checked against the code and the rules on :ref:`documentation`, in rounds on
   ``develop``'s tip, ``main``'s for a patch release, each once the previous round's
   fixes have landed. The rounds end at the first one that finds nothing, or once two
   rounds in a row find only nits, whose nits are fixed before the release goes on. A
   finding is **substantive** when the package, CI, a workflow, a bot or the release
   does the wrong thing; when a user page, docstring or changelog entry states wrongly
   what a typical call does; when it is a security exposure; or when its fix needs the
   owner's decision or a change to the repository's settings. Any other finding, such
   as an edge case worded loosely, a comment, help text or a missing test pin, is a
   **nit**.
#. **At a minor or major release, a test-suite audit** runs beside the docs sweep.
   Its changes land in ``develop`` before ``develop`` merges into ``main``, each
   keeping the coverage of what it touches, and drop a test only where a named
   mutation shows another still catches what it guarded (:ref:`test-coverage`).
#. **At a minor or major release,** ``develop`` **merges into** ``main``, once
   everything the scope issue lists as holding before that merge does. The merge's
   pull request is opened from ``merge/develop-X.Y.0``, a copy of ``develop`` kept at
   its tip until the merge, so that deleting the merged head branch leaves
   ``develop``.
#. **At a minor or major release, the next line's milestone opens** unless it is open
   already, with that line's scope issue in it.
#. **The version-bump push, which dates the release's changelog entry**
   (`The Version Bump`_), with the changelog pull request merged no later, **which
   starts Create Release once it passes Unit Tests on** ``main``, **then the
   approval**, once a Conda Dry Run dispatched on ``main`` has passed. Pushing the
   ``v<version>`` tag on that commit, or dispatching Create Release on ``main``,
   starts it by hand. A Unit Tests start whose ``v<version>`` is tagged already, at
   any commit, releases nothing. **The release freeze** holds ``main`` from the bump
   until the release has started: nothing else lands on it, so the release ships the
   commit the docs sweep checked. If the bump leaves ``main`` red, its fix goes
   straight to it where it is :ref:`a direct change <maintenance-direct-changes>` and
   through a pull request otherwise, and the freeze restarts from that fix.
#. **At a minor or major release, the line's milestone closes once the release is
   published.**

The Version Bump
----------------

:file:`util/bump_version.py` bumps ``lorem.__version__``, its code being the
authority: a ``devN``, pre-release or ``postN`` counter goes up by one, and a final
release gains ``.post1``. **A new final release is a hand edit**, since the script
takes no target version: one commit sets ``__version__``.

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
table as it is.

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

**Read the Docs** serves https://lorem.jarryshaw.me/, building each version from the
:file:`.readthedocs.yaml` in its own tree: ``latest`` from the project's default
branch, ``main``, and ``stable`` from the ``stable`` branch where one exists, and
otherwise from the newest release tag. It is to build each final or ``.postN``
release tag, the tags ``AUTOMATED_RELEASE`` in :file:`docs/source/conf.py` matches,
once the project is reconnected to GitHub (:issue:`131`).
A tag whose tree carries no :file:`.readthedocs.yaml`, or one Read the Docs can no
longer build, is built from an ``rtd/<tag>`` branch instead: the tag plus a
:file:`.readthedocs.yaml` matched to that tag's own toolchain, served under the tag's
slug. :file:`docs/source/conf.py` takes the canonical URL from
``READTHEDOCS_CANONICAL_URL``, and :file:`tests/project/test_docs_readthedocs.py`
pins the configuration.

**A page's edit button edits the branch its build came from**: ``main`` on
``stable``, on GitHub Pages and on a release tag; ``LATEST_BRANCH`` in
:file:`docs/source/conf.py`, the default branch, on ``latest``; ``develop`` on any
other tag and on a pull request, whose branch Read the Docs does not expose; and its
own branch on any other branch build, an ``rtd/<tag>`` one included.

**The version switch** under the sidebar brand opens the same page in another version:
``latest`` and the build's own release on Read the Docs, and ``stable`` on the other
host, as GitHub Pages and Read the Docs' ``stable`` both serve ``main``'s build.
:file:`docs/source/conf.py` sets its ``html_context`` from ``READTHEDOCS_VERSION``,
``READTHEDOCS_VERSION_TYPE`` and ``READTHEDOCS_GIT_IDENTIFIER``, and
:file:`docs/source/_templates/sidebar/versions.html` renders it.
