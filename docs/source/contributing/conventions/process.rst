.. _process:

Running the Repository
----------------------

The rulings on running the repository -- which Pythons it supports, what the issue
and pull request labels mean, how a changelog page groups its entries, and how the
branches and milestones are kept. Each is **paraphrased rather than quoted**; the
issue named beside it holds the original wording.

Supported Pythons
~~~~~~~~~~~~~~~~~

**lorem keeps its committed floor**, ``requires-python = ">=3.5"`` in
:file:`pyproject.toml`, **and the code that keeps the older Pythons working**, since
lorem has public dependants. Ruled on :issue:`130`.

CI runs the Pythons lorem supports in two tiers, as PyPCAPKit's ``main`` does
(:issue:`130`, :issue:`132`):

*  **The blocking tier**, ``supported`` in :file:`.github/python-versions.toml`,
   holds the Pythons that are not end-of-life, CPython 3.11 to 3.15 and PyPy 3.12. A
   failure there fails the run.
*  **The KTLO tier**, *keep the lights on*, runs the end-of-life Pythons, CPython
   3.5 to 3.10 and PyPy 3.8 to 3.11. They are still built and tested, but never
   block, so a failure there marks neither a commit nor a pull request red. So the
   suite stays plain :mod:`unittest` that runs on 3.5 (:ref:`test-coverage`).

**Dropping the end-of-life Pythons is a major release's change**: only a large
structural change would make the next release 2.0.0, and that release would drop
them too (:issue:`130`).

Issue and Pull Request Labels
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

**Almost every label is applied by hand**, so a label is a statement someone made
rather than a value derived from the change. That matters most for the ``review:``
family below: such a label records that a verdict was given, not the evidence for it.

The groups below stack rather than compete: a pull request carries one from the
first group and as many of the rest as apply. The repository also has GitHub's own
defaults, ``duplicate``, ``invalid``, ``wontfix``, ``help wanted`` and ``good first
issue``. An issue closed as unnecessary takes ``invalid``, or the nearest that
applies, rather than ``bug``, since it was not a defect.

**Type -- what kind of change it is.** Each corresponds to the subject prefix of the
commit (``CONTRIBUTING.md``), so the label and the message agree by construction:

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

**Issue kind**, for issues rather than pull requests: ``design`` marks a pattern being
decided rather than a defect or a request, alongside ``bug``, ``enhancement`` and
``question``.

**State -- what is happening to it now.** An open issue carries one of these, so its
status is readable without opening it:

*  ``pending`` -- accepted and unstarted: nobody is on it and nothing blocks it. The
   default for a freshly filed issue, and what ``wip`` reverts to if the work is
   abandoned without the issue being closed.
*  ``wip`` -- in flight: a covering pull request is open, or an agent is on it.
*  ``blocked`` -- waiting on a release, on another issue or pull request landing, or
   on a third-party condition, which the last comment states as a *checkable*
   condition: a command someone else can run and get an answer from.
*  ``needs: decision`` -- waiting on the owner, and on nothing else.

They are **mutually exclusive**, so moving between them is a swap rather than an
addition. The one legal pair is ``wip`` with ``needs: decision``, when the bulk of an
issue is being worked and one sub-question is held for the owner. An open issue with
no state label is a gap to close.

**Review -- the cross-review verdict on the current patch.** Separate from CI, which
has a status of its own. ``review: pending`` means no verdict and nobody producing
one; ``review: running`` means a cross-review is in flight against this head;
``review: good-to-go`` and ``review: needs-changes`` are the verdicts. A verdict is
keyed on the pull request's patch, as ``git patch-id --stable`` identifies it: a push
that leaves the id unchanged, such as a rebase, keeps the verdict, and one that
changes it resets the label, since a verdict that outlives the patch it was given on
is worse than none.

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

**1.4.0 is a minor release and takes no breaking change** (:issue:`130`).

**What a call returns under a given** :func:`random.seed` **is part of the 1.x
contract**, so a change to it is breaking, however small. A fix that would change
seeded output waits for 2.0.0 or comes behind an opt-in keyword. Ruled on
:issue:`132`.

**Raising another exception from a call that could not succeed is not breaking**, as
for a bad count meeting :exc:`ValueError` up front (:issue:`132`). The change is still
recorded, on the function and on the release's changelog page
(:ref:`documentation`).

When a pull request's prose and its label disagree, settle it on what a caller can
observe, and fix whichever of the two is wrong.

Changelog Entry Granularity
~~~~~~~~~~~~~~~~~~~~~~~~~~~

**A release page groups its entries in sections by kind**, in this order:
*Breaking Changes*, *Added*, *Fixed*, *Documentation*, *Packaging* and *Project
Infrastructure*, leaving out any that would be empty. A small page, such as a patch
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
the release running**, and that work targets ``main``; **everything else, a feature
included, targets** ``develop`` for the next minor, ``X.Y.0``, or major, ``N.0.0``,
release. ``develop`` merges into ``main`` only at a minor or major release
(:ref:`release-lines`).

**A pull request into** ``develop`` **is linked to its issues, and they are closed,
by hand.** GitHub acts on a closing keyword only in a pull request into the default
branch, so one into ``develop`` creates no link and closes nothing.

Milestones
~~~~~~~~~~

**Milestones are release lines**, titled by minor version (``lorem v1.3``,
``lorem v1.4``). A milestone collects the work of its line, its ``X.Y.0`` and the
patch releases after it.

**The scope issue is the line's plan**: ``release: X.Y.0 scope``, in the milestone,
listing the owner's rulings for the line and its closing steps. 1.4.0's is
:issue:`130`. Its milestone closes once that release is published.

Link no milestone from docstrings, code comments or Markdown files: it is tracking
metadata that changes as work moves.
