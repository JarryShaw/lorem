# -*- coding: utf-8 -*-
"""Bump ``lorem.__version__``, and the citation metadata that moves with it.

The version is read from :data:`INIT` through :mod:`ast`, never by importing
:mod:`lorem`, which answers for whichever copy is installed. The next version
follows :pep:`440`: a ``devN``, pre-release or ``postN`` counter goes up by one,
and a final release gains ``.post1``. The ``__version__`` line is rewritten with
its line ending, and the ``version`` and ``date-released`` fields of
:data:`CITATION` move to the new version and today's UTC date. A rewrite that
would not read back as the new version, or a citation file with no top-level
``version`` field, is refused before anything is written.

The citation rewrite is line-oriented rather than a YAML round trip, which would
reorder keys, normalise quoting and drop the comment header. Each field keeps its
quoting; an inline comment after either value is lost.

``--print-version`` prints the current version and writes nothing. Standard
library and :mod:`packaging` only; the tests that drive it need packaging, which
Unit Tests' ``project-tests`` and ``gate`` jobs install.

"""
import argparse
import ast
import datetime
import os
import sys

from packaging.version import Version

#: Repository root, from this file rather than the working directory.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: The module carrying ``__version__``.
INIT = os.path.join(ROOT, 'lorem', '__init__.py')

#: Citation metadata, in Citation File Format 1.2.0.
CITATION = os.path.join(ROOT, 'CITATION.cff')

#: Top-level citation key naming the version. Matched at column zero, so neither
#: an indented key nor ``cff-version`` matches it.
VERSION_KEY = 'version:'

#: Top-level citation key naming the release date, optional in the format.
RELEASED_KEY = 'date-released:'


class CitationFieldError(RuntimeError):
    """The citation file has no top-level ``version`` field."""


def read_version(text):
    """Return the string the last module-level ``__version__`` assignment in ``text`` holds."""
    values = [node.value for node in ast.parse(text).body if isinstance(node, ast.Assign)
              and any(isinstance(target, ast.Name) and target.id == '__version__' for target in node.targets)]
    if not values:
        raise RuntimeError('cannot find version: no module-level __version__ assignment')
    try:
        version = ast.literal_eval(values[-1])
    except ValueError:      # a name or a call, which no literal is
        version = None
    if not isinstance(version, str):
        raise RuntimeError('cannot find version: __version__ is not a string literal')
    return version


def bump(version):
    """Return the version after ``version`` under :pep:`440`."""
    ver = Version(version)
    base = ver.base_version
    if ver.dev is not None:
        pre = '' if ver.pre is None else '{}{}'.format(*ver.pre)
        post = '' if ver.post is None else '.post{}'.format(ver.post)
        return '{}{}{}.dev{}'.format(base, pre, post, ver.dev + 1)
    if ver.pre is not None:
        return '{}{}{}'.format(base, ver.pre[0], ver.pre[1] + 1)
    if ver.post is not None:
        return '{}.post{}'.format(base, ver.post + 1)
    return base + '.post1'


def rewrite(text, fields):
    """Return ``text`` with each line starting with a key of ``fields`` replaced by its value, line ending kept."""
    lines = []
    for line in text.splitlines(True):
        body = line.rstrip('\r\n')
        for key, value in fields:
            if body.startswith(key):
                line = value + line[len(body):]
                break
        lines.append(line)
    return ''.join(lines)


def _restyle(key, body, value):
    """Return ``key`` with ``value``, in the quoting ``body`` already gives it."""
    current = body[len(key):].strip()
    quote = ''
    if len(current) > 1 and current[0] in ('"', "'") and current[0] in current[1:]:
        quote = current[0]
    return '{} {}{}{}'.format(key, quote, value, quote)


def plan_citation(text, version, released=None, filename='<unknown>'):
    """Return citation ``text`` with its ``version`` and ``date-released`` fields moved on, each keeping its quoting.

    Every other line, and each line's ending, is kept. ``released`` defaults to
    today in UTC, and is written only where the field is already there.

    Raises:
        CitationFieldError: If ``text`` has no top-level ``version`` field;
            ``filename`` names the file in the message.

    """
    if released is None:
        released = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    found = False
    lines = []
    for line in text.splitlines(True):
        body = line.rstrip('\r\n')
        if body.startswith(VERSION_KEY):
            line = _restyle(VERSION_KEY, body, version) + line[len(body):]
            found = True
        elif body.startswith(RELEASED_KEY):
            line = _restyle(RELEASED_KEY, body, released) + line[len(body):]
        lines.append(line)
    if not found:
        raise CitationFieldError('refusing to bump: {} has no top-level version field'.format(filename))
    return ''.join(lines)


def main(argv=None):
    """Command line entry point; failures raise rather than return a code."""
    parser = argparse.ArgumentParser(prog='bump_version.py', description=__doc__.splitlines()[0])
    parser.add_argument('--init', default=INIT, help='module carrying __version__ (default: %(default)s)')
    parser.add_argument('--citation', default=CITATION, help='citation file (default: %(default)s)')
    parser.add_argument('--print-version', action='store_true', help='print the current version and exit')
    args = parser.parse_args(argv)

    with open(args.init, 'r', encoding='utf-8', newline='') as file:
        init = file.read()
    version = read_version(init)
    if args.print_version:
        print(version)
        return 0

    new_ver = bump(version)
    planned = {args.init: rewrite(init, (('__version__', "__version__ = '{}'".format(new_ver)),))}
    try:
        written = read_version(planned[args.init])
    except SyntaxError:     # a value spanning lines, which the rewrite cut
        written = None
    if written != new_ver:
        raise RuntimeError('refusing to bump {} to {}: it would not read back'.format(args.init, new_ver))
    if os.path.isfile(args.citation):
        with open(args.citation, 'r', encoding='utf-8', newline='') as file:
            text = file.read()
        if not any(line.startswith(RELEASED_KEY) for line in text.splitlines()):
            print('{} carries no {!r} field, so no release date was written'.format(args.citation, RELEASED_KEY),
                  file=sys.stderr)
        planned[args.citation] = plan_citation(text, new_ver, filename=args.citation)
    else:
        print('{} is absent, so no citation metadata was moved'.format(args.citation), file=sys.stderr)

    for path, text in planned.items():
        with open(path, 'w', encoding='utf-8', newline='') as file:
            file.write(text)
    print(new_ver)
    return 0


if __name__ == '__main__':
    sys.exit(main())
