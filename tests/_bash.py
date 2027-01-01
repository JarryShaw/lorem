# -*- coding: utf-8 -*-
"""How a test starts ``bash``: through :func:`bash_argv`, as a runner's ``shell: bash`` step (#182).

A step it runs that calls ``gh`` can be handed :data:`FAKE_GH`, a stand-in.
Standard library only, and written for ``latest``, so only a ``LATEST`` test module
imports it (#172).

"""

from __future__ import annotations

__all__ = ['BASH_STARTUP', 'FAKE_GH', 'bash_argv']

#: Flags every ``bash`` a test starts is run with, as GitHub Actions runs a
#: ``shell: bash`` step (#182). Without them, a ``bash -c`` started with ``SHLVL``
#: unset or 0, as a top-level shell is, sources :file:`~/.bashrc` when
#: ``SSH_CLIENT`` is set or its stdin is a socket, and that file's output and
#: ``PATH`` leak into the step under test. A stdin of :data:`subprocess.DEVNULL`
#: does not help: ``SSH_CLIENT`` alone is enough.
BASH_STARTUP = ('--noprofile', '--norc')
#: A stand-in ``gh``, written to a file on the step's ``PATH`` with ``jq``'s directory
#: after it, which logs each call's arguments as a line of ``$CALLS``. ``gh api``
#: answers from ``$REPLIES/<method>-<path, '/' as '_'>.json``: through the call's
#: ``--jq`` with ``jq -r``, which writes a string raw as gh does, whole without one,
#: or nothing under ``--silent``; a missing reply is a 404. ``gh run download``
#: copies the directory ``$ARTIFACTS`` into its ``--dir``, and fails without one.
FAKE_GH = '''#!/bin/sh
printf '%s\\n' "$*" >> "$CALLS"
if [ "$1 $2" = 'run download' ]; then
  while [ $# -gt 0 ]; do
    [ "$1" != --dir ] || dir="$2"
    shift
  done
  [ -d "${ARTIFACTS:-}" ] || { echo 'no valid artifacts found to download' >&2; exit 1; }
  mkdir -p "$dir"
  exec cp -R "$ARTIFACTS/." "$dir"
fi
endpoint='' filter='' method=GET silent=''
while [ $# -gt 0 ]; do
  case "$1" in
    --jq) filter="$2"; shift ;;
    -X) method="$2"; shift ;;
    -f|-F) shift ;;
    --silent) silent=1 ;;
    repos/*) endpoint="$1" ;;
  esac
  shift
done
reply="$REPLIES/$method-$(printf '%s' "${endpoint%%\\?*}" | tr '/' '_').json"
[ -f "$reply" ] || { echo "HTTP 404: Not Found ($method $endpoint)" >&2; exit 1; }
[ -z "$silent" ] || exit 0
[ -n "$filter" ] || exec cat "$reply"
exec jq -r "$filter" "$reply"
'''


def bash_argv(*args: str, executable: str = 'bash') -> list[str]:
    """The argv running ``bash`` with ``args`` and no startup files.

    Args:
        *args: What follows :data:`BASH_STARTUP`, such as ``'-e', '-c', script``.
        executable: The ``bash`` to run, such as a path :func:`shutil.which`
            resolved.

    Returns:
        ``executable``, then :data:`BASH_STARTUP`, then ``args``.

    """
    return [executable, *BASH_STARTUP, *args]
