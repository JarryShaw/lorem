## 1.4.0 -- unreleased

Bad counts and empty pools refused on the call, positional options deprecated, `import lorem` on Python 3.5, and one typed wheel for every Python. Includes `1.3.0.post1` (2023-06-15), `1.3.0.post2` (2024-06-26) and `1.3.0.post3` (2024-06-26), post-releases of 1.3.0, each dated by its GitHub Release's publication, in UTC.

- **Changed** -- `word()`, `sentence()` and `paragraph()` check `count` and `pool` on the call, not on first iteration. A `count` that is not an integer raises `TypeError`. A `sentence()` or `paragraph()` `count` below one raises `ValueError` where iterating hung. An empty `pool` raises `ValueError`, on iteration for an unsized one, where it raised `RuntimeError` ([#134](https://github.com/JarryShaw/lorem/issues/134)).

- **Changed** -- `get_word()`, `get_sentence()` and `get_paragraph()` raise `TypeError` for any `count` that is not an integer or a tuple, where a float, string or list raised `ValueError` from `itertools.islice()`. They raise `ValueError` for an empty `pool`, where they raised `RuntimeError` ([#134](https://github.com/JarryShaw/lorem/issues/134)).

- **Changed** -- `paragraph()` and `get_paragraph()` raise `ValueError` when `word_range` or `sentence_range` draws a number that leaves no words (zero, or one negative), where they raised `RuntimeError` ([#134](https://github.com/JarryShaw/lorem/issues/134)).

- **Changed** -- `gen_word()`, `gen_sentence()` and `gen_paragraph()` raise `ValueError` for an empty word pool, where they raised `StopIteration` ([#134](https://github.com/JarryShaw/lorem/issues/134)).

- **Fixed** -- `import lorem` works on Python 3.5, where the trailing comma in 1.3.0's `word()` signature was a `SyntaxError` ([#134](https://github.com/JarryShaw/lorem/issues/134)).

- **Fixed** -- The `comma` documentation of `sentence()`, `paragraph()`, `get_sentence()`, `get_paragraph()` and `LoremGenerator`'s `gen_sentence()` and `gen_paragraph()` now says that `random.randint()` draws the most commas a sentence takes, not the number it gets ([#184](https://github.com/JarryShaw/lorem/issues/184)).

- **Deprecated** -- Passing a parameter after `count` by position to `word()`, `sentence()`, `paragraph()`, `get_word()`, `get_sentence()` or `get_paragraph()`, `dupe` to `LoremGenerator`, or any parameter to `gen_word()`, `gen_sentence()` or `gen_paragraph()`, emits a `DeprecationWarning` naming the function and each such parameter; 2.0.0 makes them keyword-only. The call works as before, with the same seeded output. Python shows the warning by default for a call in `__main__` from 3.7 (PEP 565), and under a test runner; 3.5 and 3.6 hide it unless warnings are enabled, as with `python -W default` ([#179](https://github.com/JarryShaw/lorem/issues/179)).

- **Changed** -- lorem is a package, `lorem/`, with a `py.typed` marker, so type checkers use its annotations. It was the single module `lorem.py`, and the `test_lorem` module is no longer installed beside it ([#136](https://github.com/JarryShaw/lorem/issues/136)).

- **Changed** -- One `py3-none-any` wheel installs on every Python from 3.5, replacing the wheel per interpreter that 1.3.0.post1 to 1.3.0.post3 shipped ([#136](https://github.com/JarryShaw/lorem/issues/136)).

- **Changed** -- The package no longer depends on `typing-extensions` on Python 3.7 and earlier ([#136](https://github.com/JarryShaw/lorem/issues/136)).

- **Fixed** -- The `docs` extra installs `sphinxext-opengraph`, where it named `sphinx-opengraph`, adds `sphinxcontrib-mermaid`, and requires Sphinx 9.0 or later ([#136](https://github.com/JarryShaw/lorem/issues/136)).

- **Changed** -- CI blocks on Python 3.11 to 3.15 and PyPy 3.12, and tests Python 3.5 to 3.10 and PyPy 3.8 to 3.11 without blocking; lorem still supports Python 3.5 and later ([#137](https://github.com/JarryShaw/lorem/issues/137)).

---

Full changelog: <https://jarryshaw.github.io/lorem/changelog.html>
