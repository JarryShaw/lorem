# How to Contribute

This document covers the development workflow, the commit message format, and the repository rules
that are easy to trip over. The README covers installation; the *Contributing* pages of the
documentation, under `docs/source/contributing/`, cover the conventions, the workflows and the
release process.
[`maintaining.md`](https://github.com/JarryShaw/.github/blob/main/docs/maintaining.md) in
`JarryShaw/.github` summarises the conventions lorem shares with PyPCAPKit and DictDumper; this
repository's documentation wins where the two differ.

## Getting Started

- Fork the repository on GitHub.
- The test suite needs only the standard library, so a checkout runs it with nothing installed.
- Read the *Testing* page (`docs/source/contributing/testing.rst`) for the commands.

## Contribution Flow

- Create a topic branch from `develop`, which carries the next minor or major release, or from
  `main`, the released line, for a fix to it or the upkeep `main` needs to keep CI and the release
  running. A patch release ships only those, so a feature starts from `develop`. A fix to 2.0.0
  starts from `main` too once `develop` has merged into it for that release (*Branches* in
  `docs/source/contributing/conventions/process.rst`).
- Make commits of logical units, and add a test case if the change fixes a bug or adds functionality.
- Run the tests and make sure they pass (see below).
- Describe a user-visible change in the pull request, and leave its changelog entry to the
  maintainer (see below).
- Format the commit messages as below.
- Push the branch to your fork and open a pull request against the branch you started from.

## Running the Tests

```shell
python -m unittest discover -s tests -t . -v
```

Check that `lorem` imports from your checkout (`python -c 'import lorem; print(lorem.__file__)'`),
since an installed copy otherwise wins. Every leg of Unit Tests but the coverage one runs that
command, the end-of-life Pythons included; the coverage leg runs the same discovery under
`coverage run --parallel-mode`. Off `latest` a leg runs the `ALL` test tier alone
(`LOREM_TEST_TIER=ALL`, *Test Tiers* in `docs/source/contributing/testing.rst`). So an `ALL`
module and the helpers it imports keep to Python 3.7 syntax, while a `LATEST` module may use any
syntax `latest` parses. The tests are plain `unittest` and need only the standard library: a check
needing a third-party package skips without it. The modules under `tests/project/` are pins: they
read the repository's own text, and skip, naming the file, where the source distribution leaves it
out.

**Output under a given `random.seed()` is part of the 2.x contract**, on the same Python with an
ordered pool and a deterministic `func`, so a change must not alter what a seeded call returns (*The
`breaking` Label* in `docs/source/contributing/conventions/process.rst`).

## Changelog Entries

Entries live in `docs/source/changelog/<version>.rst`, one page per final release, a pre- or
post-release folding into the next final one's, listed newest first in the toctree of
`docs/source/changelog.rst`. A page groups its entries in sections by kind, *Added*, *Changed*,
*Deprecated*, *Fixed* and the rest, each entry a bullet citing its issue and its pull request,
`` (:issue:`NNN`, :pr:`NNN`) ``, or the pull request alone where no issue holds the change; a small
page may keep flat bullets led by their kind, `* **Fixed** -- …` (*Changelog Entry Granularity* in
`docs/source/contributing/conventions/process.rst`).

**Pull requests add no changelog entry of their own.** The maintainer writes a release's entries in
one central changelog pull request, and those of work merging after it in a follow-up one, because
pull requests that each edit the same file conflict on every merge. Describe the user-visible
change in your pull request, and keep `docs/source/changelog/` and `CHANGELOG.md` out of the diff.

**`CHANGELOG.md` is generated — never edit it by hand.** `util/changelog_md.py` derives it from the
newest entry, the first in that toctree, for the source distribution and other readers of Markdown:

```shell
python util/changelog_md.py            # regenerate CHANGELOG.md
python util/changelog_md.py --check    # exit non-zero, with a diff, if it has drifted
```

## Documentation

Documentation is reStructuredText under `docs/source/`, and the docstrings in `lorem` are
reStructuredText too, since the API reference renders from them. The Markdown files at the
repository root and the templates under `.github/` are Markdown because GitHub and PyPI render them
rather than Sphinx. Any page added under `docs/source/` is `.rst`. Build the documentation with
warnings as errors, as Read the Docs installs it:

```shell
python -m pip install -r docs/requirements.txt -e .
python -m sphinx -b html -W -n docs/source /tmp/lorem-docs
```

`make docs-autobuild` serves the pages and rebuilds them as `docs/source/` or `lorem/` changes,
through `sphinx-autobuild` from the Pipfile.

## Coding Style

[PEP 8](https://peps.python.org/pep-0008/) is the baseline, and the repository's own linters win
where they differ from it, notably on line length: 120 for `pylint` and `pycodestyle`, 100 for
`isort`. lorem requires Python 3.7, so `lorem/`, the `ALL`-tier tests with the helpers they
import, and the `util/` scripts `tests/_util_floors.py` lists keep to Python 3.7 syntax, a newer
runtime API behind a `sys.version_info` branch, and every annotated module starts with
`from __future__ import annotations`. Run
the linters through the `Makefile`, which carries their flags, with `RUN=` emptying its `pipenv run`
prefix outside pipenv:

```shell
make isort        # import ordering over lorem/ and util/, in place
make pycodestyle  # PEP 8 layout
make pylint       # errors, warnings, refactoring and docstring style
make mypy         # type checking over lorem/
make mypy-types   # install the stub packages the last mypy run found missing
make bandit       # security lint
make vermin-ci    # minimum-Python-version check, against 3.7
```

The `Lint` workflow runs `pycodestyle`, `pylint`, `mypy`, `bandit` and `vermin-ci` on every pull
request into `main` or `develop`, through the same targets, with `RUN=`. The test suite runs `isort`
instead: `tests/project/test_isort_clean.py` fails on an import `make isort` would move.
**`pycodestyle` and `actionlint` block a merge**; `bandit`, `mypy`, `vermin` and `pylint` are
advisory, with `continue-on-error`, so their findings annotate the run without failing it.
`actionlint` lints the workflow YAML, so a change under `.github/` can turn `Lint` red.

One trap: `make vermin` redirects its report into `temp/vermin.txt`, so when vermin fails, Make
stops at the redirect with the report unread. `make vermin-ci` runs the same flags to stdout, which
is why CI uses it.

### Format of the Commit Message

The subject line says what changed, and the body says why:

```
type(scope): what changed (#issue)
BLANK LINE
why this change was made
BLANK LINE
footer (optional)
```

`type` is one of `feat`, `fix`, `docs`, `test`, `perf`, `refactor`, `ci`, `chore` or `release` — the
type labels (*Issue and Pull Request Labels* in `docs/source/contributing/conventions/process.rst`).
A packaging or tooling change, such as to `pyproject.toml` or the `Makefile`, is `chore`, not `ci`.
`scope` names the part affected — `changelog`, `tests`, `workflows` — and is omitted where nothing
narrower than the whole project applies, as in `docs:`. The subject says what the change does, for
one issue as for several, and the squash merge appends the pull request's number. Older commits
carry no type; follow the form above.

A breaking change, one a caller can observe without changing their code (*The `breaking` Label* in
`docs/source/contributing/conventions/process.rst`), has the subject `type(scope)!:` and one
`BREAKING-CHANGE:` footer per break, saying what a caller sees change. Hyphenate the footer, since
git reads `BREAKING CHANGE:` as body text rather than a trailer.

Reference issues and pull requests as `#nnn`, in the subject where they fit and in the body
otherwise. Keep the subject to one line and as short as clarity allows; there is no hard column
limit, so do not truncate the meaning to hit one. Say why in the body: the defect observed, or the
behaviour that was wrong, rather than "Improve documentation."
