# -*- coding: utf-8 -*-
"""The GitHub Actions plumbing the :file:`util/` scripts share (#137).

Workflow commands, and ``$GITHUB_OUTPUT`` and ``$GITHUB_STEP_SUMMARY`` writes,
written once here instead of in each script. A script that the steps run as
``python util/<script>.py`` has :file:`util/` first on :data:`sys.path`, so it
imports this module as ``_actions``; imported as ``util.<script>``, or loaded by
path, from the repository root, it imports ``util._actions``.

Some scripts run on the image's ``python3``, before any setup-python step, and
:file:`util/leg_summary.py` on a KTLO leg's own interpreter inside a
``python:3.5`` container, so this module is standard library only and keeps to
what Python 3.5 parses and runs: no f-strings, and annotations as strings.

The escaping is GitHub's, from the "Workflow commands for GitHub Actions"
reference (https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands)
and ``escapeData`` and ``escapeProperty`` in ``@actions/core``'s ``command.ts``:
a command's message escapes ``%``, ``\\r`` and ``\\n``, and each property's value
escapes ``:`` and ``,`` as well.

A step that sets ``JOB_SUMMARY_COPY`` to a file has :func:`summary` and
:func:`open_summary` append what they write to that file too, the job's copy of
its summary: GitHub serves no job summary through its API, so a report on a run
has to read an uploaded copy.

"""

import contextlib
import io
import os
import sys
import uuid

__all__ = ['LEVELS', 'SUMMARY_COPY', 'escape_data', 'escape_property', 'annotation', 'annotate', 'group',
           'set_output', 'summary', 'open_summary']

#: The annotation commands, by level.
LEVELS = ('error', 'warning', 'notice')
#: The variable naming the job's copy of its summary.
SUMMARY_COPY = 'JOB_SUMMARY_COPY'


def escape_data(text: 'str') -> 'str':
    """``text`` as a workflow command's message must hold it."""
    return text.replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A')


def escape_property(text: 'str') -> 'str':
    """``text`` as the value of a workflow command's property must hold it."""
    return escape_data(text).replace(':', '%3A').replace(',', '%2C')


def annotation(level: 'str', message: 'str', *, title: 'object' = None, file: 'object' = None,
               line: 'object' = None, escape: 'bool' = True) -> 'str':
    """The ``::<level>`` command, without its newline, of ``message`` and the properties given.

    The properties are ``title``, ``file`` and ``line``, in that order, each left
    out where it is :data:`None`. ``escape=False`` writes ``message`` and the
    properties as they are, for a caller that escapes them its own way.

    """
    if level not in LEVELS:
        raise ValueError('{!r} is not one of {}'.format(level, ', '.join(LEVELS)))
    data = escape_data if escape else str
    value = escape_property if escape else str
    properties = ','.join(name + '=' + value(str(setting)) for name, setting
                          in (('title', title), ('file', file), ('line', line)) if setting is not None)
    return '::' + level + (' ' + properties if properties else '') + '::' + data(message)


def annotate(level: 'str', message: 'str', *, title: 'object' = None, file: 'object' = None,
             line: 'object' = None, escape: 'bool' = True, stream: 'object' = None) -> 'None':
    """Print :func:`annotation` to ``stream``, standard output by default, at once."""
    out = sys.stdout if stream is None else stream
    print(annotation(level, message, title=title, file=file, line=line, escape=escape), file=out)
    out.flush()


@contextlib.contextmanager
def group(title: 'str', *, escape: 'bool' = True):  # type: ignore[no-untyped-def]
    """Fold what the block prints into one ``::group::`` of the log, titled ``title``."""
    print('::group::' + (escape_data(title) if escape else title))
    sys.stdout.flush()
    try:
        yield
    finally:
        print('::endgroup::')
        sys.stdout.flush()


def _path(variable: 'str', required: 'bool', environ: 'object') -> 'object':
    """The file ``$variable`` names: :exc:`KeyError` where it is unset and ``required``, else :data:`None`."""
    found = os.environ if environ is None else environ
    if required:
        return found[variable]  # type: ignore[index]
    return found.get(variable) or None  # type: ignore[attr-defined]


def set_output(name: 'str', value: 'str', *, required: 'bool' = True, environ: 'object' = None) -> 'bool':
    """Append the step output ``name`` to ``$GITHUB_OUTPUT``; whether it was written.

    A ``value`` holding a line break, ``\\n`` or ``\\r``, is written under a fresh
    delimiter, ``name<<EOF_<hex>``, as GitHub's multiline form requires, since the
    runner reads the file a line at a time. Lines end in ``\\n`` alone, on Windows
    too. Where ``$GITHUB_OUTPUT`` is unset, a ``required`` write raises
    :exc:`KeyError` and any other writes nothing.

    """
    path = _path('GITHUB_OUTPUT', required, environ)
    if path is None:
        return False
    if '\n' in value or '\r' in value:
        delimiter = 'EOF_' + uuid.uuid4().hex
        text = '{0}<<{1}\n{2}\n{1}\n'.format(name, delimiter, value)
    else:
        text = name + '=' + value + '\n'
    with io.open(str(path), 'a', encoding='utf-8', newline='\n') as file:
        file.write(text)
    return True


class _Teed:
    """The summary, open to append to, whose writes go to the job's copy of it too.

    The copy is best effort: once a write to it fails it is closed and left
    behind, and the summary is written all the same.

    """

    def __init__(self, page: 'object', copy: 'object') -> 'None':
        self._page = page
        self._copy = copy

    def _drop(self) -> 'None':
        copy, self._copy = self._copy, None
        if copy is not None:
            try:
                copy.close()  # type: ignore[attr-defined]
            except OSError:
                pass

    def write(self, text: 'str') -> 'int':
        """Write ``text`` to the summary and to the copy; the characters written to the summary."""
        written = self._page.write(text)  # type: ignore[attr-defined]
        if self._copy is not None:
            try:
                self._copy.write(text)  # type: ignore[attr-defined]
            except OSError:
                self._drop()
        return written  # type: ignore[no-any-return]

    def flush(self) -> 'None':
        """Flush the summary and the copy."""
        self._page.flush()  # type: ignore[attr-defined]
        if self._copy is not None:
            try:
                self._copy.flush()  # type: ignore[attr-defined]
            except OSError:
                self._drop()

    def close(self) -> 'None':
        """Close the summary and the copy."""
        try:
            self._page.close()  # type: ignore[attr-defined]
        finally:
            self._drop()

    def __enter__(self) -> '_Teed':
        return self

    def __exit__(self, *_: 'object') -> 'None':
        self.close()


def open_summary(*, environ: 'object' = None) -> 'object':
    """``$GITHUB_STEP_SUMMARY``, open to append to, in UTF-8 with ``\\n`` line ends; :exc:`KeyError` where it is unset.

    Where ``$JOB_SUMMARY_COPY`` names a file that opens, what is written goes
    there too; one that does not open is left out.

    """
    found = os.environ if environ is None else environ
    # Both are the caller's to close, as a plain summary file would be.
    page = io.open(found['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8', newline='\n')  # type: ignore[index]
    path = found.get(SUMMARY_COPY)  # type: ignore[attr-defined]
    if not path:
        return page
    try:
        copy = io.open(path, 'a', encoding='utf-8', newline='\n')
    except OSError:
        return page
    return _Teed(page, copy)


def summary(*lines: 'str', required: 'bool' = True, environ: 'object' = None) -> 'bool':
    """Append each of ``lines``, and a newline, to ``$GITHUB_STEP_SUMMARY``; whether it was written.

    Where ``$GITHUB_STEP_SUMMARY`` is unset, a ``required`` write raises
    :exc:`KeyError` and any other writes nothing. The lines go to
    ``$JOB_SUMMARY_COPY`` too, as :func:`open_summary` writes.

    """
    if _path('GITHUB_STEP_SUMMARY', required, environ) is None:
        return False
    with open_summary(environ=environ) as file:  # type: ignore[attr-defined]
        for text in lines:
            file.write(text + '\n')
    return True
