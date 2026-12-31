## 1.4.0 -- 2026-12-31

`count=None` for fresh text on every draw; bad counts and empty pools refused on the call; positional options deprecated, as are `str` pools, ranges below 1, reading `LoremGenerator.pool` and the capitals `str.capitalize()` lowers, each warning of what 2.0.0 does; `import lorem` on Python 3.5; and one typed wheel and one conda package for every Python. Includes `1.3.0.post1` (2023-06-15), `1.3.0.post2` (2024-06-26) and `1.3.0.post3` (2024-06-26), post-releases of 1.3.0, and `1.4.0a1` (2026-12-31), a pre-release, each dated by its GitHub Release's publication, in UTC. The `v1.0.3.post1` tag marks `1.3.0.post1`'s commit under a mistyped version.

### Added

- `word()`, `sentence()` and `paragraph()` take `count=None`, which draws a fresh word, sentence or paragraph on every `next()`, where an integer `count` repeats its items. An integer `count` gives what it gave, seeded output included ([#186](https://github.com/JarryShaw/lorem/issues/186)).

### Changed

- `word()`, `sentence()` and `paragraph()` check `count` and `pool` on the call, not on first iteration. A `count` that is neither an integer nor `None` raises `TypeError`. A `sentence()` or `paragraph()` `count` below one raises `ValueError` where iterating hung. An empty `pool` raises `ValueError`, on iteration for an unsized one, where it raised `RuntimeError` ([#134](https://github.com/JarryShaw/lorem/issues/134)).

- `get_word()`, `get_sentence()` and `get_paragraph()` raise `TypeError` for any `count` that is not an integer or a tuple, where a float, string or list raised `ValueError` from `itertools.islice()`. They raise `ValueError` for an empty `pool`, where they raised `RuntimeError` ([#134](https://github.com/JarryShaw/lorem/issues/134)).

- `paragraph()`, given an integer `count`, and `get_paragraph()` raise `ValueError` when `word_range` or `sentence_range` draws a number that leaves no words (zero, or one negative), where they raised `RuntimeError` ([#134](https://github.com/JarryShaw/lorem/issues/134)).

- `gen_word()`, `gen_sentence()` and `gen_paragraph()` raise `ValueError` for an empty word pool, where they raised `StopIteration` ([#134](https://github.com/JarryShaw/lorem/issues/134)).

### Deprecated

- Passing a parameter after `count` by position to `word()`, `sentence()`, `paragraph()`, `get_word()`, `get_sentence()` or `get_paragraph()`, `dupe` to `LoremGenerator`, or any parameter to `gen_word()`, `gen_sentence()` or `gen_paragraph()`, emits a `DeprecationWarning` naming the function and each such parameter; 2.0.0 makes them keyword-only. The call works as before, with the same seeded output. Python shows the warning by default for a call in `__main__` from 3.7 (PEP 565), and under a test runner; 3.5 and 3.6 hide it unless warnings are enabled, as with `python -W default` ([#179](https://github.com/JarryShaw/lorem/issues/179)).

- A `str` `pool`, whose letters are drawn as words, emits a `DeprecationWarning` wherever a pool is taken; 2.0.0 refuses it ([#187](https://github.com/JarryShaw/lorem/issues/187)).

- A `word_range` or `sentence_range` whose low bound is below 1 emits a `DeprecationWarning`; 2.0.0 gives every clause at least one word. Pass a low bound of 1 or more ([#187](https://github.com/JarryShaw/lorem/issues/187)).

- Reading `LoremGenerator.pool` emits a `DeprecationWarning`; 2.0.0 makes it private ([#187](https://github.com/JarryShaw/lorem/issues/187)).

- A sentence whose first word has a capital after its first letter emits a `DeprecationWarning`, since `str.capitalize()` lowercases the rest (`iPhone` starts it as `Iphone`); 2.0.0 capitalises only the first letter ([#187](https://github.com/JarryShaw/lorem/issues/187)).

### Fixed

- `import lorem` works on Python 3.5, where the trailing comma in 1.3.0's `word()` signature was a `SyntaxError` ([#134](https://github.com/JarryShaw/lorem/issues/134)).

- `typing.get_type_hints()` works on lorem's functions and on the constructor, `gen_word()` and `pool` of `LoremGenerator`, where it raised `NameError` or `TypeError`, and on Python 3.8 and earlier on `gen_sentence()` and `gen_paragraph()` too. `func` is hinted `Callable[..., str]`, where it was `Callable[[str], str]`, as it is passed `args` and `kwargs` too, and `args` `Tuple[Any, ...]`, where it was `tuple[str, ...]`. The `word()` examples call `itertools.islice()`, where they called `itertools.cycle()` with a count, which raised `TypeError` ([#134](https://github.com/JarryShaw/lorem/issues/134)).

- The `word_range` documentation of `sentence()`, `paragraph()`, `get_sentence()`, `get_paragraph()` and `LoremGenerator`'s `gen_sentence()` and `gen_paragraph()` now says that `random.randint()` draws from it the number of words in each comma-separated clause of a sentence, not in each sentence ([#175](https://github.com/JarryShaw/lorem/pull/175)).

- The `comma` documentation of `sentence()`, `paragraph()`, `get_sentence()`, `get_paragraph()` and `LoremGenerator`'s `gen_sentence()` and `gen_paragraph()` now says that `random.randint()` draws the most commas a sentence takes, not the number it gets ([#184](https://github.com/JarryShaw/lorem/issues/184)).

### Documentation

- The README says that lorem installs as `python-lorem` and imports as `lorem`, and that `pip install lorem` installs another project, whose `lorem` package shadows this one; its *Troubleshooting* section tells the two apart. It shows the lorem logo above its title ([#135](https://github.com/JarryShaw/lorem/issues/135), [#159](https://github.com/JarryShaw/lorem/issues/159)).

- The documentation has a switch between its versions, a page per release in this changelog, from the newest of which `CHANGELOG.md` is generated, a call-flow diagram on the API page and a contributing guide, and shows the lorem logo in its sidebar and as its favicon. `SECURITY.md` says how to report a vulnerability ([#139](https://github.com/JarryShaw/lorem/issues/139), [#159](https://github.com/JarryShaw/lorem/issues/159)).

### Packaging

- lorem is a package, `lorem/`, with a `py.typed` marker, so type checkers use its annotations. It was the single module `lorem.py`, and the `test_lorem` module is no longer installed beside it ([#136](https://github.com/JarryShaw/lorem/issues/136)).

- One `py3-none-any` wheel installs on every Python from 3.5, replacing the wheel per interpreter that 1.3.0.post1 to 1.3.0.post3 shipped ([#136](https://github.com/JarryShaw/lorem/issues/136)).

- The package no longer depends on `typing-extensions` on Python 3.7 and earlier ([#136](https://github.com/JarryShaw/lorem/issues/136)).

- The conda package is one `noarch: python` build for every platform, Windows again included, needing Python 3.5 or later, where 1.3.0.post2 and 1.3.0.post3 had one per Python, 3.8 to 3.12, for linux-64, osx-64 and osx-arm64 alone, and 1.3.0.post1 none. Each release installs it on linux-64, linux-aarch64, osx-64, osx-arm64 and win-64 under CPython 3.11 to 3.15 before uploading it ([#136](https://github.com/JarryShaw/lorem/issues/136), [#138](https://github.com/JarryShaw/lorem/issues/138)).

- PyPI shows the README as the package's description, where it showed `setup.py`'s docstring, whose usage gave `v0.1.0`'s signatures, and its *Changelog* link reaches this changelog, where it reached the GitHub releases. The classifiers name every Python from 3.5 to 3.15, where they stopped at 3.8, and the CPython and PyPy implementations ([#136](https://github.com/JarryShaw/lorem/issues/136)).

- The source distribution carries `CHANGELOG.md`, `CITATION.cff`, the changelog pages and the test suite, `tests/`, in place of `test_lorem.py` ([#136](https://github.com/JarryShaw/lorem/issues/136), [#140](https://github.com/JarryShaw/lorem/issues/140)).

- The `docs` extra installs `sphinxext-opengraph`, where it named `sphinx-opengraph`, adds `sphinxcontrib-mermaid`, and requires Sphinx 9.0 or later ([#136](https://github.com/JarryShaw/lorem/issues/136)).

### Project Infrastructure

- CI blocks on Python 3.11 to 3.15 and PyPy 3.12, and tests Python 3.5 to 3.10 and PyPy 3.8 to 3.11 without blocking; lorem still supports Python 3.5 and later ([#137](https://github.com/JarryShaw/lorem/issues/137)).

- A release publishes only once a maintainer approves its run: the wheel and the source distribution to PyPI and TestPyPI, and the conda package to the `jarryshaw` channel, each attached to the GitHub release too ([#138](https://github.com/JarryShaw/lorem/issues/138)).

---

Full changelog: <https://jarryshaw.github.io/lorem/changelog.html>
