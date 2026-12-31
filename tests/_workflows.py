# -*- coding: utf-8 -*-
"""The workflow files under :file:`.github/workflows`, parsed once per process (#182).

The tests that pin workflow structure read the same files over and over.
:func:`load` parses a file's text once and hands every caller its own deep copy,
so a test may edit what it gets without the next caller seeing the edit.

* **The cache is keyed on the text**, which is read again on every call. A test
  that writes a doctored copy of a workflow gets that text parsed.
* **The C loader is used where PyYAML was built with libyaml**, and the
  pure-Python :class:`yaml.SafeLoader` otherwise.
* **The top-level** ``on:`` **key is spelt** ``'on'``. YAML 1.1, which PyYAML
  implements, reads a plain ``on`` as the boolean :data:`True`, where GitHub reads
  the trigger key.
* **Without PyYAML**, which ``project-tests`` and ``gate`` install (#166),
  :func:`load`, :func:`loads`, :func:`job` and :func:`steps` raise
  :exc:`unittest.SkipTest`, so a test that needs one skips. The other helpers read
  text or a parsed workflow and need no PyYAML. A test importing PyYAML itself gates
  on :data:`HAS_YAML` instead.
* **An action is pinned to a commit**, written ``uses: owner/repo@<sha> # vX.Y.Z``.
  A parsed ``uses`` holds only ``owner/repo@<sha>``, since YAML drops the comment,
  so :func:`pinned` checks the reference and :func:`versions` reads the comment
  from the raw text.
* **A secret or the run's token is read by name, by index or whole**, in any key
  of a job or of the workflow, which each job inherits. :func:`job_reads` names
  what a job reads, and :func:`secret_readers` where a workflow reads a secret.
* **An** ``if:`` **is read in a subset of Actions' expressions**, function calls
  included: :func:`parse_condition` reads it and :func:`evaluate_condition`
  evaluates it. Anything outside the subset raises :exc:`UnsupportedExpression`
  rather than reading as true or false.
* **For** ``LATEST`` **modules.** It is written for ``latest``, so only a ``LATEST``
  test module imports it; an ``ALL`` one reads the workflows through
  :mod:`tests._workflow_files` (#172).

"""

from __future__ import annotations

import copy
import functools
import importlib.util
import json
import pathlib
import re
import unittest
from typing import TYPE_CHECKING

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None  # type: ignore[assignment]

try:
    from yaml import CSafeLoader as Loader
except ImportError:  # pragma: no cover - no PyYAML, or one built without libyaml
    Loader = None if yaml is None else yaml.SafeLoader

if TYPE_CHECKING:
    import os
    from collections.abc import Iterator
    from typing import Any

    PathLike = str | os.PathLike[str]

__all__ = ['ROOT', 'WORKFLOWS', 'HAS_YAML', 'NO_YAML', 'PINNED', 'READ', 'FORMS', 'load', 'loads', 'job', 'steps',
           'pinned', 'versions', 'reads', 'job_reads', 'secret_readers', 'UnsupportedExpression', 'NULL', 'STATUS',
           'parse_condition', 'evaluate_condition']

#: The repository root.
ROOT = pathlib.Path(__file__).resolve().parents[1]
#: Directory holding the workflow files. A relative name given to :func:`load` is
#: read from here; an absolute path is read as it stands.
WORKFLOWS = ROOT / '.github' / 'workflows'
#: Whether PyYAML is installed, as a ``skipUnless`` gate; ``project-tests`` and ``gate`` install it (#166).
HAS_YAML = importlib.util.find_spec('yaml') is not None
#: Why a helper skips its caller where PyYAML is missing.
NO_YAML = 'PyYAML, which the project-tests and gate jobs install, is not installed'
#: How many distinct texts :func:`_parse` keeps: the workflow files and the
#: copies a test doctors.
CACHE_SIZE = 128
#: A ``uses:`` line pinned to a commit with its version comment, read from the raw
#: text: the action (``owner/repo`` and any sub-path), the 40-hex commit and the
#: version the comment names.
PINNED = re.compile(r'(?m)^\s*(?:- )?uses: (?P<action>[\w.-]+/[\w.-]+(?:/[^@\s]+)?)'
                    r'@(?P<sha>[0-9a-f]{40}) # (?P<version>v\d[\w.-]*)\s*$')
#: A read of a secret or of the run's token: ``secrets`` by name, by index or whole,
#: as ``secrets.X``, ``secrets['X']``, ``toJSON(secrets)`` or a job's ``secrets:``,
#: the token by name or by index, and ``github`` whole, as ``toJSON(github)``,
#: ``github.*``, by a key that is no literal, which may be the token, or bare
#: anywhere in a ``${{ }}`` expression but its strings, as ``${{ github || '' }}``,
#: since ``||`` and ``&&`` return an operand. In any case, as the runner looks up a
#: context and its keys.
READ = re.compile(r"(?i:(?P<secrets>\bsecrets\b)(?:\s*\.\s*(?P<name>\w+)|\s*\[\s*'(?P<index>\w+)'\s*\])?|"
                  r'(?P<token>\bgithub\W+token\b)|[(,]\s*github\s*[,)]|'
                  r"\$\{\{(?=(?:[^'}]|\}(?!\})|'[^']*')*?(?<![\w.-])github(?![\w-])(?!\s*[.\[]))|"
                  r"\bgithub\s*\.\s*\*|\bgithub\s*\[(?!\s*'[^']*'\s*\]))")
#: Each form of :data:`READ`, as a positive control feeds it to a scan: where it goes,
#: ``workflow``, ``job`` or ``step`` for that key's ``env:``, its value, and what
#: :func:`reads` names it.
FORMS = (
    ('workflow', '${{ secrets.LEAKED }}', 'secrets.LEAKED'),
    ('job', '${{ secrets.LEAKED }}', 'secrets.LEAKED'),
    ('step', "${{ secrets['LEAKED'] }}", 'secrets.LEAKED'),
    ('step', '${{ SECRETS.leaked }}', 'secrets.LEAKED'),
    ('step', '${{ toJSON(secrets) }}', 'secrets'),
    ('step', '${{ toJSON(SECRETS) }}', 'secrets'),
    ('step', '${{ secrets[matrix.key] }}', 'secrets'),
    ('step', "${{ github['token'] }}", 'github.token'),
    ('step', '${{ GITHUB.TOKEN }}', 'github.token'),
    ('step', '${{ toJSON(github) }}', 'github'),
    ('step', '${{ github[matrix.key] }}', 'github'),
    ('step', '${{ join(github.*) }}', 'github'),
    ('step', '${{ toJSON(false || github) }}', 'github'),
    ('step', '${{ toJSON(true && github) }}', 'github'),
    ('step', '${{ toJSON(github || false) }}', 'github'),
    ('step', "${{ github || '' }}", 'github'),
    ('step', "${{ '' || github }}", 'github'),
)


@functools.lru_cache(maxsize=CACHE_SIZE)
def _parse(text: str) -> Any:
    """``text`` parsed, with the top-level ``on`` key restored; shared, so never handed out."""
    document = yaml.load(text, Loader=Loader)  # nosec B506 - Loader is a safe loader
    if isinstance(document, dict):
        document = {('on' if key is True else key): value for key, value in document.items()}
    return document


def loads(text: str) -> Any:
    """``text``, a workflow's contents, parsed: a fresh copy the caller may change."""
    if yaml is None:  # pragma: no cover
        raise unittest.SkipTest(NO_YAML)
    return copy.deepcopy(_parse(text))


def load(path: PathLike) -> Any:
    """The workflow at ``path``, a name under :data:`WORKFLOWS` or an absolute path, parsed.

    The file is read on every call and parsed only when its text is new to this
    process. The result is the caller's own copy.

    """
    if yaml is None:  # pragma: no cover
        raise unittest.SkipTest(NO_YAML)
    return loads((WORKFLOWS / path).read_text(encoding='utf-8'))


def job(path: PathLike, job_id: str) -> dict[str, Any]:
    """Job ``job_id`` of the workflow at ``path``, as :func:`load` reads it."""
    return load(path)['jobs'][job_id]


def steps(path: PathLike, job_id: str) -> list[dict[str, Any]]:
    """The ``steps`` of job ``job_id`` of the workflow at ``path``, as :func:`load` reads it."""
    return job(path, job_id)['steps']


def pinned(uses: object, action: str) -> bool:
    """Whether ``uses``, a parsed step's ``uses``, is ``action`` pinned to a full commit sha."""
    return re.fullmatch(rf'{re.escape(action)}@[0-9a-f]{{40}}', str(uses)) is not None


def versions(path: PathLike, action: str) -> list[str]:
    """The version comment on each line of the workflow at ``path`` pinning ``action``, in order."""
    text = (WORKFLOWS / path).read_text(encoding='utf-8')
    return [match['version'] for match in PINNED.finditer(text) if match['action'] == action]


def _strings(value: object) -> Iterator[str]:
    """Each string of ``value``, a parsed workflow or a part of one: each key and each value, at any depth.

    An ``if:`` holding no ``${{`` comes wrapped in ``${{ }}``, as GitHub evaluates a
    job's or a step's ``if:`` as an expression without one, so :data:`READ` reads
    ``if: github || false`` as it reads ``${{ github || false }}``.
    """
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _strings(key)
            if key == 'if' and isinstance(item, str) and '${{' not in item:
                item = '${{ ' + item + ' }}'
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def reads(value: object) -> set[str]:
    """Each :data:`READ` in ``value``, a parsed workflow or a part of one.

    A secret read by name or by index is ``secrets.<NAME>``, upper-cased as GitHub
    stores a secret's name, and the token ``github.token``; a context read whole is
    its name alone, ``secrets`` or ``github``.
    """
    found: set[str] = set()
    for text in _strings(value):
        for match in READ.finditer(text):
            if match['secrets']:
                name = match['name'] or match['index']
                found.add(f'secrets.{name.upper()}' if name else 'secrets')
            else:
                found.add('github.token' if match['token'] else 'github')
    return found


def job_reads(spec: dict[str, Any], job_id: str) -> set[str]:
    """What job ``job_id`` of ``spec``, a parsed workflow, :func:`reads`, the workflow's own keys included."""
    return reads({key: value for key, value in spec.items() if key != 'jobs'}) | reads(spec['jobs'][job_id])


def secret_readers(spec: dict[str, Any]) -> list[str]:
    """Where ``spec``, a parsed workflow, :func:`reads` a secret, in order.

    ``workflow`` for its own keys, a job's id for its keys other than its steps,
    and ``<job>: <step>`` for a step, by its name or the action it uses.
    """
    places = [('workflow', {key: value for key, value in spec.items() if key != 'jobs'})]
    for job_id, job in spec['jobs'].items():
        places.append((job_id, {key: value for key, value in job.items() if key != 'steps'}))
        places += [(f"{job_id}: {step.get('name') or step.get('uses')}", step) for step in job.get('steps') or []]
    return [place for place, value in places if any(name.partition('.')[0] == 'secrets' for name in reads(value))]


class UnsupportedExpression(Exception):
    """An expression outside the subset :func:`parse_condition` reads: a condition left unread is one left unchecked,
    so it raises rather than reading as either answer."""


class _Null:
    """Actions' ``null``, which an unset context property reads as, told apart from :data:`None`."""

    __slots__ = ()

    def __repr__(self) -> str:
        return 'null'


#: Actions' ``null``, compared by identity.
NULL = _Null()
#: The key of a context holding the status functions' answers, as ``{'cancelled': False, ...}``, which no path can
#: name.
STATUS = 'status()'
#: A token of an expression: whitespace, an operator, a string, a non-negative integer or a name, a dotted path whole.
_TOKEN = re.compile(r"(?P<space>\s+)|(?P<op>&&|\|\||==|!=|\(|\)|,|!)|(?P<string>'(?:[^']|'')*')|(?P<number>\d+)"
                    r'|(?P<name>[A-Za-z_][A-Za-z0-9_.-]*)')
#: Each function read, lower-cased as Actions matches it, with its argument count; ``case`` takes any odd count
#: from three.
_FUNCTIONS = {'always': 0, 'cancelled': 0, 'success': 0, 'failure': 0, 'startswith': 2, 'contains': 2,
              'fromjson': 1, 'case': 3}


class _Parser:
    """A recursive-descent reader of an expression's tokens into a tuple tree, binding ``!`` tightest, then ``==``
    and ``!=``, ``&&`` and ``||``, Actions' own order."""

    def __init__(self, tokens: list[tuple[str, str]]) -> None:
        self.tokens = tokens
        self.index = 0

    def accept(self, text: str) -> bool:
        if self.index < len(self.tokens) and self.tokens[self.index][1] == text:
            self.index += 1
            return True
        return False

    def expect(self, text: str) -> None:
        if not self.accept(text):
            raise UnsupportedExpression(f'expected {text!r} at token {self.index} of {self.tokens!r}')

    def disjunction(self) -> tuple[Any, ...]:
        node = self.conjunction()
        while self.accept('||'):
            node = ('or', node, self.conjunction())
        return node

    def conjunction(self) -> tuple[Any, ...]:
        node = self.comparison()
        while self.accept('&&'):
            node = ('and', node, self.comparison())
        return node

    def comparison(self) -> tuple[Any, ...]:
        node = self.unary()
        for operator, kind in (('==', 'eq'), ('!=', 'ne')):
            if self.accept(operator):
                return kind, node, self.unary()
        return node

    def unary(self) -> tuple[Any, ...]:
        if self.accept('!'):
            return 'not', self.unary()
        if self.index == len(self.tokens):
            raise UnsupportedExpression('the expression ends where a term was expected')
        kind, text = self.tokens[self.index]
        self.index += 1
        if kind == 'op' and text == '(':
            node = self.disjunction()
            self.expect(')')
            return node
        if kind == 'string':
            return 'lit', text[1:-1].replace("''", "'")
        if kind == 'number':
            return 'lit', int(text)
        if kind != 'name':
            raise UnsupportedExpression(f'unexpected {text!r} where a term was expected')
        name = text.casefold()
        if name in ('true', 'false', 'null'):
            return 'lit', NULL if name == 'null' else name == 'true'
        if not self.accept('('):
            return 'path', text
        arguments = []
        if not self.accept(')'):
            arguments.append(self.disjunction())
            while self.accept(','):
                arguments.append(self.disjunction())
            self.expect(')')
        count = len(arguments)
        if name not in _FUNCTIONS or (count < 3 or count % 2 == 0 if name == 'case' else count != _FUNCTIONS[name]):
            raise UnsupportedExpression(f'{text}() with {count} argument(s) is outside the subset')
        return 'call', name, arguments


def parse_condition(condition: str) -> tuple[Any, ...]:
    """``condition``, an ``if:`` value, as a tree :func:`evaluate_condition` walks, its one ``${{ }}`` stripped where
    it has one; :exc:`UnsupportedExpression` outside the subset, a template of several included."""
    body = condition.strip()
    if body.startswith('${{') and body.endswith('}}'):
        body = body[3:-2]
    if '${{' in body or '}}' in body:
        raise UnsupportedExpression(f'{condition!r} is not one whole expression')
    tokens: list[tuple[str, str]] = []
    pos = 0
    while pos < len(body):
        match = _TOKEN.match(body, pos)
        if match is None:
            raise UnsupportedExpression(f'cannot read {body[pos:]!r} in {condition!r}')
        if match.lastgroup != 'space':
            tokens.append((match.lastgroup or '', match.group()))
        pos = match.end()
    parser = _Parser(tokens)
    node = parser.disjunction()
    if parser.index != len(tokens):
        raise UnsupportedExpression(f'{tokens[parser.index][1]!r} is left over in {condition!r}')
    return node


def _truthy(value: object) -> bool:
    """Actions' truthiness: ``false``, ``''``, ``0`` and ``null`` are false, an array or an object true."""
    if value is NULL or isinstance(value, bool):
        return value is True
    if isinstance(value, (str, int, float)):
        return value not in ('', 0)
    return True


def _as_string(value: object) -> str:
    if value is NULL:
        return ''
    return str(value).lower() if isinstance(value, bool) else str(value)


def _as_number(value: object) -> float:
    """``value`` as a number, as a comparison casts it: a string that is none, an array and an object are NaN."""
    if value is NULL or isinstance(value, bool):
        return float(value is True)
    if isinstance(value, str):
        try:
            return float(value.strip() or 0)
        except ValueError:
            return float('nan')
    return float(value) if isinstance(value, (int, float)) else float('nan')


def _equal(left: object, right: object) -> bool:
    """``left == right`` as Actions compares: strings without case, other types mixed as numbers."""
    if isinstance(left, str) and isinstance(right, str):
        return left.casefold() == right.casefold()
    if isinstance(left, bool) and isinstance(right, bool) or left is NULL and right is NULL:
        return left is right
    return _as_number(left) == _as_number(right)


def _lookup(path: str, context: dict[str, Any]) -> object:
    """The value at ``path`` in ``context``, :data:`NULL` where unset; a root ``context`` lacks raises."""
    parts = path.split('.')
    if parts[0] not in context:
        raise UnsupportedExpression(f'{path} reads the context {parts[0]}, which is not modelled')
    node: object = context
    for part in parts:
        if not isinstance(node, dict) or part not in node:
            return NULL
        node = node[part]
    return node


def _evaluate(node: tuple[Any, ...], context: dict[str, Any]) -> object:
    """The value of ``node``, not its truthiness: ``&&``, ``||`` and ``case`` return an operand, reading no other."""
    kind = node[0]
    if kind == 'lit':
        return node[1]
    if kind == 'path':
        return _lookup(node[1], context)
    if kind == 'not':
        return not _truthy(_evaluate(node[1], context))
    if kind in ('and', 'or'):
        left = _evaluate(node[1], context)
        return _evaluate(node[2], context) if _truthy(left) is (kind == 'and') else left
    if kind in ('eq', 'ne'):
        return _equal(_evaluate(node[1], context), _evaluate(node[2], context)) is (kind == 'eq')
    name, arguments = node[1], node[2]
    if name == 'case':
        for predicate, value in zip(arguments[:-1:2], arguments[1::2]):
            if _truthy(_evaluate(predicate, context)):
                return _evaluate(value, context)
        return _evaluate(arguments[-1], context)
    if name == 'always':
        return True
    if name in ('cancelled', 'success', 'failure'):
        status = context.get(STATUS) or {}
        if name not in status:
            raise UnsupportedExpression(f'the context holds no answer for {name}()')
        return bool(status[name])
    values = [_evaluate(argument, context) for argument in arguments]
    if name == 'fromjson':
        return json.loads(_as_string(values[0]))
    if name == 'startswith':
        return _as_string(values[0]).casefold().startswith(_as_string(values[1]).casefold())
    haystack, needle = values
    if isinstance(haystack, list):
        return any(_equal(item, needle) for item in haystack)
    return _as_string(needle).casefold() in _as_string(haystack).casefold()


def evaluate_condition(condition: str, context: dict[str, Any]) -> bool:
    """Whether ``condition``, an ``if:`` value, holds in ``context``: each context by its root, and the status
    functions' answers under :data:`STATUS`. ``fromJSON`` of a value that is no JSON raises :exc:`ValueError`."""
    return _truthy(_evaluate(parse_condition(condition), context))
