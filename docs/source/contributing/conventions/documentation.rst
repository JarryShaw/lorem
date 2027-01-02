.. _documentation:

Writing the Documentation
-------------------------

Rules for the documentation itself: the reStructuredText under :file:`docs/source/`,
the :mod:`lorem` docstrings the API reference renders from, and the Markdown files
outside it. As on :ref:`process`, every ruling is **paraphrased rather than quoted**.

Concision
~~~~~~~~~

**Every page, docstring and comment is as short as it can be while staying
accurate.** Cut restatement, hedging, narration, and any sentence that would survive
deletion unnoticed; keep the specific fact, name and reference. Where the content is
structure or a run of parallel items, a diagram (`Diagrams`_) or a table says it in
less. This reaches the Markdown documents and every code comment too.

**Cut timed context** -- when a thing changed and what it used to do -- everywhere but
version-bounded prose: changelog entries, deprecation notes and the version
directives. **Keep a design decision**: where a reader would otherwise undo a
deliberate choice, its reason is tightened rather than removed.

Heading Case and Shape
~~~~~~~~~~~~~~~~~~~~~~

**Title Case, and short.** Sentence case is only for a heading that genuinely is a
sentence, and a sentence should rarely be a title at all. Title Case is the
conventional kind: ``a``, ``an``, ``the``, ``and``, ``or``, ``of``, ``in``, ``for``
and ``to`` stay lowercase unless they lead, as in *Issue and Pull Request Labels*.

**Casing is the easy half.** A correctly cased heading still breaks the rule if it is
a clause. A **finite verb** makes a heading a sentence and earns a rewrite; a gerund or
infinitive phrase is a noun phrase and needs only re-casing, so *Running the tests*
becomes *Running the Tests*. A heading must also describe its section; check that on
any rewrite.

**A module docstring's** ``=`` **title underline runs six past the title.** The title
is measured as written, inline markup included, and every module under
:file:`lorem/`, private ones included, opens on a Title Case one. Ruled on
:issue:`220`; :file:`tests/project/test_docs_module_title_underline_unit.py` fails on
a module there without one, or on an underline of any other length.

.. code-block:: python

   """Lorem Ipsum Generator
   ===========================

   """

Renaming a Heading
~~~~~~~~~~~~~~~~~~

**Re-measure the underline against the new text.** A case flip usually keeps the
length; a rewrite rarely does.

**A heading is a link target, so a rename is a repository-wide sweep**, not a
:file:`docs/source/` one: ``.rst`` prose, ``:ref:`` and ``:doc:`` link text, toctree
entries, implicit ```Text`_`` references, :mod:`lorem` docstrings, :file:`tests/` and
the Markdown files. **Derive the old headings from the pre-change file, not from the
diff**, which drops any heading whose underline is outside the hunk.

The documentation builds with ``-W -n`` (:doc:`../testing`), so a dead
cross-reference in rendered text fails it. Nothing catches a stale name in a Markdown
file, a test or a comment, nor the prose around a renamed heading, such as a
following *it* left without its antecedent.

Diagrams
~~~~~~~~

**Draw the structure, and keep the prose beside it short.** A pipeline, a hierarchy, a
call chain, a lifecycle or a decision procedure gets a diagram rather than ASCII art,
even where its paragraph reads well, since a graph reads faster. Within these bounds:

*  **A short sequence does not earn a graph.** Two steps read well as a sentence.
*  **A rationale stays prose.** A diagram carries structure and sequence, not *why* a
   choice was made.
*  **Do not redraw a graph another page already has.**
*  **Every node and edge traces to the code or to the page**, so `Accuracy`_ applies
   to each.

**Neither Mermaid nor draw.io is the default**: draw each diagram in whichever lays
its shape out better, judged on the render. **A diagram whose nodes link to pages
stays Mermaid**, which links a node to a page on the built site where an SVG
embedded as an image cannot, as the call flow on :doc:`/lorem/index` does. **A README
diagram is a draw.io export**, since PyPI shows a Mermaid block as code; it is
committed as its source, :file:`docs/source/_static/diagrams/<name>.drawio`, beside
its SVG export, with a dark twin for furo's dark mode.

**The logo is the owner's artwork, not a diagram**: :file:`docs/Lorem.svg` and its
PNG, :file:`docs/Lorem.png`, sit outside the draw.io, source and dark-twin rules
above (:issue:`159`).

**Every diagram is vertical**, of either kind, because a horizontal one renders too
small to read. Vertical means the flow runs top to bottom. Where a vertical layout
runs wide or piles up its labels, regroup it, break its long labels or split it --
never turn it on its side. **In Mermaid**, that means:

*  A flowchart is ``flowchart TD`` or ``flowchart TB``, and so is every subgraph in
   one. A subgraph with no edge to a node outside it takes the other direction unless
   it sets its own, so it sets ``direction TB``.
*  A state diagram is ``stateDiagram-v2`` with ``direction TB``.
*  A sequence diagram is allowed only while its participants are few, since they lay
   out side by side; ``wrap: true``, ``width`` and ``actorMargin`` in its front matter
   wrap its messages between narrow participants, as the decision loop on
   :doc:`../maintenance` does.
*  A layout that runs wide stacks siblings with an invisible link (``A ~~~ B``),
   groups nodes in subgraphs, breaks a long label with ``<br/>`` or lowers
   ``nodeSpacing`` in the front matter. In a top-down flowchart, the ``dagre`` layout
   ranks a node from the nodes below it, so a short chain of invisible links sinks to
   the bottom: every chain in a grid ends on its bottom row.
*  A subgraph title wraps at 200 pixels and clips past its first line. A longer one
   sets ``themeCSS: ".cluster-label div { max-width: none !important; }"`` in the
   front matter.

The rest of the Mermaid mechanics:

*  **A diagram is a bare** ``.. mermaid::`` **with no directive options.** Leave the
   sizing and layout to :file:`docs/source/conf.py`, whose ``mermaid_init_config``
   sets them for each diagram type; a new type needs its own entry there.
*  **Mermaid is pinned** by ``mermaid_version`` in :file:`docs/source/conf.py`, so a
   bump re-checks every diagram under the new release.
*  **Quote a node label whose text Mermaid would otherwise parse**, and leave a bare
   identifier bare. Inside a quoted label, ``<br/>`` breaks the line and a literal
   ``<`` or ``>`` is ``&lt;`` or ``&gt;``. A flowchart label is plain text, so an
   underscore is written as it is.
*  **A** ``click`` **is a link**, ``click <node> href "<page>.html#<anchor>"``, its
   target relative to its page, since GitHub Pages serves the site under
   ``/lorem/``; ``#<anchor>`` alone links within the page. Sphinx's ``-n`` checks no
   target, so check each against the ``id`` the build writes.
*  **A diagram's text alternative** is its ``accTitle`` and ``accDescr``, which
   Mermaid writes into the SVG as its title and description. The description names
   the diagram's kind and walks its nodes and edges.

:file:`tests/project/test_docs_config.py` fails on a flowchart or state diagram that is
not top-down, on a sequence diagram whose front matter does not set ``wrap: true``,
and on a diagram missing either text.
The ``test_docs_mermaid_*_unit.py`` modules beside it also fail on a ``\_`` in a
flowchart, on a state diagram with no top-level ``direction TB``, on an empty text and
on a ``click`` naming no ``id`` the build writes.

Toctree Captions
~~~~~~~~~~~~~~~~

**A caption renders wherever its own toctree renders.** A toctree in the **root**
document renders into the global sidebar, so its caption is visible from every page;
a **nested** toctree renders only in its own page's body. So the root toctrees in
:file:`docs/source/index.rst` carry captions, and are ``:hidden:`` so that each
caption does not render twice on the root page; a nested toctree, as on
:doc:`index`, takes none and takes ``:maxdepth: 1``.

For the same reason, add no inline ``.. contents::``: ``furo`` already renders a
sticky page-local table of contents on every page. The one in
:file:`docs/source/index.rst` is commented out and stays so.

Paraphrasing a Ruling
~~~~~~~~~~~~~~~~~~~~~

Write a ruling in your own words. **Do not quote the owner verbatim.** A quotation is
pinned to the moment it was said, so it cannot be corrected when its subject moves,
and a test asserting on it fails when the wording is tidied rather than when the claim
stops being true. Say what was ruled and where, and leave the wording there.

**Name the issue, not the pull request.** A pull request describes the day it merged;
the issue, where the ruling was asked for and given, outlives the work. **Cite a ruling
given in a pull request's review by the issue that pull request closes**, as
``ruled in review of <PR> (:issue:`N`)``. Where it closes several, cite the one the
ruling concerns. Where it closes none, cite the pull request
with ``:pr:`` and say that no issue holds the ruling. The changelog and
:file:`tests/` are exempt: a changelog entry cites its issue and its pull request, or
the pull request alone where no issue holds the change, so a reader can find the
change.

Accuracy
~~~~~~~~

**Verify a claim against the code it describes, never against another document.**
Where prose and code disagree the code wins and the prose is fixed. **A claim about a
released version is measured on that release's artifact**, since a tag may differ
from what shipped.

**State no count.** A count of things in the codebase or the documentation drifts as
soon as what it counts changes, so living prose words the claim without one -- *every
function*, *the remaining entries*. Code constants, versions and issue numbers are not
counts, and a measurement that justifies a design choice stays, stated as a
measurement. Released changelogs are a frozen record and keep theirs.

**Treat** ``every``, ``all``, ``each`` **and** ``none`` **as a claim about members, and
check the members one at a time.** A keyword search is not a sweep: take every cited
repository path in each form it is written in -- slash path, dotted module, bare
filename -- and re-check each against the diff since the merge base.

Resolvable Targets
~~~~~~~~~~~~~~~~~~

**A** ``.. module::`` **target must name a module that imports.** A dangling one adds
a module-index entry for a module that does not exist and a cross-reference target
that resolves to nothing. :file:`tests/project/test_docs_config.py` fails on one
naming anything but a public module of :mod:`lorem`, and on a page documenting the
test suite.

**Every public module has a page of its own**, and a private one, which defines no
public function or class, has none (:ref:`package-layout`). **Prose names the real
defining module, not a re-export**, with a ``~`` role such as
``:func:`~lorem.iterators.word```, which renders as the bare name. The same test
fails on a public module with no directive, and on a private one defining a public
function or class.

**Under a** ``.. module::``, **a hand-written** ``.. data::`` **or** ``.. function::``
**takes the bare name.** The module directive supplies the prefix, so a dotted name
there registers the prefix twice.

When something is removed, its documentation entry goes too: with a
``versionremoved`` note where a user could have depended on it, deleted outright where
it never shipped.

Class Members and Private Names
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

**An** ``autoclass`` **lists its members in source order**, by the
``member-order: bysource`` default in :file:`docs/source/conf.py`, and **a class
docstring carries no** ``Attributes`` **section**: Napoleon renders one as a
*Variables* field list of private state, and each attribute keeps its ``#:`` comment
instead.

**A private name is documented only if something public links to it**: a role in a
public docstring, or on a user page, any page under :file:`docs/source/` outside
:file:`contributing/`. So :doc:`/lorem/generator` documents
:data:`lorem.generator._TEXT`, the default ``pool`` every function names, with
``:no-value:``, since its value is the whole word list.

Version Directives
~~~~~~~~~~~~~~~~~~

**One** ``versionadded`` **per version in a docstring or prose block**; same-version
directives merge. **A body that only names the thing added is dropped**, leaving the
bare tag, since the summary already names it.

**Every release that changed a documented object's output or behaviour gets a**
``versionchanged`` **on that object**, a changelog *Fixed* entry as much as a
*Changed* one. A change to which exception a call raises is recorded too, though it
is not breaking (:ref:`process`): a ``versionchanged`` on the object and a clause on
the release's changelog page.

**A directive names a release**: a changelog page's, a post-release such a page names
with its date, the release ``__version__`` leads up to or the patch, minor or major one
after it, since a directive may name the release in progress before its page exists;
never a pre-release, a development release or a version that never shipped.
**An object keeps the first such release that shipped it, wherever it has moved
since**, and each move is recorded once, on the page of the module it moved to, which
carries no other ``versionadded`` for that release. **A name shipped with a leading
underscore and made public without it counts as new in the release that publishes it,
not the one that first shipped it**, since its underscore kept it out of the public
contract, even where a release documented it: it carries no ``versionchanged`` for
that release or an earlier one and no earlier ``versionadded``.

Format and Mechanics
~~~~~~~~~~~~~~~~~~~~

*  **reStructuredText under** :file:`docs/source/`, **Markdown outside it.** The
   Markdown files at the repository root and the templates under :file:`.github/` are
   Markdown because GitHub and PyPI render them rather than Sphinx.
*  **Cite an issue, a pull request or a Discussion by role wherever Sphinx renders
   the text.** In an ``.rst`` page, a docstring or a ``#:`` doc-comment an issue is
   ``:issue:`NNN```, a pull request ``:pr:`NNN``` and a Discussion
   ``:discussion:`NNN```, by what the number is: a bare ``#NNN`` renders as plain text
   there. The roles are ``extlinks`` in :file:`docs/source/conf.py`, each rendering as
   ``#NNN``. A plain ``#`` comment, :file:`tests/` and any other unrendered file keep
   ``#NNN``, which GitHub links. A link into another repository keeps its URL, as does
   one to an issue, a pull request or a Discussion with a fragment, a further path or
   a suffix, such as a comment, a pull request's files or its ``.diff``, which no role
   can express. :file:`tests/project/test_docs_issue_pr_roles_unit.py` fails on a bare
   number, the URL of an issue, a pull request or a Discussion, in a link of any form
   or on its own, or a role of the wrong kind in rendered text (:issue:`167`), taking
   each number's kind from :file:`tests/project/issue_pr_roles_fixtures/kinds.json`,
   a snapshot of the tracker's issues and pull requests. It skips a number above the
   file's highest; at or below it, an ``:issue:`` or ``:pr:`` role fails on a number
   the file records as the other kind or lacks, and a ``:discussion:`` role on one the
   file records. ``python util/issue_pr_kinds.py`` rewrites the file, and the weekly
   Issue and PR Kinds workflow proposes the rewrite (:doc:`../workflows`).
*  **A Markdown link to a repository file is an absolute** ``blob/main`` **URL**, since
   PyPI resolves no relative link and should show released files.
