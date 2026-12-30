"""Attach files to an existing GitHub Release, leaving those it already has alone (#138).

The step "Upload package to GitHub Release" of the ``pypi`` and ``conda`` jobs of
:file:`.github/workflows/create-release.yml` runs, from the checkout's root::

    python3 util/release_upload.py

with ``GH_TOKEN``, ``LOREM_RELEASE_TAG``, the release's tag, and
``LOREM_ASSETS``, one pattern per line, in the environment: ``dist/*`` in
``pypi``, the downloaded package's path in ``conda``. It reads the release's
assets with ``gh release view``, then, for each file each pattern names:

* a name the release holds in state ``uploaded`` is left alone, with a
  ``::notice``, since a rebuild is not byte-identical to it;
* a name it holds in any other state, an upload that failed partway, gets a
  ``::warning`` and is uploaded with ``--clobber``, which replaces it;
* any other name is uploaded, and ``<name> -> <tag>`` printed.

Only ``gh release view`` and ``gh release upload`` run. Neither updates the
release, which would re-check its target against GitHub's workflow-file rule,
and a missing release fails the view before any upload, where an action would
create one at the default branch.

Each line's words, split on white space, expand as an unquoted shell ``$pattern``
does: a word holding ``*``, ``?`` or ``[`` stands for the files it matches,
sorted, or for itself where it matches none, and a word that is not then a file
gets an ``::error`` and exits 1. A failing ``gh`` ends the script with its
status. Standard library only, on ``python3``: the image's in ``conda``, and in
``pypi`` setup-python's ``latest``.

"""

from __future__ import annotations

import argparse
import glob
import os
# gh, with a fixed argument list and no shell.
import subprocess  # nosec: B404
import sys

try:  # run as `python util/release_upload.py`, with util/ first on sys.path
    import _actions
except ImportError:  # imported as util.release_upload, or loaded by path
    from util import _actions

__all__ = ['ASSETS_JQ', 'exit_status', 'gh', 'states', 'expand', 'main']

#: The ``--jq`` reading each asset's name and state, a tab apart.
ASSETS_JQ = '.assets[] | [.name, .state] | @tsv'


def exit_status(code: int) -> int:
    """``code`` as the shell reports it: a signal ``N`` as ``128 + N``."""
    return code if code >= 0 else 128 - code


def gh(*args: str, capture: bool = False) -> tuple[int, str]:
    """Run ``gh args``: its status as the shell reports it, and with ``capture`` its output.

    The output loses its trailing newlines. A ``gh`` missing from ``PATH`` is
    status 127.

    """
    sys.stdout.flush()
    try:
        result = subprocess.run(['gh', *args], stdout=subprocess.PIPE if capture else None,  # nosec: B603 B607
                                check=False)
    except FileNotFoundError:
        print('gh: command not found', file=sys.stderr, flush=True)
        return 127, ''
    output = result.stdout.decode('utf-8', 'surrogateescape').rstrip('\n') if capture else ''
    return exit_status(result.returncode), output


def states(published: str) -> dict[str, str]:
    """``{name: state}`` of ``published``, the view's lines; a name listed twice keeps its last state."""
    found: dict[str, str] = {}
    for line in published.split('\n'):
        name, _, state = line.partition('\t')
        if name:
            found[name] = state
    return found


def expand(pattern: str) -> list[str]:
    """The files one line of ``$LOREM_ASSETS`` names, as an unquoted shell ``$pattern`` gives them."""
    files: list[str] = []
    for word in pattern.split():
        matches = sorted(glob.glob(word)) if glob.has_magic(word) else []
        files.extend(matches or [word])
    return files


def main(argv: list[str] | None = None) -> int:
    """Upload what the release lacks of ``$LOREM_ASSETS``; the exit status."""
    argparse.ArgumentParser(description=__doc__.split('\n', 1)[0]).parse_args(argv)
    tag = os.environ['LOREM_RELEASE_TAG']
    repository = os.environ['GITHUB_REPOSITORY']
    status, published = gh('release', 'view', tag, '--repo', repository, '--json', 'assets', '--jq', ASSETS_JQ,
                           capture=True)
    if status:
        return status
    found = states(published)
    for pattern in os.environ['LOREM_ASSETS'].split('\n'):
        for file in expand(pattern):
            if not os.path.isfile(file):
                _actions.annotate('error', f"'{pattern}' matches no file, so {tag} would go without it.",
                                  title='Nothing to upload', escape=False)
                return 1
            name = os.path.basename(file)
            state = found.get(name, '')
            if state == 'uploaded':
                _actions.annotate('notice', "Left as published: this run's rebuild is not byte-identical to it.",
                                  title=f'{name} already on {tag}', escape=False)
                continue
            if state:
                _actions.annotate('warning', f"{tag} holds it in state '{state}', not 'uploaded', so this file "
                                             'replaces it.', title=f'{name} uploaded again', escape=False)
            status, _ = gh('release', 'upload', tag, file, '--repo', repository, *(('--clobber',) if state else ()))
            if status:
                return status
            print(f'{name} -> {tag}', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
