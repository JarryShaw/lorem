<p align="center"><img src="https://raw.githubusercontent.com/JarryShaw/lorem/main/docs/Lorem.svg" alt="lorem logo" width="160"></p>

# lorem -- Pythonic Lorem Ipsum Generator

> For technical and maintenance information, see the
> **[Official Documentation](https://jarryshaw.github.io/lorem/)**.

lorem is an open-source Python library that generates *lorem ipsum* placeholder text -- words,
sentences and paragraphs -- from the words of the original passage, or from a word pool of your own.
It installs as `python-lorem`, imports as `lorem`, and needs nothing outside the standard library.

Requires **Python 3.7** or later. CI blocks on the Pythons that are not end-of-life, and tests the
end-of-life ones without letting a failure block anything. A source build needs Python 3.10 or
later, so 3.7 to 3.9 install the wheel.

## Features

| Feature | What it does |
|---|---|
| 📝 **Text as a string** | [`get_word()`](https://jarryshaw.github.io/lorem/lorem/strings.html#lorem.strings.get_word), [`get_sentence()`](https://jarryshaw.github.io/lorem/lorem/strings.html#lorem.strings.get_sentence) and [`get_paragraph()`](https://jarryshaw.github.io/lorem/lorem/strings.html#lorem.strings.get_paragraph) return a number of random words, sentences or paragraphs, joined by `sep`. |
| 🔁 **Endless generators** | [`word()`](https://jarryshaw.github.io/lorem/lorem/iterators.html#lorem.iterators.word), [`sentence()`](https://jarryshaw.github.io/lorem/lorem/iterators.html#lorem.iterators.sentence) and [`paragraph()`](https://jarryshaw.github.io/lorem/lorem/iterators.html#lorem.iterators.paragraph) yield a fresh text on every `next()`, so a caller takes as many as it needs. |
| 🎲 **Random shapes** | A `get_*` function's `count` is a number or a `(low, high)` range to draw one from, and `comma`, `word_range` and `sentence_range` are `(low, high)` ranges for the commas in a sentence, the words in each of its clauses, and the sentences in a paragraph. |
| 📚 **Your own words** | `pool` takes words of your own in place of the original passage's, and the `func` of `word()` and `get_word()` transforms each word, as the name of a `str` method or a function. |
| 🌱 **Seeded output** | What a call returns under a given `random.seed()` is part of the 2.x contract, on the same Python with an ordered `pool` and a deterministic `func`, so a test or a fixture can rely on it. |

## Installation

```shell
pip install python-lorem
```

The project installs as `python-lorem` and imports as `lorem`. `pip install lorem` installs a
different project, whose own `lorem` package shadows this one: see [Troubleshooting](#troubleshooting).

Or from a clone of `develop` (a plain clone is the released `main`), for unreleased changes and
development:

```shell
git clone -b develop https://github.com/JarryShaw/lorem.git
cd lorem
pip install -e .
```

The `docs` extra is for working on lorem itself, and is listed under
[Extras](https://jarryshaw.github.io/lorem/#extras) in the documentation.

From conda:

```shell
conda install -c jarryshaw lorem
```

On a Python older than 3.7, pin the 1.x line, whose 1.4.x releases get security fixes only, as
[SECURITY.md](https://github.com/JarryShaw/lorem/blob/main/SECURITY.md) says:

```shell
pip install "python-lorem<2"
```

## Usage

A call seeded with `random.seed()` returns the same text on every run:

```python
import random

import lorem

random.seed(0)
print(lorem.get_sentence())
```

> Sed mollit aliquip velit ipsum.

A `get_*` function takes its `count` as a number or as a range, and a generator yields fresh
text without end, so `itertools.islice` takes as many as are needed:

```python
import itertools

import lorem

print(lorem.get_paragraph(count=(2, 4)))  # two to four paragraphs, one to a line
print(lorem.get_word(count=4, func='upper', pool=['spam', 'ham', 'eggs']))  # words of your own
print(list(itertools.islice(lorem.sentence(), 4)))  # four sentences, each drawn afresh
```

## Troubleshooting

An `AttributeError` on a function this module provides, such as
`lorem.get_sentence`, usually means that `import lorem` loads the package of the
`lorem` distribution instead of this module. That package has a `sentence` and a
`paragraph` of its own, so those names can exist and still not be this module's.
Check with the Python that runs your code, from your script's directory:

```sh
python -m pip show python-lorem   # this project: should be found
python -m pip show lorem          # the other project: should not be found
python -c "import lorem; print(lorem.__file__)"
```

If `lorem` is found, uninstall it, then reinstall `python-lorem`:

```sh
python -m pip uninstall lorem
python -m pip install --force-reinstall python-lorem   # restores files the uninstall removed; a plain install skips it
```

If `lorem.__file__` is under neither the `Location` nor, for an editable install,
the `Editable project location` that `pip show python-lorem` prints, `import lorem`
loads another file, such as a `lorem.py` of your own next to your script.

## Documentation

The [official documentation](https://jarryshaw.github.io/lorem/) has the
[API reference](https://jarryshaw.github.io/lorem/lorem/index.html), which draws how the functions call
each other and lists the page of each module, where each name has its entry:

| Name | Gives | Parameters |
|---|---|---|
| [`get_word()`](https://jarryshaw.github.io/lorem/lorem/strings.html#lorem.strings.get_word) | random words, joined by `sep` | `count, *, sep, func, args, kwargs, pool` |
| [`get_sentence()`](https://jarryshaw.github.io/lorem/lorem/strings.html#lorem.strings.get_sentence) | random sentences, joined by `sep` | `count, *, sep, comma, word_range, pool` |
| [`get_paragraph()`](https://jarryshaw.github.io/lorem/lorem/strings.html#lorem.strings.get_paragraph) | random paragraphs, joined by `sep` | `count, *, sep, comma, word_range, sentence_range, pool` |
| [`word()`](https://jarryshaw.github.io/lorem/lorem/iterators.html#lorem.iterators.word) | random words without end, each drawn afresh | `count, *, func, args, kwargs, pool` |
| [`sentence()`](https://jarryshaw.github.io/lorem/lorem/iterators.html#lorem.iterators.sentence) | random sentences without end, each drawn afresh | `count, *, comma, word_range, pool` |
| [`paragraph()`](https://jarryshaw.github.io/lorem/lorem/iterators.html#lorem.iterators.paragraph) | random paragraphs without end, each drawn afresh | `count, *, comma, word_range, sentence_range, pool` |
| [`LoremGenerator`](https://jarryshaw.github.io/lorem/lorem/generator.html#lorem.generator.LoremGenerator) | the word pool the generators draw from, and the methods building each text | `pool, *, dupe` |

Release notes are in the [changelog](https://jarryshaw.github.io/lorem/changelog.html);
contribution guidelines are in
[CONTRIBUTING.md](https://github.com/JarryShaw/lorem/blob/main/CONTRIBUTING.md), and
reporting a vulnerability is covered in
[SECURITY.md](https://github.com/JarryShaw/lorem/blob/main/SECURITY.md).
