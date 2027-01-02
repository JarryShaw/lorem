"""Skip a leg below the checked-out tree's ``requires-python`` by name (#225, PyPCAPKit#3699).

``main`` and ``develop`` share one tier-file format, and Sync Develop merges
``main`` into ``develop``, but their floors need not agree, so a matrix leg can be
below the floor of the tree it checked out. Each job that installs or tests on a
matrix Python runs this first, from the checkout's root, in the step ``Check the
tree's Python floor``::

    python util/python_floor.py

with ``LEG``, the leg's name, set, and ``JOB_SUMMARY_COPY`` where the job uploads
its summary. It asks whether the running interpreter's ``major.minor.micro``
satisfies :file:`pyproject.toml`'s ``requires-python``, as pip's
``check_requires_python`` does. Below it, it writes a ``::notice`` naming the
leg's version and the floor, a line of the job summary, and the output
``below=true``; otherwise ``below=false``. It exits 0 either way, and the install
and the tests after it run only where ``below`` is not ``true``. The
``conda-test`` jobs, whose install creates the leg's interpreter, run it on
conda's base Python with ``--python-version`` naming the leg's.

It fails open: a floor it cannot read writes a ``::warning`` and ``below=false``,
and fails no leg. It runs before anything is installed, so it keeps to the
grammar and standard library of the util floor, 3.7
(:file:`tests/_util_floors.py`): it reads ``requires-python`` with a TOML reader
of its own, as :mod:`tomllib` is 3.11's, and compares releases by PEP 440's rules
without ``packaging``. A specifier outside those, such as ``===`` or a
pre-release bound, fails open. It needs Python 3.7 or later: a 3.5 or 3.6 leg
fails the step with a ``SyntaxError`` instead of skipping, which on a KTLO leg
blocks nothing.

"""

from __future__ import annotations

import argparse
import os
import re
import sys
from typing import TYPE_CHECKING

try:  # run as `python util/<script>.py`, with util/ first on sys.path
    import _actions
except ImportError:  # imported as util.<script>, or loaded by path, from the repository root
    from util import _actions

if TYPE_CHECKING:
    from typing import Optional

__all__ = ['PYPROJECT', 'TITLE', 'UNREAD_TITLE', 'Unreadable', 'requires_python', 'running_version',
           'below_floor', 'main']

#: The file the floor is read from, under the checkout's root.
PYPROJECT = 'pyproject.toml'
#: The annotation's title, after the leg's name.
TITLE = " is below the tree's Python floor"
#: The warning's title where the floor cannot be read, after the leg's name.
UNREAD_TITLE = ": the tree's Python floor could not be read"

#: A bare TOML key.
BARE_KEY = re.compile(r'[A-Za-z0-9_-]+')
#: A TOML value that is no string: a boolean, a number or a date, or an array or inline table.
NOT_A_STRING = re.compile(r'true|false|[+-]?(?:inf|nan)|[+-]?[0-9][0-9A-Za-z_.:+-]*(?: [0-9][0-9:.+Z-]*)?'
                          r'|\[.*\]|\{.*\}', re.DOTALL)
#: TOML's escapes in a basic string, but ``\u`` and ``\U``.
ESCAPES = {'b': '\b', 't': '\t', 'n': '\n', 'f': '\f', 'r': '\r', '"': '"', '\\': '\\'}
#: A clause of a specifier: its operator, its version's release, and ``.*`` after it.
CLAUSE = re.compile(r'(?P<operator>~=|==|!=|<=|>=|<|>)\s*(?P<release>[0-9]+(?:\.[0-9]+)*)(?P<star>\.\*)?')
#: A version as PEP 440 spells it, less an epoch: its release, then a pre-, post- or dev-release and a local label.
VERSION = re.compile(r'v?(?P<release>[0-9]+(?:\.[0-9]+)*)(?:[-_.]?(?:a|b|c|rc|alpha|beta|pre|preview)[-_.]?[0-9]*)?'
                     r'(?:-[0-9]+|[-_.]?(?:post|rev|r)[-_.]?[0-9]*)?(?:[-_.]?dev[-_.]?[0-9]*)?'
                     r'(?:\+[a-z0-9]+(?:[-_.][a-z0-9]+)*)?', re.IGNORECASE)


class Unreadable(Exception):
    """The floor could not be read; the message says what."""


def _string_end(text: str, start: int, path: str) -> int:
    """The index past the TOML string opening at ``text[start]``."""
    quote = text[start]
    if text.startswith(quote * 3, start):
        index = start + 3
        while not text.startswith(quote * 3, index):
            if index >= len(text):
                raise Unreadable(f'{path} is not TOML: a multi-line string is left open')
            index += 2 if quote == '"' and text[index] == '\\' else 1
        end = index + 3
        # One or two quotes may close the string's body just inside its delimiter.
        while end < index + 5 and text.startswith(quote, end):
            end += 1
        return end
    index = start + 1
    while index < len(text) and text[index] != '\n':
        if text[index] == quote:
            return index + 1
        index += 2 if quote == '"' and text[index] == '\\' else 1
    raise Unreadable(f'{path} is not TOML: a string runs past its line')


def _statements(text: str, path: str) -> list[str]:
    """Each top-level statement of ``text``, a table header or a ``key = value``, without its comments."""
    found: list[str] = []
    current: list[str] = []
    depth = index = 0
    while index < len(text):
        char = text[index]
        if char in '"\'':
            end = _string_end(text, index, path)
            current.append(text[index:end])
            index = end
            continue
        if char == '#':
            newline = text.find('\n', index)
            index = len(text) if newline < 0 else newline
            continue
        if char == '\n' and not depth:
            found.append(''.join(current).strip())
            current = []
        else:
            depth += (char in '[{') - (char in ']}')
            if depth < 0:
                raise Unreadable(f'{path} is not TOML: a {char!r} closes nothing')
            current.append(char)
        index += 1
    if depth:
        raise Unreadable(f'{path} is not TOML: a bracket is left open')
    found.append(''.join(current).strip())
    return [statement for statement in found if statement]


def _basic(body: str, path: str) -> str:
    """``body``, the inside of a basic string, its escapes read."""
    found: list[str] = []
    index = 0
    while index < len(body):
        if body[index] != '\\':
            found.append(body[index])
            index += 1
            continue
        code = body[index + 1:index + 2]
        width = {'u': 4, 'U': 8}.get(code, 0)
        digits = body[index + 2:index + 2 + width]
        if code in ESCAPES:
            found.append(ESCAPES[code])
        elif width and len(digits) == width and all(digit in '0123456789abcdefABCDEF' for digit in digits):
            found.append(chr(int(digits, 16)))
        else:
            raise Unreadable(f'{path} is not TOML: {body[index:index + 2]!r} is no escape')
        index += 2 + width
    return ''.join(found)


def _split(text: str, separator: str, path: str) -> list[str]:
    """``text``, a statement, split at each ``separator`` outside a string."""
    parts: list[str] = []
    start = index = 0
    while index < len(text):
        if text[index] in '"\'':
            index = _string_end(text, index, path)
            continue
        if text[index] == separator:
            parts.append(text[start:index])
            start = index + 1
        index += 1
    return parts + [text[start:]]


def _key(text: str, path: str) -> tuple[str, ...]:
    """The parts of ``text``, a TOML key, bare, quoted or dotted."""
    found: list[str] = []
    for part in (piece.strip() for piece in _split(text, '.', path)):
        if BARE_KEY.fullmatch(part):
            found.append(part)
        elif len(part) > 1 and part[0] == part[-1] == '"':
            found.append(_basic(part[1:-1], path))
        elif len(part) > 1 and part[0] == part[-1] == "'":
            found.append(part[1:-1])
        else:
            raise Unreadable(f'{path} is not TOML: {text.strip()!r} is no key')
    return tuple(found)


def _string(value: str, path: str) -> Optional[str]:
    """``value``, a TOML value, where it is a one-line string; :data:`None` where it is no string."""
    if value.startswith(('"""', "'''")):
        raise Unreadable(f'requires-python in {path} is a multi-line string, which this reader does not read')
    if value[:1] in ('"', "'") and value[-1:] == value[:1] and _string_end(value, 0, path) == len(value):
        return _basic(value[1:-1], path) if value[0] == '"' else value[1:-1]
    if NOT_A_STRING.fullmatch(value):
        return None
    raise Unreadable(f'{path} is not TOML: requires-python = {value!r}')


def requires_python(text: str, path: str = PYPROJECT) -> Optional[str]:
    """``[project] requires-python`` of ``text``, read from ``path``, or :data:`None` where it has none."""
    table: Optional[tuple[str, ...]] = ()
    found: list[Optional[str]] = []
    for statement in _statements(text, path):
        if statement.startswith('['):
            array = statement.startswith('[[')
            if not statement.endswith(']]' if array else ']'):
                raise Unreadable(f'{path} is not TOML: {statement!r} is no table header')
            # An array of tables holds no `[project]` key.
            table = None if array else _key(statement[1:-1], path)
            continue
        parts = _split(statement, '=', path)
        if len(parts) < 2:
            raise Unreadable(f'{path} is not TOML: {statement!r} is neither a table header nor a key')
        if table is None:
            continue
        key, value = table + _key(parts[0], path), '='.join(parts[1:]).strip()
        if key == ('project',) and value.startswith('{'):
            raise Unreadable(f'{path} holds [project] as an inline table, which this reader does not read')
        if key == ('project', 'requires-python'):
            if found:
                raise Unreadable(f'{path} is not TOML: requires-python is defined twice')
            found.append(_string(value, path))
    spec = found[0] if found else None
    return (spec.strip() or None) if spec is not None else None


def running_version() -> str:
    """The running interpreter's ``major.minor.micro``, as pip compares it against ``requires-python``."""
    return '.'.join(map(str, sys.version_info[:3]))


def _padded(release: tuple[int, ...], size: int) -> tuple[int, ...]:
    """``release`` cut or zero-padded to ``size`` parts, as PEP 440 compares releases."""
    return (release + (0,) * size)[:size]


def _holds(operator: str, wanted: tuple[int, ...], star: bool, release: tuple[int, ...]) -> bool:
    """Whether the final release ``release`` satisfies the clause ``<operator><wanted>``, ``.*`` if ``star``."""
    if star:
        return (_padded(release, len(wanted)) == wanted) is (operator == '==')
    size = max(len(wanted), len(release))
    left, right = _padded(release, size), _padded(wanted, size)
    if operator == '~=':
        return left >= right and _padded(release, len(wanted) - 1) == wanted[:-1]
    return {'==': left == right, '!=': left != right, '<=': left <= right, '>=': left >= right, '<': left < right,
            '>': left > right}[operator]


def below_floor(spec: Optional[str], version: str) -> bool:
    """Whether ``version`` fails ``spec``, a ``requires-python`` specifier; never where ``spec`` is :data:`None`."""
    if spec is None:
        return False
    clauses: list[tuple[str, tuple[int, ...], bool]] = []
    for text in (clause.strip() for clause in spec.split(',')):
        match = CLAUSE.fullmatch(text) if text else None
        if text and (match is None or (match['star'] and match['operator'] not in ('==', '!='))
                     or (match['operator'] == '~=' and '.' not in match['release'])):
            raise Unreadable(f'requires-python {spec!r} is not a version specifier this reader reads')
        if match is not None:
            clauses.append((match['operator'], tuple(map(int, match['release'].split('.'))), bool(match['star'])))
    # Parsed first, so an unparsable version fails open rather than reading as below the floor.
    parsed = VERSION.fullmatch(version.strip())
    if parsed is None:
        raise Unreadable(f'Python {version!r} is not a version')
    # Its release, as pip reads ``sys.version_info[:3]``: a ``3.10-dev``, ``3.10.0rc1`` or ``3.15.0b2`` leg is its
    # minor's, not below ``>=3.10``.
    release = tuple(map(int, parsed['release'].split('.')))[:3]
    return not all(_holds(operator, wanted, star, release) for operator, wanted, star in clauses)


def main(argv: Optional[list[str]] = None) -> int:
    """Set ``below`` for this leg, and say so where it is below the floor; the exit status."""
    parser = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    parser.add_argument('--pyproject', default=PYPROJECT, metavar='PATH',
                        help=f'the file requires-python is read from (default: {PYPROJECT})')
    parser.add_argument('--python-version', metavar='VERSION',
                        help="the leg's Python, where the install creates its interpreter (default: this one's)")
    args = parser.parse_args(argv)

    leg = os.environ['LEG']
    version = args.python_version or running_version()
    try:
        try:
            with open(args.pyproject, encoding='utf-8') as file:
                text = file.read()
        except (OSError, UnicodeError) as error:
            raise Unreadable(f'{args.pyproject} could not be read: {error}') from error
        spec = requires_python(text, args.pyproject)
        below = below_floor(spec, version)
    except Unreadable as error:
        # Fail open: the install runs as it did before this step.
        _actions.set_output('below', 'false')
        _actions.annotate('warning', f'{error}; the install runs as if the tree had no floor (#225).',
                          title=leg + UNREAD_TITLE)
        return 0
    _actions.set_output('below', 'true' if below else 'false')
    if not below:
        print(f'{leg}: Python {version} meets requires-python {spec!r}.' if spec else
              f'{leg}: the tree declares no requires-python.')
        return 0
    _actions.annotate('notice', f'Python {version} is below requires-python "{spec}" in the checked-out '
                                f'{PYPROJECT}, so the leg skips its install and its tests (#225).', title=leg + TITLE)
    _actions.summary(f'- {leg}: install and tests skipped, as Python {version} is below requires-python '
                     f'`{spec}` (#225).', required=False)
    return 0


if __name__ == '__main__':
    sys.exit(main())
