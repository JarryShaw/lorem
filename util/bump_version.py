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

``--print-version`` prints the current version and writes nothing. Standard
library and :mod:`packaging` only, in Python 3.5 syntax, so the tests can load it
on every leg.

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


def read_version(text):
    """Return the string the last module-level ``__version__`` assignment in ``text`` holds."""
    values = [node.value for node in ast.parse(text).body if isinstance(node, ast.Assign)
              and any(isinstance(target, ast.Name) and target.id == '__version__' for target in node.targets)]
    if not values:
        raise RuntimeError('cannot find version: no module-level __version__ assignment')
    version = ast.literal_eval(values[-1])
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
    released = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    planned = {args.init: rewrite(init, (('__version__', "__version__ = '{}'".format(new_ver)),))}
    if read_version(planned[args.init]) != new_ver:
        raise RuntimeError('refusing to bump {} to {}: it would not read back'.format(args.init, new_ver))
    if os.path.isfile(args.citation):
        with open(args.citation, 'r', encoding='utf-8', newline='') as file:
            planned[args.citation] = rewrite(file.read(), (('version:', 'version: {}'.format(new_ver)),
                                                           ('date-released:', "date-released: '{}'".format(released))))
        if '\nversion: {}'.format(new_ver) not in planned[args.citation]:
            raise RuntimeError('refusing to bump: {} has no top-level version field'.format(args.citation))
    else:
        print('{} is absent, so no citation metadata was moved'.format(args.citation), file=sys.stderr)

    for path, text in planned.items():
        with open(path, 'w', encoding='utf-8', newline='') as file:
            file.write(text)
    print(new_ver)
    return 0


if __name__ == '__main__':
    sys.exit(main())
