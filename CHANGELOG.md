## 2.0.0 -- unreleased

A major release: Python 3.7 or later, where 1.4.0 allowed 3.5, and the changes 1.4.0 warned for: every option keyword-only, `str` pools and ranges below 1 refused, `LoremGenerator.pool` private, and only a sentence's first letter capitalised. Every `next()` draws fresh text and a sentence takes exactly the commas `comma` draws, so seeded output changes, once: what a call returns under a given `random.seed()` then holds across 2.x, on the same Python with an ordered pool and a deterministic `func`. `LoremGenerator` and the functions live in the public modules `lorem.generator`, `lorem.iterators` and `lorem.strings`, and `lorem` still exports them. Includes `2.0.0rc1` (2027-01-02), a pre-release, dated by its GitHub Release's publication, in UTC.

### Breaking Changes

- Every parameter after the first, `count` or `LoremGenerator`'s `pool`, is keyword-only, as is every parameter of `gen_word()`, `gen_sentence()` and `gen_paragraph()`: passing one by position, as in `get_word(3, '-')` or `LoremGenerator(words, 2)`, raises `TypeError`, where 1.4.0 warned ([#180](https://github.com/JarryShaw/lorem/issues/180), [#209](https://github.com/JarryShaw/lorem/pull/209)).

- lorem requires Python 3.7 or later, where 1.4.0 allowed 3.5; an older Python keeps `python-lorem<2`. A source build needs Python 3.10 or later, so 3.7 to 3.9 install the wheel, where 1.4.0's source distribution built on 3.7 and later ([#204](https://github.com/JarryShaw/lorem/issues/204), [#213](https://github.com/JarryShaw/lorem/pull/213), [#226](https://github.com/JarryShaw/lorem/issues/226), [#227](https://github.com/JarryShaw/lorem/pull/227)).

- `word()`, `sentence()` and `paragraph()` default to `count=None` and draw a fresh word, sentence or paragraph on every `next()`, where they defaulted to `count=1` and an integer `count` repeated its items; an integer `count` above zero now draws as `None` does ([#205](https://github.com/JarryShaw/lorem/issues/205), [#215](https://github.com/JarryShaw/lorem/pull/215)).

- Every function draws its words a pass at a time, each pass a fresh shuffle of one copy of the pool, as `LoremGenerator` does with `dupe` copies, where the `get_*` functions and an integer `count` drew words and sentences from `count` copies shuffled together, and paragraphs from more, so `get_paragraph()` repeated words before the pool ran out. Of an iterator or generator `pool` they drew one copy, reshuffled in place. A held `LoremGenerator` follows a `random.seed()` from its next pass, where a reseed never reset the pool's order. Seeded output changes once ([#205](https://github.com/JarryShaw/lorem/issues/205), [#215](https://github.com/JarryShaw/lorem/pull/215)).

- `LoremGenerator` draws `dupe` copies of an iterator or generator `pool` on each pass, where 1.x drew one, so such a pool's seeded output changes for a `dupe` above 1 ([#223](https://github.com/JarryShaw/lorem/issues/223), [#224](https://github.com/JarryShaw/lorem/pull/224)).

- A sentence takes exactly the number of commas `comma` draws, where each went in with even odds until one did not, and a `word_range` or `sentence_range` of two integers whose low bound is below 1 raises `ValueError`, where 1.4.0 warned, as does a `comma` of two integers whose low bound is below 0, which 1.4.0 accepted without a warning ([#206](https://github.com/JarryShaw/lorem/issues/206), [#215](https://github.com/JarryShaw/lorem/pull/215), [#237](https://github.com/JarryShaw/lorem/issues/237), [#239](https://github.com/JarryShaw/lorem/pull/239)).

- A `str` `pool` raises `TypeError` wherever a pool is taken, before any word is drawn, where 1.x drew its letters as words and 1.4.0 warned ([#207](https://github.com/JarryShaw/lorem/issues/207), [#216](https://github.com/JarryShaw/lorem/pull/216)).

- A `pool` entry that is empty or whitespace only raises `ValueError` wherever an empty pool does, on the call for a sequence, set, mapping or mapping view and on the first draw for any other iterable or a `LoremGenerator`'s pool, where 1.4.0 accepted it without a warning and drew it as a word ([#238](https://github.com/JarryShaw/lorem/issues/238), [#251](https://github.com/JarryShaw/lorem/pull/251)).

- `LoremGenerator.pool`, which warned on reading in 1.4.0, is removed and the word pool is private, so `gen_word()` no longer draws from a `pool` a subclass defines ([#207](https://github.com/JarryShaw/lorem/issues/207), [#216](https://github.com/JarryShaw/lorem/pull/216)).

- A sentence's first word has only its first letter capitalised, so `iPhone` starts one as `IPhone`, where `str.capitalize()` gave `Iphone` and 1.4.0 warned. `gen_sentence()` passes that word's `gen_word()` call a function as `func`, where it passed `'capitalize'`, so an override of `gen_word()` must accept a callable `func`, as the method does ([#207](https://github.com/JarryShaw/lorem/issues/207), [#216](https://github.com/JarryShaw/lorem/pull/216)).

- `LoremGenerator`'s and each function's `__module__` names its public module, where it was `lorem`, so the class's `repr` and new pickles name it there, and their API reference entries move to the module pages. Patching `lorem.LoremGenerator` no longer changes what the functions draw; patch `lorem.iterators.LoremGenerator` instead. `lorem` no longer has any of the modules or typing names it imported as attributes, such as `random`, `os` or `Any`, so patch `random.randint` rather than `lorem.random.randint`. `lorem._TEXT` is removed; the default pool is now `lorem.generator._TEXT` ([#220](https://github.com/JarryShaw/lorem/issues/220), [#221](https://github.com/JarryShaw/lorem/pull/221)).

- On Python 3.10 and later, the `__annotations__` and `inspect.signature()` of lorem's functions and methods show their hints as strings, as `from __future__ import annotations` (PEP 563) keeps them, and `typing.get_type_hints()` returns the built-in and `collections.abc` generics they name, such as `tuple[int, int]` and `collections.abc.Iterable[str]`, where 1.4.0 gave `typing`'s aliases, such as `typing.Tuple[int, int]`, which compare unequal to them. Before 3.10, `lorem` resolves them at import into their `typing` equivalents, so both give what 1.4.0 gave ([#204](https://github.com/JarryShaw/lorem/issues/204), [#213](https://github.com/JarryShaw/lorem/pull/213), [#226](https://github.com/JarryShaw/lorem/issues/226), [#227](https://github.com/JarryShaw/lorem/pull/227)).

### Added

- The public modules `lorem.generator`, holding `LoremGenerator`, `lorem.iterators`, holding `word()`, `sentence()` and `paragraph()`, and `lorem.strings`, holding `get_word()`, `get_sentence()` and `get_paragraph()`, each with a page of the API reference. `lorem` re-exports every public name, and a pickle naming one on `lorem` still loads ([#220](https://github.com/JarryShaw/lorem/issues/220), [#221](https://github.com/JarryShaw/lorem/pull/221)).

### Documentation

- `SECURITY.md` gives 1.4.x security fixes for 12 months after 2.0.0 ([#208](https://github.com/JarryShaw/lorem/issues/208), [#214](https://github.com/JarryShaw/lorem/pull/214)).

### Packaging

- The package metadata declares its licence as the SPDX expression `BSD-3-Clause`, with `LICENSE` as its licence file (PEP 639), where it gave the licence as text and a classifier ([#204](https://github.com/JarryShaw/lorem/issues/204), [#213](https://github.com/JarryShaw/lorem/pull/213)).

- The Python version classifiers name only 3.11 to 3.15, the CPython versions CI blocks on, where they named every Python from 3.5 to 3.15 ([#204](https://github.com/JarryShaw/lorem/issues/204), [#213](https://github.com/JarryShaw/lorem/pull/213)).

### Project Infrastructure

- A release asks for its approval only once its test gate and its own Conda Dry Run, of the commit it releases, have passed, where a maintainer dispatched a dry run on `main` by hand before approving ([#203](https://github.com/JarryShaw/lorem/issues/203), [#210](https://github.com/JarryShaw/lorem/pull/210)).

- CI blocks on Python 3.11 to 3.15 and PyPy 3.12, and tests Python 3.7 to 3.10 and PyPy 3.8 to 3.11 without blocking, where it tested Python 3.5 and 3.6 too ([#204](https://github.com/JarryShaw/lorem/issues/204), [#213](https://github.com/JarryShaw/lorem/pull/213), [#226](https://github.com/JarryShaw/lorem/issues/226), [#227](https://github.com/JarryShaw/lorem/pull/227)).

- A CI leg on Python 3.7 or later below the checked-out tree's `requires-python` skips its install and its tests with a notice naming both, where CI left it to fail ([#225](https://github.com/JarryShaw/lorem/issues/225), [#229](https://github.com/JarryShaw/lorem/pull/229)).

- Once a release has published its wheel, it installs and imports it on each Python that CI tests without blocking, CPython 3.7 to 3.10 and PyPy 3.8 to 3.11, and no release step waits on those legs ([#225](https://github.com/JarryShaw/lorem/issues/225), [#229](https://github.com/JarryShaw/lorem/pull/229)).

- A GitHub Release's generated notes list what changed since the newest final release below its version, where GitHub picked their base, a wrong one for a pre- or post-release ([#241](https://github.com/JarryShaw/lorem/issues/241), [#243](https://github.com/JarryShaw/lorem/pull/243)).

---

Full changelog: <https://jarryshaw.github.io/lorem/changelog.html>
