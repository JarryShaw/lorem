"""The conda jobs' steps in Create Release and Conda Dry Run (#138).

:file:`.github/workflows/create-release.yml`'s ``conda-build`` builds
:file:`conda/lorem/` once, as the one ``noarch: python`` package, which
``conda-test`` installs on every platform and supported CPython and ``conda``
publishes.
:file:`.github/workflows/conda-dry-run.yml`'s ``conda-build`` and
``conda-test`` do the same before a release, publishing nothing. They
run this script from the checkout's root in these forms, with
``LOREM_CONDA_OS``, the job's ``runs-on``, where it reads it:

``python3 util/release_conda.py leg``
    "Check whether this leg is already on Anaconda", in ``conda``, on the image's
    ``python3``. It reads :data:`ANACONDA_URL` for ``LOREM_VERSION`` and
    appends ``LOREM_LEG_EXISTS`` to ``$GITHUB_OUTPUT``: ``true`` where a
    distribution there is for the job's platform and has a :data:`BUILD` build.
    A read that fails is retried, as :func:`fetch` says, and a last reply other
    than a ``200`` that parses reads ``false``, so the upload runs, and fails
    loudly where Anaconda has the file, since it is never forced.
``python util/release_conda.py build``
    "Build the conda package", in the ``conda-build`` of Create Release and
    Conda Dry Run, under ``bash -el``, so on conda's base ``python``. It runs
    ``conda build`` on the recipe into a fresh directory, and appends
    ``packages``, each package built, one a line, to ``$GITHUB_OUTPUT``.
    ``LOREM_PYTHON_VERSION``, the recipe's host Python, is read before
    ``conda build`` runs, so that an unset one fails here rather than in it. A
    build that leaves no package, or one for a platform other than the job's,
    gets an ``::error`` and exits 1.
``python3 util/release_conda.py downloaded``
    "Find the conda package", in ``conda``, which publishes the package
    ``conda-build`` built and ``conda-test`` installed. It appends ``packages``,
    each package under ``LOREM_PACKAGE_DIR``, one a line, to
    ``$GITHUB_OUTPUT``; with none, it gets an ``::error`` and exits 1.

:data:`PLATFORMS` maps the job's runner to the platform it builds and Create
Release publishes. Standard library only.

"""

from __future__ import annotations

import argparse
import fnmatch
import http.client
import json
import os
# conda, with a fixed argument list and no shell.
import subprocess  # nosec: B404
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from typing import TYPE_CHECKING

try:  # run as `python util/release_conda.py`, with util/ first on sys.path
    import _actions
except ImportError:  # imported as util.release_conda, or loaded by path
    from util import _actions

if TYPE_CHECKING:
    from typing import Any

__all__ = ['PLATFORMS', 'BUILD', 'ANACONDA_URL', 'RECIPE', 'PATTERNS', 'WAITS', 'RETRIED', 'DEADLINE', 'exit_status',
           'request', 'read', 'fetch', 'published', 'packages', 'leg', 'build', 'downloaded', 'main']

#: The conda platform each job's runner label builds and Create Release publishes: one ``noarch`` package.
PLATFORMS = {
    'ubuntu-latest': 'noarch',
}
#: The tag a ``noarch: python`` build string starts with, ``py_<number>``.
BUILD = 'py'
#: The per-version endpoint, before the version.
ANACONDA_URL = 'https://api.anaconda.org/release/jarryshaw/lorem/'
#: The recipe, from the repository root.
RECIPE = os.path.join('conda', 'lorem')
#: The names of the files ``conda build`` writes that are packages.
PATTERNS = ('*.tar.bz2', '*.conda')
#: The seconds :func:`fetch` waits before each retry, as ``curl --retry 3`` waits: a read, and at most three more.
WAITS = (1, 2, 4)
#: The statuses :func:`fetch` retries, as ``curl --retry`` does: a timeout, a rate limit and a server error.
RETRIED = frozenset({408, 429, 500, 502, 503, 504})
#: How many seconds the reads and the waits have in all: the waits, and two reads that each lose their 60 s to
#: an address that drops packets.
DEADLINE = 180


def exit_status(code: int) -> int:
    """``code`` as the shell reports it: a signal ``N`` as ``128 + N``."""
    return code if code >= 0 else 128 - code


def request(url: str) -> tuple[int, Any]:
    """``url``'s HTTP status and its body parsed as JSON, read once; ``(0, None)`` where it could not be read."""
    try:
        with urllib.request.urlopen(url, timeout=60) as reply:  # nosec: B310 - a fixed https URL
            return reply.status, json.load(reply)
    except urllib.error.HTTPError as error:
        error.close()  # it carries the refused reply, whose connection stays open until closed
        return error.code, None
    except (OSError, ValueError, http.client.HTTPException):  # IncompleteRead and BadStatusLine are no OSError
        return 0, None


def read(url: str, seconds: float) -> tuple[int, Any]:
    """:func:`request`'s answer for ``url``; ``(0, None)`` where it has none within ``seconds``.

    The read runs in a daemon thread, so one still stalled then, in the lookup
    or on each address in turn, is left to end with the script.

    """
    answer: list[tuple[int, Any]] = []
    thread = threading.Thread(target=lambda: answer.append(request(url)), daemon=True)
    thread.start()
    thread.join(seconds)
    return answer[0] if answer else (0, None)


def fetch(url: str) -> tuple[int, Any]:
    """``url``'s HTTP status and its body parsed as JSON; ``(0, None)`` where it could not be read.

    A read that gets no reply, or a status in :data:`RETRIED`, is retried after
    each of :data:`WAITS`, as ``curl --retry 3 --retry-connrefused`` retries.
    A read's timeout holds for each address in turn, so the reads and
    the waits share :data:`DEADLINE`, inside the ``conda`` job's cap. The last
    answer stands.

    """
    deadline = time.monotonic() + DEADLINE
    status, reply = 0, None
    for wait in (0, *WAITS):
        left = deadline - time.monotonic()
        if wait and left > 0:
            time.sleep(min(wait, left))
            left = deadline - time.monotonic()
        if left <= 0:
            break
        status, reply = read(url, left)
        if status and status not in RETRIED:
            break
    return status, reply


def published(reply: Any, platform: str, tag: str) -> bool:
    """Whether ``reply``, Anaconda's release record, holds ``platform``'s build tagged ``tag``."""
    distributions = reply.get('distributions') if isinstance(reply, dict) else None
    found = [item.get('attrs') for item in distributions if isinstance(item, dict)] \
        if isinstance(distributions, list) else []
    return any(isinstance(attrs, dict) and attrs.get('subdir') == platform
               and str(attrs.get('build', '')).startswith(tag + '_') for attrs in found)


def packages(out_dir: str) -> list[str]:
    """Each file under ``out_dir`` that :data:`PATTERNS` names, sorted."""
    return sorted(os.path.join(root, name) for root, _, files in os.walk(out_dir) for name in files
                  if any(fnmatch.fnmatchcase(name, pattern) for pattern in PATTERNS))


def leg() -> int:
    """Output ``LOREM_LEG_EXISTS``, whether Anaconda has this leg's package; the exit status."""
    version = os.environ['LOREM_VERSION']
    platform = PLATFORMS.get(os.environ['LOREM_CONDA_OS'], '')
    status, reply = fetch(ANACONDA_URL + version)
    exists = status == 200 and published(reply, platform, BUILD)
    print(f'http {status or "unreachable"}; lorem {version} {platform} {BUILD} on Anaconda: '
          f'{str(exists).lower()}', flush=True)
    _actions.set_output('LOREM_LEG_EXISTS', str(exists).lower())
    if exists:
        _actions.annotate('notice', f"lorem {version} for {platform} / {BUILD} is on anaconda.org/jarryshaw; "
                                    "this leg's upload is skipped.", title='Conda leg already published', escape=False)
    return 0


def build() -> int:
    """``conda build`` the package, and output where it is; the exit status."""
    label = os.environ['LOREM_CONDA_OS']
    target = PLATFORMS.get(label, '')
    out_dir = tempfile.mkdtemp(prefix='compilation-')
    command = ['conda', 'build', RECIPE, '--package-format', '.tar.bz2', '--no-anaconda-upload',
               '--output-folder', out_dir]
    print(f'{target or "nothing"} package on host Python {os.environ["LOREM_PYTHON_VERSION"]}', flush=True)
    try:
        status = subprocess.run(command, check=False).returncode  # nosec: B603 B607
    except FileNotFoundError:
        print('conda: command not found', file=sys.stderr, flush=True)
        return 127
    if status:
        return exit_status(status)
    built = packages(out_dir)
    if not built:
        _actions.annotate('error', f'conda build left no package in {out_dir}.', title='No conda package built',
                          escape=False)
        return 1
    hosts = sorted({os.path.basename(os.path.dirname(path)) for path in built})
    if hosts != [target]:
        _actions.annotate('error', f'{label} publishes {target or "nothing"}, and conda built {", ".join(hosts)}; a '
                                   'package is published only for the platform it was built for.',
                          title=f'Wrong platform on {label}', escape=False)
        return 1
    print('\n'.join(built), flush=True)
    _actions.set_output('packages', '\n'.join(built))
    return 0


def downloaded() -> int:
    """Output the packages downloaded to ``LOREM_PACKAGE_DIR`` to publish; the exit status."""
    directory = os.environ['LOREM_PACKAGE_DIR']
    found = packages(directory)
    if not found:
        _actions.annotate('error', f'No conda package was downloaded to {directory}.',
                          title='No conda package downloaded', escape=False)
        return 1
    print('\n'.join(found), flush=True)
    _actions.set_output('packages', '\n'.join(found))
    return 0


def main(argv: list[str] | None = None) -> int:
    """Run the subcommand ``argv`` names; the exit status."""
    parser = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    parser.add_argument('command', choices=('leg', 'build', 'downloaded'),
                        help="leg: whether Anaconda has the package; build: build it; "
                             "downloaded: the packages downloaded to publish")
    args = parser.parse_args(argv)
    return {'leg': leg, 'build': build, 'downloaded': downloaded}[args.command]()


if __name__ == '__main__':
    sys.exit(main())
