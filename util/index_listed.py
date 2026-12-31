"""Fail where a package index does not list each of the release's files by its own name (#138).

The ``pypi`` job of :file:`.github/workflows/create-release.yml` runs, from the
checkout's root, once per index after the job's uploads::

    python3 util/index_listed.py

with ``LOREM_INDEX_URL``, the index's simple API root,
``LOREM_FILES``, the files uploaded, ``dist/*``, expanded as
:func:`release_upload.expand` expands a line, and ``ANNOTATION_LEVEL``, ``error``
or ``warning``, in the environment. It reads the project's page,
:data:`PROJECT` under the root, as :data:`ACCEPT`, and looks for each file's
name among its ``files``.

``skip-existing`` turns an upload the index refused as ``File already exists``
into a warning, and PyPI gives that refusal for a file whose bytes it holds
under another name too. So a passing upload step proves nothing, and a file the
index does not list is what this catches. A file listed passes, whoever uploaded
it, so a re-run whose files the index already has passes too. The page is read
up to :data:`ATTEMPTS` times, :data:`DELAY` seconds apart, for the index's lag; a
reply other than a ``200`` that parses lists nothing. A read's timeout holds for
each address the index resolves to in turn, so the reads and the waits share
:data:`DEADLINE`, and :func:`read` gives up on a read still running then.
A file still not listed gets an ``ANNOTATION_LEVEL`` annotation, saying whether the
last read got the page or failed, or that the deadline passed, and the script exits
1, as it does where ``LOREM_FILES`` names no file. An ``ANNOTATION_LEVEL`` other
than ``error`` or ``warning`` exits 2 before anything is read. Standard
library only.

"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import TYPE_CHECKING

try:  # run as `python util/index_listed.py`, with util/ first on sys.path
    import _actions
    import release_upload
except ImportError:  # imported as util.index_listed, or loaded by path
    from util import _actions, release_upload

if TYPE_CHECKING:
    from typing import Any

__all__ = ['LEVELS', 'PROJECT', 'ACCEPT', 'ATTEMPTS', 'DELAY', 'DEADLINE', 'fetch', 'read', 'listed', 'main']

#: The annotation levels ``ANNOTATION_LEVEL`` may hold.
LEVELS = ('error', 'warning')
#: The project's normalized name, its page under the simple API root.
PROJECT = 'python-lorem'
#: The simple API's JSON form (PEP 691).
ACCEPT = 'application/vnd.pypi.simple.v1+json'
#: How many times the page is read before a file not listed fails, and how many seconds apart.
ATTEMPTS = 6
DELAY = 10
#: How many seconds the reads and the waits between them have in all: the waits, and two reads that each
#: lose their 60 s to an address that drops packets.
DEADLINE = 180


def fetch(url: str) -> tuple[int, Any]:
    """``url``'s HTTP status and its body parsed as JSON; ``(0, None)`` where it could not be read.

    ``Cache-Control: max-age=0`` asks the index's CDN for a fresh page, as pip
    asks for one.

    """
    request = urllib.request.Request(url, headers={'Accept': ACCEPT, 'Cache-Control': 'max-age=0'})
    try:
        with urllib.request.urlopen(request, timeout=60) as reply:  # nosec: B310 - a fixed https URL
            return reply.status, json.load(reply)
    except urllib.error.HTTPError as error:
        error.close()  # it carries the refused reply, whose connection stays open until closed
        return error.code, None
    except (OSError, ValueError, http.client.HTTPException):  # IncompleteRead and BadStatusLine are no OSError
        return 0, None


def read(url: str, seconds: float) -> tuple[int, Any]:
    """:func:`fetch`'s answer for ``url``; ``(0, None)`` where it has none within ``seconds``.

    The read runs in a daemon thread, so one still stalled then, in the lookup
    or on each address in turn, is left to end with the script.

    """
    answer: list[tuple[int, Any]] = []
    thread = threading.Thread(target=lambda: answer.append(fetch(url)), daemon=True)
    thread.start()
    thread.join(seconds)
    return answer[0] if answer else (0, None)


def listed(reply: Any) -> set[str]:
    """Each ``filename`` of ``reply``'s ``files``, the parsed page; none where it has no such list."""
    files = reply.get('files') if isinstance(reply, dict) else None
    if not isinstance(files, list):
        return set()
    return {entry['filename'] for entry in files if isinstance(entry, dict) and isinstance(entry.get('filename'), str)}


def main(argv: list[str] | None = None) -> int:
    """Check that the index lists each of ``$LOREM_FILES``; the exit status."""
    argparse.ArgumentParser(description=__doc__.split('\n', 1)[0]).parse_args(argv)
    level = os.environ['ANNOTATION_LEVEL']
    if level not in LEVELS:
        print(f'ANNOTATION_LEVEL is {level!r}, not one of {", ".join(LEVELS)}.', file=sys.stderr)
        return 2
    url = os.environ['LOREM_INDEX_URL'].rstrip('/') + f'/{PROJECT}/'
    index = urllib.parse.urlsplit(url).netloc
    names: list[str] = []
    for pattern in os.environ['LOREM_FILES'].split('\n'):
        for file in release_upload.expand(pattern):
            if not os.path.isfile(file):
                _actions.annotate(level, f"'{pattern}' matches no file, so nothing of it can be checked on {index}.",
                                  title='Nothing to check')
                return 1
            names.append(os.path.basename(file))
    if not names:
        _actions.annotate(level, 'LOREM_FILES names no file.', title='Nothing to check')
        return 1

    deadline = time.monotonic() + DEADLINE
    status, missing, reads = 0, names, 0
    for attempt in range(1, ATTEMPTS + 1):
        left = deadline - time.monotonic()
        if attempt > 1 and left > 0:
            time.sleep(min(DELAY, left))
            left = deadline - time.monotonic()
        if left <= 0:
            break
        reads = attempt
        status, reply = read(url, left)
        found = listed(reply) if status == 200 else set()
        missing = [name for name in names if name not in found]
        if not missing:
            break
        print(f'{url}: HTTP {status or "unread"}, {len(missing)} of {len(names)} files not listed '
              f'(read {attempt} of {ATTEMPTS})', flush=True)
    for name in names:
        if name not in missing:
            print(f'{name} is on {index}', flush=True)
        elif reads < ATTEMPTS:
            _actions.annotate(level, f"{url}: the check's {DEADLINE} s ran out after {reads} of {ATTEMPTS} reads, "
                                     'so whether the index will list the file is unknown.',
                              title=f'{name} unchecked on {index}')
        elif status == 200:
            _actions.annotate(level, f'{url} does not list it after {ATTEMPTS} reads: the upload was refused, '
                                     'which skip-existing passes. An index refuses a file whose bytes it holds '
                                     'under another name.', title=f'{name} is not on {index}')
        else:
            _actions.annotate(level, f'{url} answered HTTP {status or "nothing"} to the last of {ATTEMPTS} reads, '
                                     'so whether it lists the file is unknown.', title=f'{name} unchecked on {index}')
    return 1 if missing else 0


if __name__ == '__main__':
    sys.exit(main())
