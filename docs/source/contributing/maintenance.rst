.. _maintenance-workflow:

Maintenance Workflow
====================

.. important::

   Between releases a **coordinator** session maintains the repository: it sweeps the
   board, project ``lorem`` (``#4``), dispatches agents to do the work, verifies what
   they return, and, but for a worker's own branch and pull request, alone writes to
   GitHub. lorem is run as DictDumper and PyPCAPKit are (:issue:`130`), and a rule
   here that names no issue is carried over from DictDumper's page of the same name.
   This page is that loop, as a brief another agent can take over. The labels are on
   :ref:`process`, CI on :doc:`workflows` and the release on :doc:`releasing`.

Actors and Roles
----------------

.. mermaid::

   flowchart TD
       accTitle: Maintenance actors
       accDescr: Flowchart: the owner comments and merges on GitHub, which the coordinator reads on every sweep, and to which it posts comments, labels and links and pushes direct changes. A worker briefed by the coordinator pushes a branch, opens a pull request and reports back, or hands a direct change back as local commits. The coordinator gives a read-only reviewer on another model the head sha and claims to test, and the reviewer returns a verdict. GitHub Actions answers GitHub's push and pull request events with check runs and reports.

       OWNER["Owner<br/>rules and merges"]
       GH["GitHub<br/>issues, pull requests, labels"]
       COORD["Coordinator<br/>main thread"]
       WORKER["Worker<br/>up to three issues,<br/>one worktree"]
       REVIEW["Reviewer<br/>another model, read-only"]
       CI["GitHub Actions"]

       OWNER -->|"comments, merges"| GH
       GH -->|"every channel,<br/>every sweep"| COORD
       COORD -->|"brief"| WORKER
       WORKER -->|"branch push,<br/>pull request"| GH
       WORKER -->|"report, or a<br/>direct change's<br/>local commits"| COORD
       COORD -->|"head sha,<br/>claims to test"| REVIEW
       REVIEW -->|"verdict"| COORD
       COORD -->|"direct pushes,<br/>comments,<br/>labels, links"| GH
       GH -->|"push and pull<br/>request events"| CI
       CI -->|"check runs,<br/>reports"| GH
       CI ~~~ COORD
       REVIEW ~~~ WORKER

.. list-table::
   :header-rows: 1
   :widths: 14 46 40

   * - Actor
     - Responsible for
     - Never
   * - Owner
     - Rulings and merges, given in GitHub comments on the issue or pull request.
       Merges, tags and releases are the owner's alone.
     - Asked to decide in the session: a question goes on the item it concerns.
   * - Coordinator
     - The session's main thread. Runs the sweep below, dispatches, verifies every
       agent claim before acting on it, and **alone** sets labels, links issues,
       posts comments and pushes straight to ``main`` or ``develop``.
     - Does the hands-on work itself, or merges, tags or releases. The exception is a
       nit in a pull request body or commit message, which it fixes itself.
   * - Worker
     - One issue, or a same-lane pair (`The Pull Request Lifecycle`_), in its own
       worktree, ending in one commit pushed to its own branch, its pull request
       opened, and a report; a direct change stops at its local commits.
     - Pushes anywhere but its own branch, labels, links, comments, edits the
       changelog outside the release's central changelog pull request, a follow-up
       one once that has merged, or :ref:`a direct change
       <maintenance-direct-changes>` fixing a nit in it, or spawns agents of its own.
   * - Reviewer
     - A cross-review of one head on a model other than the author's, read-only,
       returning a verdict.
     - Edits, commits or pushes.
   * - CI
     - The workflows on :doc:`workflows`, read at job level.
     - Settles readiness by itself: green is necessary, not sufficient.

**The coordinator writes to GitHub as a GitHub App**, the agent App, installed on this
repository alone and a bypass actor on the ``main``, ``develop branch`` and
``release tags`` rulesets, though not on ``main history`` and ``develop history``,
which refuse a force-push or a deletion (:doc:`workflows`, :issue:`131`). Its
comments, labels, issues and pull requests, its cancels and re-runs of Actions runs,
and its pushes, to ``main``, ``develop`` or a pull request's branch, go out as
``lorem-agent[bot]``, so a reader tells its posts from the owner's by their author.
Every commit the coordinator or an agent writes names the bot as author and
committer. The coordinator acts with an installation token minted on its host from
the App's private key, which never leaves the host. Labels are set by hand, so no
agent reads them as automation. The coordinator knows its own posts by their ids,
which it records.

The Board Sweep
---------------

Each sweep runs its reads before it reports: a report of *nothing changed* is honest
only once that sweep's enumeration has returned.

#. **Read every channel first**: the repository's issue and pull request comments of
   the last day, and each open pull request's inline comments and review bodies. A
   comment whose id is neither the coordinator's own nor already handled is unhandled,
   whatever a watermark says; a watermark advanced to the coordinator's own post ids
   has skipped rulings. On a ruling, run `The Decision Loop`_.
#. **Enumerate, never remember.** List every pull request, with ``state`` and
   ``mergedAt``, and every open issue of the milestone, on every sweep.
#. **Labels.** Every open issue carries one state label, or the legal pair; an issue
   with none is a gap to close. Re-check each ``blocked`` issue's condition, and on the
   sweep it clears, swap the label and dispatch. Strip state and ``review:`` labels
   from closed items.
#. **A new pull request**: the coordinator gives it its type label (:ref:`process`)
   once it opens, whoever opened it -- Sync Develop from ``sync/main``, Python
   Versions from ``bot/python-versions`` and Issue and PR Kinds from
   ``bot/issue-pr-kinds`` included -- except Dependabot's, which take no type label,
   only the labels Dependabot puts on them. **A worker's**: check its base is ``main``
   for a fix to the released line or to 2.0.0 after its merge, or ``main``'s CI and
   release upkeep, and ``develop`` for a minor or major release (:ref:`process`), its
   head sha, and that its diff touches only the files its brief gave it; set its
   milestone; link each issue it closes (`Label State Machines`_); set
   ``review: running`` for the cross-review begun on the worker's first sha,
   dispatching one on its head where none was begun. **A fix round's squashed push**,
   once verified, takes the delta verdict held for it where its
   ``git patch-id --stable`` matches the stack that verdict reviewed. Otherwise it gets
   ``review: running`` while the delta review begun on the round's first sha is still
   in flight, dispatching one on its head where none was begun, and
   ``review: pending`` once that review has ended, whether its verdict was held for
   another stack or it ended without one, so the next wave reviews the pushed head.
#. **A verdict landed**: swap to ``review: good-to-go`` or ``review: needs-changes``
   where the pushed patch's ``git patch-id --stable`` matches the reviewed stack's,
   and to ``review: pending`` where it does not, as when the head holds commits the
   review never read, so the next wave reviews the head; a fix round's delta verdict
   that lands before the round's squashed push is held for that push. **Read the
   head's checks at job level before calling it ready**: a red job means it is not,
   whatever the verdict, but for Unit Tests' ``test-ktlo`` and ``platforms`` legs and
   Python Compatibility's (KTLO) legs, which are non-blocking (:doc:`workflows`): a
   red one holds no pull request, and is named and fixed in a change of its own. A
   failed step of a ``test-ktlo`` or Compat (KTLO) leg leaves the leg green, so read
   their ``KTLO summary`` warnings too. A leg skipped below the tree's floor, with its
   notice, holds nothing (:ref:`ktlo-tier`).
   A ``NEEDS CHANGES`` that takes ``review: needs-changes`` goes back to the original
   worker, which holds its context, and the pull request's CI runs are cancelled
   (`After a Merge`_); one on a stack the pushed patch does not match only takes
   ``review: pending``, cancelling nothing. **A review whose reviewer
   ended without a verdict**, or was stopped past its budget, returns the label to
   ``review: pending``, so the next wave dispatches one afresh on the head. During a
   fix round the label stays the verdict the round began from, so a delta review that
   ends so leaves it there until the round's squashed push, which takes
   ``review: pending``.
#. **A merge into** ``develop`` **or** ``main`` (`After a Merge`_).
#. **CI**: read ``main``'s and ``develop``'s runs at job level, and fix a red one on
   the same sweep: straight to it where
   :ref:`a direct change <maintenance-direct-changes>` is allowed, and through a pull
   request otherwise. A run cancelled as superseded (`After a Merge`_) needs no fix.
#. **Dispatch the next wave** that the throttles allow: a reviewer for each pull
   request at ``review: pending`` on its head, moving its label to
   ``review: running``; a worker for each ``pending`` issue or same-lane pair, and for
   each ``blocked`` follow-up whose parent pull request is at ``review: good-to-go``,
   stacked on that parent's head (`Throttles and Guards`_).
#. **Keep in step with DictDumper and PyPCAPKit** (`Following DictDumper and
   PyPCAPKit`_).

Label State Machines
--------------------

The meanings, and the one legal pair of state labels, are on :ref:`process`; these
are the sweep's moves.

.. mermaid::

   stateDiagram-v2
       accTitle: Issue state labels
       accDescr: State diagram: an issue is filed pending, or blocked behind other work. From pending, dispatching a worker moves it to wip, a deferral to blocked and a question for the owner to needs: decision, from which the owner's ruling moves it to wip, pending or blocked. A cleared condition moves blocked to wip or pending, a blocked follow-up moves to wip once its parent pull request is at good-to-go, abandoned work returns wip to pending, and the issue closes from wip when its covering pull request merges or its direct change is pushed.

       direction TB
       state "pending" as P
       state "wip" as W
       state "blocked" as B
       state "needs: decision" as D
       [*] --> P : filed, nothing<br/>blocks it
       [*] --> B : filed behind<br/>other work
       P --> W : worker<br/>dispatched
       W --> P : work<br/>abandoned,<br/>issue open
       P --> B : deferred<br/>behind a<br/>checkable<br/>condition
       B --> W : condition<br/>cleared or<br/>parent good<br/>to go, worker<br/>dispatched
       B --> P : condition<br/>cleared,<br/>nobody<br/>dispatched
       P --> D : question<br/>posted for<br/>the owner
       D --> W : ruled, work<br/>dispatched
       D --> P : ruled,<br/>accepted,<br/>unstarted
       D --> B : ruled,<br/>deferred
       W --> [*] : covering pull request<br/>merged or direct<br/>change pushed,<br/>issue closed

**A merge into** ``develop`` **closes nothing**, since GitHub acts on a closing keyword
only in a pull request into the default branch, and links nothing either. So the
coordinator links each issue a pull request closes when it opens, through the GraphQL
``addCloseIssueReferences`` mutation, which is what the sidebar's Development section
does, and reads the link back; once it merges, it closes each issue as completed with
a comment naming the pull request. **An issue's own status is never set by hand**:
where it drifts, the coordinator dispatches Project Status rather than correcting it.

.. mermaid::

   stateDiagram-v2
       accTitle: Pull request review labels
       accDescr: State diagram: a pull request opens at review: running with its review dispatched, or at review: pending without one, which moves to running once a reviewer is dispatched on its head. The verdict moves running to review: good-to-go or review: needs-changes, and running returns to pending when the head moves mid-review, when the verdict is on a stack the pushed patch does not match, or when the reviewer ends without a verdict or is stopped past its budget. A fix round pushed and verified with its delta review running moves needs-changes, or good-to-go for a red job, to running. One pushed and verified with its delta verdict held on its patch moves straight to that verdict: needs-changes to good-to-go on GOOD TO GO, and a red job's good-to-go to needs-changes on NEEDS CHANGES. One pushed and verified once its delta review has ended, with no verdict held on its patch, moves needs-changes, or a red job's good-to-go, to pending. Any other new head that changes the patch returns good-to-go to pending. The owner merges from good-to-go.

       direction TB
       state "review: pending" as RP
       state "review: running" as RR
       state "review: good-to-go" as RG
       state "review: needs-changes" as RN
       [*] --> RR : opened<br/>with its<br/>review<br/>dispatched
       [*] --> RP : opened<br/>without<br/>one
       RP --> RR : reviewer<br/>dispatched<br/>on this<br/>head
       RR --> RG : GOOD<br/>TO GO
       RR --> RN : NEEDS<br/>CHANGES
       RR --> RP : head<br/>moved<br/>mid-review
       RR --> RP : verdict on<br/>a stack the<br/>pushed patch<br/>does not<br/>match
       RR --> RP : reviewer<br/>ended without<br/>a verdict, or<br/>stopped past<br/>its budget
       RN --> RR : fix round<br/>pushed and<br/>verified, its<br/>delta review<br/>running
       RN --> RG : fix round<br/>pushed and<br/>verified, its<br/>delta GOOD<br/>TO GO held<br/>on its patch
       RN --> RP : fix round<br/>pushed and<br/>verified, its<br/>delta review<br/>ended, no<br/>verdict held<br/>on its patch
       RG --> RR : red job's<br/>fix round<br/>pushed and<br/>verified, its<br/>delta review<br/>running
       RG --> RN : red job's<br/>fix round<br/>pushed and<br/>verified, its<br/>delta NEEDS<br/>CHANGES held<br/>on its patch
       RG --> RP : red job's<br/>fix round<br/>pushed and<br/>verified, its<br/>delta review<br/>ended, no<br/>verdict held<br/>on its patch
       RG --> RP : any other<br/>new head,<br/>patch<br/>changed
       RG --> [*] : owner<br/>merges

The Pull Request Lifecycle
--------------------------

.. mermaid::

   flowchart TD
       accTitle: Pull request lifecycle, issue to cross-review or direct push
       accDescr: Flowchart: from a pending issue, a dispatched worker's commits go on top in its own worktree, each sha sent before its report. A change that may go straight to main or develop goes to the coordinator, which verifies it and either pushes it straight to the branch it targets, closing any issue, or sends it back to the worker. For any other change, once the Actions queue is under 20, the coordinator checks merge-tree, rebasing only on a conflict, and the worker squashes its commits, pushes its branch and opens a pull request into main for a fix to the released line or to 2.0.0 after its merge, or main's CI and release upkeep, or into develop for a minor or major release, where CI runs. The coordinator verifies it, then labels and links the pull request, whose cross-review began on the first sha, unless new tests that neither fail on the base nor, where the behaviour already holds, catch a named mutation send it back to the original worker, which adds commits on top in its kept worktree. The cross-review, CI and that fix round continue in the next flowchart.

       I["Issue labelled pending"] --> D["Dispatch a worker<br/>issue becomes wip"]
       D --> W["Worker: commits on<br/>top in its worktree,<br/>new tests, each sha<br/>sent, then a report"]
       W --> K{"May it go straight<br/>to main or develop?"}
       K -->|no| Q{"Actions queue<br/>under 20?"}
       Q -->|no| H["Worker reports held"] --> Q
       Q -->|yes| P["Coordinator checks<br/>merge-tree, rebasing<br/>only on a conflict;<br/>worker squashes, pushes<br/>its branch and opens<br/>the pull request<br/>into main for a fix<br/>to the released line<br/>or to 2.0.0 after<br/>its merge, or main's<br/>CI and release upkeep,<br/>or into develop for a<br/>minor or major release,<br/>from the repository<br/>template"]
       P --> V{"Coordinator verifies<br/>the diff and the tests;<br/>do the new tests fail<br/>on the base, or catch<br/>a named mutation<br/>where the behaviour<br/>already holds?"}
       K -->|yes| V
       V -->|"no, a pull request"| FX["The original worker<br/>adds commits on top<br/>in its kept worktree"]
       V -->|"yes, a pull request"| R["Labels, milestone,<br/>issue links, then<br/>review: running for<br/>the cross-review on<br/>another model, begun<br/>on the first sha"]
       V -->|"yes, a direct change"| DEV["Coordinator pushes it<br/>straight to the branch<br/>it targets,<br/>closes any issue"]
       V -->|"no, a direct change"| W
       P --> CI["CI runs"]

From the cross-review to the merge:

.. mermaid::

   flowchart TD
       accTitle: Pull request lifecycle, cross-review to merge
       accDescr: Flowchart, continuing the previous one from its cross-review, CI and fix round: a NEEDS CHANGES verdict on the pushed patch, which labels the pull request review: needs-changes and cancels its CI runs, or a red job other than a test-ktlo, platforms or Compat (KTLO) leg sends it back to the original worker, which adds commits on top in its kept worktree. A delta review by the resumed previous reviewer, of 12 to 15 min, begins on the round's first sha and returns the next verdict, while the commits are squashed, pushed under a queue of 40 and verified by the coordinator. A delta verdict that lands before the push is held for it, the label staying the round's verdict until then. Where a delta verdict is held for the push's patch, its git patch-id --stable matching, the label goes straight to it. Otherwise the push puts the pull request at review: running to wait on the delta review's verdict while that review is still running, and at review: pending once it has ended, so the next wave reviews the head. Either verdict landing on a pushed head, on a stack the pushed patch does not match, puts it at review: pending too. GOOD TO GO on the pushed patch with every job but the test-ktlo, platforms and Compat (KTLO) legs green is reported ready, the owner merges and the steps after a merge follow.

       R["Labels, milestone,<br/>issue links, then<br/>review: running for<br/>the cross-review on<br/>another model, begun<br/>on the first sha"] --> VD{"Verdict"}
       VD -->|"NEEDS CHANGES<br/>on the pushed patch"| NC["review: needs-changes,<br/>its CI runs cancelled"]
       NC --> FX["The original worker<br/>adds commits on top<br/>in its kept worktree"]
       FX -->|"delta review by the<br/>resumed previous<br/>reviewer, begun on<br/>the first sha,<br/>12 to 15 min"| HD["A verdict landing<br/>before the push is<br/>held for it, the label<br/>left at the round's<br/>verdict"]
       FX --> PU["Squashed and pushed<br/>at queue under 40,<br/>verified by the<br/>coordinator"]
       PU --> HV{"Delta verdict held<br/>for the push's patch,<br/>its git patch-id<br/>--stable matching?"}
       HD -->|"at the push"| HV
       HV -->|"yes, the label<br/>goes straight to it"| VD
       HV -->|no| SR{"Delta review<br/>still running?"}
       SR -->|yes| RUN["review: running for<br/>the delta review"]
       SR -->|no| PE["review: pending,<br/>so the next wave<br/>reviews the head"]
       RUN --> VD
       PE --> VD
       VD -->|"either verdict landing<br/>on a pushed head, on<br/>a stack the pushed<br/>patch does not match"| PE
       VD -->|"GOOD TO GO<br/>on the pushed patch"| GG["review: good-to-go"]
       GG --> RDY{"Every job but the<br/>test-ktlo, platforms<br/>and Compat (KTLO)<br/>legs green at the head?"}
       CI["CI runs"] --> RDY
       RDY -->|no| FX
       RDY -->|yes| M["Reported ready;<br/>the owner merges"]
       M --> PM["After a merge"]

.. _maintenance-direct-changes:

**What may go straight to** ``main`` **or** ``develop``. A change that touches only
docs -- pages, docstrings and comments wherever they live, under :file:`lorem/`, in a
workflow under :file:`.github/` and in a packaging or configuration file as anywhere
else, conventions and process pages included -- or only tests, or only the scripts
under :file:`util/`, or only a mix of these, and nothing of the changelog
(:file:`CHANGELOG.md` and :file:`docs/source/changelog/`) but a nit in an entry it
already has, its wording or a claim the entry gets wrong, with :file:`CHANGELOG.md`
regenerated from the page, and nothing but comments in :file:`.github/`, packaging or
configuration, is a *direct change* unless it needs the owner's review, as a rule the
owner has not ruled on does. An entry added to the changelog for a change it does not
yet record, or moved between kinds or sections, goes through the release's central
changelog pull request, or a follow-up one once that has merged (:ref:`release-lines`);
splitting an entry into bullets in its own section, or adding a citation it lacks,
fixes its wording. A change to comments qualifies where only comment lines change and
the file parses the same, a workflow's ``run:`` script compared without its
comment lines. A direct change needs no issue and no pull request: the coordinator
alone pushes it straight to the branch it targets, ``main`` for a fix to the released
line or to 2.0.0 after its merge, or ``main``'s CI and release upkeep, ``develop`` for
a minor or major release, first checking that no open pull request edits the same
hunk, and closes any issue it covers; every other change goes through a pull request.
Sync Develop carries a push to ``main`` into ``develop`` (:doc:`workflows`). A red
``main`` is fixed on the same sweep (`The Board Sweep`_): straight to it where the fix
is a direct change, freeze or not, and through a pull request otherwise. Every other
direct push to ``main`` waits out :ref:`the release freeze <release-freeze>`, which
does not hold ``develop``. A direct push lands as one commit per logical change, never
a stack of worker or fix commits, its squashed tree checked against the verified tree.
All of ``tests/project/`` runs first, with what ``project-tests`` installs, not only
the docs tests, and the Docs build (:doc:`testing`) where Sphinx renders the change.
Where it touches :file:`lorem/`, ``make pycodestyle`` runs too, with ``RUN=`` outside
pipenv, and where it touches a workflow, ``actionlint``, as Lint runs it, since a
comment in a ``run:`` script can hold a shellcheck directive: each is a blocking step
of Lint, and no push runs Lint, so a finding of either would turn the next pull
request's ``Lint`` red. Lint lints nothing under :file:`util/`, so before the push a
script there is checked by its tests in ``tests/project/`` alone. For a direct change
that adds a test, the proof that it fails without its fix, or catches a named mutation
(:ref:`test-coverage`), goes in its worker's report, since no pull request carries it.

*  **Verifying a worker** means reading its diff with three dots against the merge
   base, re-running its tests from inside its tree, and watching the new tests fail
   on the base, or catch a named mutation where the behaviour already holds, as
   :ref:`test-coverage` asks.
*  **The pull request** targets ``main`` for a fix to the released line or to 2.0.0
   after its merge, or ``main``'s CI and release upkeep, and ``develop`` for a minor or
   major release (:ref:`process`), follows :file:`.github/PULL_REQUEST_TEMPLATE.md`
   verbatim, ticking only what holds and exactly one commit type, and ends with a
   ``Closes #N`` line per issue, which a pull request into ``develop`` keeps for the
   reader rather than for GitHub.
*  **At push time the work is checked against its base branch's head** with
   ``git merge-tree``, and rebased only on a conflict, so a worker never restacks
   mid-round. A push to an existing branch uses ``--force-with-lease``.
*  **The verdict** is posted as its own short comment: the verdict, the head sha it
   covers, and what most needs knowing. A reviewer's correction of an earlier number
   is itself a claim, re-derived before it is relayed.
*  **A cross-review's follow-up on an unmerged pull request is folded into it** by its
   original worker, which still holds the context, and is filed as an issue of its
   own, linked to the pull request. A separate pull request is for a follow-up on one
   already merged, or a concern genuinely apart from it (PyPCAPKit's rule).
*  **A nit is fixed where it is found** (:ref:`what counts as one <sweep-rounds>`),
   in the same round, rather than filed, since a fix now saves a round trip. The fix
   is delegated -- to the original worker while it holds the context, or to a fresh
   agent -- never made by the coordinator itself, whose context is kept for
   coordinating, except for one in a pull request body or commit message (`Actors
   and Roles`_). A nit that cannot be fixed on the spot is filed together with the
   other nits of its area, in one issue, never one issue each.
*  **Two or three queued issues of one lane may be paired in one pull request** --
   issues editing the same files, which would otherwise be serialised -- in one
   commit whose subject ends ``(#A, #B)``. A pull request is capped at three issues
   and about 1,000 changed lines, so one cross-review can cover it. A pair of
   different types takes the larger change's type, and the release's
   :file:`docs/source/changelog/<version>.rst`, from which :file:`CHANGELOG.md` is
   generated, files each issue under its own section. A whole lane is not one pull
   request, since a fix round on any item would re-run CI for all of them
   (PyPCAPKit's rule).

The Decision Loop
-----------------

**The loop never blocks on the owner.** A question is posted on the issue or pull
request it concerns -- never asked in the session -- and the work that does not
depend on it carries on.

.. mermaid::

   ---
   config:
     sequence:
       wrap: true
       width: 110
       actorMargin: 15
   ---
   sequenceDiagram
       accTitle: Decision loop
       accDescr: Sequence diagram: the coordinator posts what needs deciding, the options and a recommendation on the issue or pull request and labels it needs: decision, and work that does not wait on the answer carries on. The owner rules there, and on the next sweep the coordinator reads the ruling, paraphrases and reconciles it, swaps the label for pending, wip or blocked and dispatches the work to the agents.

       participant C as Coordinator
       participant G as Issue or pull request
       participant O as Owner
       participant A as Agents
       C->>G: what needs deciding, the options, a recommendation and its reason
       C->>G: label needs: decision
       Note over C,A: work that does not wait on the answer carries on
       O->>G: ruling, often one line
       C->>G: read on the next sweep
       C->>G: paraphrase the ruling and reconcile it against the current state
       C->>G: swap the label for pending, wip or blocked
       C->>A: dispatch the work

*  **A one-line ruling is not tentative**, when one proposal is in play; with two,
   name both, recommend one and ask which.
*  **Record a ruling paraphrased, never quoted** (:ref:`documentation`), on the item
   it concerns: what it answers, what it leaves open, what it changes. A ruling given
   in the session is recorded the same way, in the same turn, and a ruling that
   settles a convention is written onto its conventions page in the change that
   implements it.

After a Merge
-------------

#. **Issues**: close each the pull request closes, as completed, naming the pull
   request, and strip their state labels; unblock any whose condition was this merge,
   and dispatch them on the same sweep.
#. **Superseded runs**: cancel the queued and running push runs of Unit Tests, Python
   Compatibility and CodeQL on every sha of ``develop`` or ``main`` older than its
   head, whose results the head makes moot. The head is read afresh from the API in the
   same script, since a stale local ``origin/main`` or ``origin/develop`` would cancel
   the real head's runs. Under a head that changes code, every older sha's results are
   moot; under one that changes only docs or tests, as :file:`util/classify_changes.py`
   sorts files, the newest code-changing commit keeps its runs, which test the code the
   head carries, so pushing docs or tests does not restart the code's verdict. An older
   run stays until the head's own run of its workflow appears, so the branch is never
   left without one, and on ``main`` nothing is cancelled while a Create Release run is
   live: its gate runs ``latest`` alone, so the release relies on its commit's push
   runs for the other Pythons (:doc:`releasing`).
   **This step never cancels**: Project Status, Project Status on Release, Milestone,
   CI Reports, Coverage Comment, Create Release, Sync Develop, any scheduled run and
   the head's own runs. One dispatch of Project Status repairs what a cancelled run of
   it left unsynced, reconciling every open item and the recently closed ones, though
   a cancelled run on a pull request stays on its head as a failed Sync Status check.
#. **Rebases**: a pull request the merge made conflicting is rebased by its worker,
   under the fix-round queue threshold. A rebase or a branch update keeps the verdict
   when the patch's ``git patch-id --stable`` is unchanged, and, when it is not,
   resets the label to ``review: pending`` until a re-review is dispatched on the new
   head. Pushed while a review runs, it returns the label to ``review: pending``
   whatever the patch, and the next review is dispatched on the new head
   (:ref:`process`). Sync Develop's pull request from ``sync/main`` is neither rebased
   nor updated: it merges with a merge commit, never a squash, so ``develop`` keeps
   ``main``'s history (:doc:`workflows`).
#. **The changelog fold**: the merged pull request's entry, or each issue's for a
   pair, goes into the release's central changelog pull request, or a follow-up one
   once that has merged (:ref:`release-lines`).
#. **Worktrees and branches**: the merged pull request's worktree is removed, and its
   local branch deleted. The repository deletes a merged pull request's head branch
   itself, ``develop`` included, so ``develop`` is never a pull request's head: a
   minor or major release merges a copy of it into ``main`` (:ref:`release-lines`).
   The branch of one closed unmerged is deleted through the REST API, one branch per
   call. ``main``, ``develop``, ``gh-pages``, ``stable`` and ``rtd/*`` are never
   deleted, nor a branch an open pull request heads, which deleting it closes, such as
   ``sync/main``, or ``bot/issue-pr-kinds`` or ``bot/python-versions`` once its
   workflow has opened a pull request from the branch of one closed unmerged
   (:doc:`workflows`).

**The coordinator cancels no run on a pull request**, as a cancelled run leaves a red
mark on its commit. **A** ``review: needs-changes`` **pull request is the exception**,
since the fix round replaces its head: its unfinished runs of Unit Tests, Python
Compatibility, CodeQL, GitHub Pages, Lint and Conda Dry Run are cancelled on every
sha of its head branch, except one pushed after the verdict.

Throttles and Guards
--------------------

.. list-table::
   :header-rows: 1
   :widths: 24 30 46

   * - Guard
     - Threshold
     - Applies to
   * - Actions queue, new work
     - queued runs < 20
     - opening a new pull request; finishing the open ones comes first
   * - Actions queue, open work
     - queued runs < 40
     - a push to an existing pull request: a fix round or a rebase
   * - Host load
     - load, free memory and disk
     - a dispatch wave, staggered or held when the host is tight
   * - Worker box, new work
     - 45 to 60 min
     - a new pull request, for one issue or a same-lane pair
   * - Worker box, fix round
     - 30 min
     - a worker's fix round
   * - Review budget
     - about 20 to 25 min
     - a reviewer, which checks its decisive claims first and marks any it has not
       finished unverified
   * - Review budget, delta
     - 12 to 15 min
     - a delta review, of a fix round's changes alone
   * - Prose budget
     - comments of 8 lines or fewer, bodies of 15 or fewer
     - every comment and pull request or issue body, as a recommendation rather than a
       hard limit
   * - Processes
     - a known pid only
     - never kill by pattern

**A held push or dispatch is said on the item it concerns**, and retried first on the
next sweep rather than dropped.

Briefs
------

**A worker brief carries**: the conventions pages to read first and follow over its
own inference, with unsettled questions brought back as options and a
recommendation; the base sha to branch from and stay on for the whole round; the
issue, read in full; the test recipe, ``python -m unittest discover -s tests -t .``
run from inside its worktree with ``lorem.__file__`` asserted to resolve there, and
the new tests shown to fail on the base, or to catch a named mutation where the
behaviour already holds; the rules -- one commit on its own branch, its conventional
subject ending ``(#N)``, or ``(#A, #B)`` for a pair, later commits, a fix round's
included, going on top until whoever pushes squashes them into it just before the
push, so a delta review reads a fix round's alone, the queue threshold before the
push and the pull request from the template into ``main`` for a fix to the released
line or to 2.0.0 after its merge, or ``main``'s CI and release upkeep, or into
``develop`` for a minor or major release (a direct change stops at its local
commits), and no label, link, comment or sub-agent, and no changelog edit outside the
release's central changelog pull request, a follow-up one once that has merged, or a
direct change fixing a nit in it; the files each parallel worker owns, which are off
limits; and what to report: each commit's sha as soon as it exists, so the cross-review
starts on it while the worker finishes verifying, then the report, once the work is
checked against the reviewer's checklist the brief carries.

**A reviewer brief carries**: the head sha and the tree to read, read-only; a model
other than the author's; the load-bearing claims, ranked, with an instruction to
falsify rather than bless; and a report that opens with ``GOOD TO GO`` or
``NEEDS CHANGES`` at the sha, with each claim marked confirmed, refuted or
unverified. A delta review goes to the previous round's reviewer, resumed with its
context.

**Treat an agent's report of an action as a finding.** What a worker did beyond its
brief is verified and owned by the coordinator, and the next brief repeats the rule.

Following DictDumper and PyPCAPKit
----------------------------------

**The coordinator keeps lorem's process in step with DictDumper's and PyPCAPKit's**
from the session, never through a repository workflow. Each sweep compares
DictDumper's ``main``, then PyPCAPKit's, with the commit last ported from; a change to
either's contributing pages, ``CONTRIBUTING.md``, :file:`.github/`, :file:`util/`,
:file:`tests/project/`, :file:`tests/_tiers.py`, :file:`tests/_workflows.py`,
:file:`tests/_dependency_gates.py` (which lorem keeps in
:file:`tests/project/test_dependency_gates.py`), :file:`tests/_bash.py`,
:file:`tests/_util_floors.py`, :file:`Makefile` or tool configuration, such as
:file:`pyproject.toml`, :file:`mypy.ini`, :file:`vermin.ini` and
:file:`.readthedocs.yaml`, is read, and what applies to lorem is ported. Matter of
their own -- DictDumper's dumpers, PyPCAPKit's protocols, vendor crawlers and engines --
is not. A port that is :ref:`a direct change <maintenance-direct-changes>` goes
straight to the branch it targets; any other port to a page or workflow already
ported gets an issue and a pull request.

Failure Modes and Their Guards
------------------------------

.. list-table::
   :header-rows: 1
   :widths: 55 45

   * - Failure
     - Guard
   * - A watermark moved to the coordinator's own post skipped rulings
     - per-comment handled ids (`The Board Sweep`_)
   * - A pull request merged with a red job
     - job-level checks before ready, a red ``test-ktlo``, ``platforms`` or Compat
       (KTLO) leg fixed in a change of its own (`The Board Sweep`_)
   * - Cancelled Project Status runs left the board stale
     - never-cancelled list (`After a Merge`_)
   * - Superseded runs held the queue above the push threshold
     - superseded-run cancelling (`After a Merge`_)
   * - A closing keyword into ``develop`` linked and closed nothing
     - links and closes by hand (`Label State Machines`_)
