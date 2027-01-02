.. _process:

Running the Repository
----------------------

The rulings on running the repository -- which Pythons it supports, what the issue
and pull request labels mean, how a changelog page groups its entries, and how the
branches, milestones and project board are kept. Each is **paraphrased rather than
quoted**; the issue named beside it, or the pull request whose review gave it, holds
the original wording.

Supported Pythons
~~~~~~~~~~~~~~~~~

**lorem requires Python 3.7 or later**, ``requires-python = ">=3.7"`` in
:file:`pyproject.toml`: the lowest its grammar allows, as ``from __future__ import
annotations`` needs 3.7 (:issue:`226`). **No syntax is backported to reach the
floor**: a runtime API newer than it goes through :file:`lorem/_compat.py`, behind a
:data:`sys.version_info` branch, as the ``typing.get_type_hints`` port does, so the
hints resolve on every Python lorem installs on. Every annotated module imports
``annotations`` from :mod:`__future__`. A source build needs 3.10, as setuptools 84
does, so 3.7 to 3.9 install the wheel, and the classifiers name the blocking tier
alone. **Dropping the end-of-life Pythons is a major release's change**: 1.x kept a
3.5 floor, with its shims, for lorem's public dependants (:issue:`130`), and 2.0.0
raises it (:issue:`185`).

CI runs the Pythons lorem supports in two tiers, as PyPCAPKit's ``main`` does
(:issue:`130`, :issue:`132`):

*  **The blocking tier**, ``supported`` in :file:`.github/python-versions.toml`,
   holds the Pythons that are not end-of-life, CPython 3.11 to 3.15 and PyPy 3.12. A
   failure there fails the run.
*  **The KTLO tier**, *keep the lights on*, runs the end-of-life Pythons,
   CPython 3.7 to 3.10 and PyPy 3.8 to 3.11. They are still built and tested, but
   never block, so a failure there marks neither a commit nor a pull request red. So
   the suite stays plain :mod:`unittest`, and its ``ALL`` tier runs on 3.7
   (:ref:`test-tiers`, :ref:`test-coverage`).

**An end-of-life Python at or above the floor stays a KTLO leg until 3.0.0**, and
2.x keeps 2.0.0's floor. A leg leaves earlier only once setup-python can no longer
build it, as PyPCAPKit allows. Ruled on :issue:`185`, and on :issue:`211` as
DictDumper's option B: the tier lists only end-of-life versions at or above the
floor. Its machinery is PyPCAPKit's (:issue:`225`): no job needs a KTLO job, and a
leg below the floor of the tree it checked out skips its install and its tests by
name (:ref:`ktlo-tier`).

Python Versions proposes each change to :file:`.github/python-versions.toml`
(:doc:`../workflows`).

Issue and Pull Request Labels
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

**Almost every label is applied by hand**, so a label is generally a statement
someone made rather than a value derived from the change. That matters most for the
``review:`` family below: such a label records that a verdict was given, not the
evidence for it.

Some paths are automated, and a label they set has had no human judgement behind it:

*  **Dependabot** puts ``dependencies``, ``python`` and ``github_actions`` on its own
   pull requests: :file:`.github/dependabot.yml` configures the ``pip`` and
   ``github-actions`` ecosystems and no ``labels:`` key, so each update takes
   Dependabot's defaults -- ``dependencies`` always, with ``python`` on a ``pip``
   update and ``github_actions`` on a workflow update. PyUp opens no pull requests
   here: :file:`.pyup.yml` sets ``update: False``.
*  **The issue templates** apply an issue-kind label from their front matter, before
   anyone reads the issue -- :file:`.github/ISSUE_TEMPLATE/bug_report.md` carries
   ``labels: bug`` and :file:`.github/ISSUE_TEMPLATE/feature_request.md` carries
   ``labels: enhancement``. So ``bug`` and ``enhancement`` on a template-opened issue
   are defaults rather than assessments.

The groups below stack rather than compete: a pull request carries one from the
first group, unless it is Dependabot's, and as many of the rest as apply. The
repository also has GitHub's own defaults, ``duplicate``, ``invalid``, ``wontfix``,
``help wanted`` and ``good first issue``. An issue closed as unnecessary takes
``invalid``, or the nearest that applies, rather than ``bug``, since it was not a
defect.

**Type -- what kind of change it is.** Each corresponds to the subject prefix of the
commit (``CONTRIBUTING.md``), so on a pull request whose subject carries a type the
label and the message agree by construction, Dependabot's pull requests aside:

.. list-table::
   :header-rows: 1
   :widths: 22 78

   * - Label
     - Applies to
   * - ``feat``
     - a new capability
   * - ``fix``
     - a defect repaired
   * - ``refactor``
     - restructuring for its own sake -- neither a fix nor a new capability
   * - ``perf``
     - a performance improvement
   * - ``docs``
     - documentation only
   * - ``test``
     - tests added or corrected
   * - ``ci``
     - CI or workflow configuration
   * - ``chore``
     - packaging, tooling and repository hygiene, with no library behaviour change
   * - ``release``
     - version bumps and distribution rollups

.. note::

   ``build`` has no row, as no subject here takes it. Dependabot words its subjects
   itself, as :file:`.github/dependabot.yml` sets no ``commit-message``:
   ``Bump <dependency> from <old> to <new>``, with no type prefix. A
   ``codeql-action`` group update names its group in the subject too. Its pull
   requests take no type label, only ``dependencies`` and their ecosystem's label
   (*Scope*, below), so the generated release notes file them under *Dependencies*
   (:file:`.github/release.yml`). A packaging change of our own is ``chore``.

**Issue kind**, for issues rather than pull requests: ``design`` marks a pattern being
decided rather than a defect or a request, alongside ``bug``, ``enhancement`` and
``question``.

**State -- what is happening to it now.** An open issue carries one of these, so its
status is readable without opening it:

*  ``pending`` -- accepted and unstarted: nobody is on it and nothing blocks it. The
   default for a freshly filed issue, and what ``wip`` reverts to if the work is
   abandoned without the issue being closed.
*  ``wip`` -- in flight: a covering pull request is open, or an agent is on it.
*  ``blocked`` -- waiting on one of these, which the last comment states as a
   *checkable* condition, a command someone else can run and get an answer from:

   *  **a release**: ``gh release view vX.Y.Z`` succeeds;
   *  **another issue or pull request landing**: the issue closed as completed, or
      the pull request merged;
   *  **a third-party condition**, such as a dependent's release reaching PyPI.
*  ``needs: decision`` -- waiting on the owner, and on nothing else.

They are **mutually exclusive**, so moving between them is a swap rather than an
addition. The one legal pair is ``wip`` with ``needs: decision``, when the bulk of an
issue is being worked and one sub-question is held for the owner. ``pending`` exists
because an unlabelled issue cannot tell *accepted but untouched* from *nobody has
looked at the labels*; an open issue with no state label is a gap to close.

**Review -- the cross-review verdict on the current patch.** Separate from CI, which
has a status of its own. ``review: pending`` means no verdict **and nobody producing
one** -- never reviewed, the patch changed since the last verdict, or a review ended
without one; ``review: running`` means a cross-review is in flight against this head;
``review: good-to-go`` and ``review: needs-changes`` are the verdicts. A verdict is
keyed on the pull request's patch, as ``git patch-id --stable`` identifies it: a push
that leaves the id unchanged, such as a rebase or a branch update, keeps the verdict,
and one that changes it resets the label, since a verdict that outlives the patch it
was given on is worse than none. The reset is to ``review: running`` where a review
of the new patch has begun and is still in flight, as a fix round's delta review is
from its first sha until it ends, and otherwise to ``review: pending`` until a
re-review is dispatched. ``review: running`` keeps a sweep from dispatching a second
reviewer on top of one already at work. It is not a verdict, so a push while it runs
returns the label to ``review: pending`` whatever the patch, and the next review is
dispatched on the new head. A review whose reviewer ended without a verdict, or was
stopped past its budget, returns the label to ``review: pending`` too, so one is
dispatched afresh on the head. During a fix round the label stays the verdict the
round began from, not ``review: running``, even once its delta review has ended, and
the squash folds the commits under review, with any the round added after that review
began, into the new head, so ``review: running`` then covers that head while that
review is still in flight. A delta verdict that lands before the squashed push is held
for it, and the label goes straight to that verdict where the pushed patch's
``git patch-id --stable`` matches the reviewed stack's. Where it does not, or the
delta review ended without one, the push takes ``review: pending``, so the next wave
reviews the pushed head. A delta verdict that lands after the push takes the label by
the same test, as does the verdict of a pull request's first cross-review, begun on a
sha its pushed head may have moved past; where the patch does not match, the label
goes to ``review: pending``, so the next wave reviews the head.

**Scope.** ``dependencies``, ``python`` and ``github_actions`` say which files a pull
request updates. They are Dependabot's default labels on its own pull requests, and
hand-applied on any other.

The ``breaking`` Label
~~~~~~~~~~~~~~~~~~~~~~

``breaking`` is **additive** -- it goes on alongside the type label, never instead of
it, and marks a change to public-facing behaviour or API. The question it answers is
not "how big is this change" but **"can a caller observe the difference without
changing their code"**. A breaking change's commit carries the mark too: its subject
is ``type(scope)!:``, with one ``BREAKING-CHANGE:`` footer per break
(``CONTRIBUTING.md``).

**A minor or patch release takes no breaking change**; a breaking change waits for the
next major release (:issue:`130`, :issue:`185`).

**What a call returns under a given** :func:`random.seed` **is part of the 2.x
contract**, on the same Python, with an ordered pool and a deterministic ``func``, so
a change to it is breaking, however small. A fix that would change seeded output
waits for 3.0.0 or comes behind an opt-in keyword. CPython does not promise
:func:`random.shuffle` or :func:`random.randint` across its versions, and a
:class:`set` pool draws in an order that varies with ``PYTHONHASHSEED``, so neither
is covered. A generator already drawn from follows a new seed only from its next
pass over the pool. Ruled on :issue:`132` for 1.x and on :issue:`185` for 2.x.

**Raising another exception from a call that could not succeed is not breaking**, as
for a bad count meeting :exc:`ValueError` up front (:issue:`132`). The change is still
recorded, on the function and on the release's changelog page
(:ref:`documentation`).

When a pull request's prose and its label disagree, settle it on what a caller can
observe, and fix whichever of the two is wrong.

Changelog Entry Granularity
~~~~~~~~~~~~~~~~~~~~~~~~~~~

**A release page groups its entries in sections by kind**, in this order: *Breaking
Changes*, *Added*, *Changed*, *Deprecated*, *Fixed*, *Documentation*, *Packaging* and
*Project Infrastructure*, leaving out any that would be empty; *Deprecated* is a kind
of its own because lorem deprecates before it removes. A small page, such as a patch
release's or one reconstructed from the history, may keep flat bullets led by their
kind (``* **Fixed** --``).

**A pre-release or a post-release gets no page of its own**: its entries go on the
page of the next final release, and a reconstructed page says that it is one, beside
its title.

Branches
~~~~~~~~

``main`` is the released line and the default branch, and ``develop`` carries only
the next minor or major release (:issue:`130`). **A patch release,** ``X.Y.Z``,
**ships fixes to the released line, plus the upkeep** ``main`` **needs to keep CI and
the release running**, and that work targets ``main``, through a pull request or a
direct push; **everything else, a feature included, targets** ``develop`` for the
next minor, ``X.Y.0``, or major, ``N.0.0``, release. ``develop`` merges into ``main``
only at a minor or major release (:ref:`release-lines`), and Sync Develop merges
``main`` into ``develop`` after every push to ``main`` (:issue:`137`,
:doc:`../workflows`). **A fix to 2.0.0 targets** ``main`` **after** ``develop``
**has merged into it for that release**, a docs sweep's or test-suite audit's
included, so it ships in 2.0.0, and Sync Develop carries it to ``develop``. Ruled on
:pr:`235`; no issue holds the ruling.

**A pull request into** ``develop`` **is linked to its issues, and they are closed,
by hand.** GitHub acts on a closing keyword only in a pull request into the default
branch, so one into ``develop`` creates no link and closes nothing. Each issue is
linked as the pull request opens and closed as completed once it merges
(:doc:`../maintenance`).

Milestones and the Project Board
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

**Milestones are release lines**, titled by minor version (``lorem v1.3``,
``lorem v1.4``). A milestone collects the work of its line, its ``X.Y.0`` and the
patch releases after it. Milestone sets each item's as it opens, reopens and closes,
by the rule in :file:`util/milestone.py`'s docstring (:issue:`137`,
:doc:`../workflows`). **While a patch release of the released line is planned, a
pull request into** ``main`` **and the issues it closes take that line's milestone**,
the one ``main``'s ``__version__`` names; **while none is, they take the one every
other item takes**, since their work ships in the next release through Sync Develop
(PyPCAPKit's `issue 4265 <https://github.com/JarryShaw/PyPCAPKit/issues/4265>`__).
``PATCH_PLANNED`` in :file:`util/milestone.py` records which: a one-line commit to
``main`` turns it on as the patch's scope issue is filed, and :ref:`the release
steps <release-lines>` turn it off once that patch is published, unless another is
planned. A manual run is a dry run, reporting what a backfill would change, unless
its ``dry_run`` input is unticked. A backfill takes the items without one above the
bound that file's ``backfill_bound`` draws at the previous release, and none where
no release precedes; a pull request into ``main`` among them brings the issues it
closes while a patch is planned, as a run on it does, even one at or below the bound
or holding a milestone. The workflow never creates a milestone: opening the next
line's is a release step done by hand.

**The scope issue is the line's plan**: ``release: X.Y.0 scope``, in the milestone,
listing the owner's rulings for the line and its closing steps. 1.4.0's is
:issue:`130`. Its milestone closes once that release is published.

**The project board records state that the labels drop.** The state labels are
stripped when an item closes, so they say only what is live. The `lorem project
<https://github.com/users/JarryShaw/projects/4>`__ keeps a *Status* per item that
outlives the close. **The labels stay authoritative**: where Status and a label
disagree, the label wins and Status is corrected. Project Status derives it on every
label change, open, reopen and close, on a draft pull request marked ready for review,
on an issue's milestone being set or removed or its status changing, and nightly,
first match winning (:issue:`137`):

======================  ======================================================================
Status                  When
======================  ======================================================================
*Done*                  the item is closed or merged
*Needs decision*        it carries ``needs: decision``
*Blocked*               it carries ``blocked``
*In review*             it is an open pull request, or an issue linked to one ready for review
*WIP*                   it carries ``wip``
*Pending*               anything else open
======================  ======================================================================

**Each open issue's own status is derived the same way.** GitHub moves it on a linked
pull request but never on a label or a milestone, so the same runs set it, first
match winning:

==============  ================================================================
Issue status    When
==============  ================================================================
*In review*     a linked pull request is open and not a draft
*In progress*   it carries ``wip``, or a linked pull request is an open draft
*Todo*          it carries ``pending``, or its milestone has started
*Backlog*       anything else open
==============  ================================================================

**A milestone has started** when it is open and every milestone below it, open or
closed, has its ``vX.Y.0`` tag, a pre-release's tag not counting, so a closed line
without its tag holds back every line above it. A closed issue's status is never
written. ``status_for`` and ``issue_status_for`` in :file:`util/project_status.py`
apply the tables, which its docstring repeats.

**Milestone and Project Status depend on a repository Actions policy** allowing
``pull_request_target`` for them (:issue:`131`): without it their runs on that event
end ``startup_failure`` with no jobs. The policy lists the events it allows, so a
trigger added to either file is blocked until the policy lists it too, and a published
release reaches Project Status as a dispatch from Project Status on Release rather
than as a ``release`` trigger.

Link neither the board nor a milestone from docstrings, code comments or Markdown
files: both are tracking metadata that changes as work moves.
