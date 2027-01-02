"""Whether each release tag names the run's commit (#138), and which release the generated notes start from (#241).

:file:`.github/workflows/create-release.yml` runs it from the checkout's root,
on ``python3``, in these forms:

``python3 util/release_tags.py check``
    The step "Check the release tags name this run's commit" of
    ``version_check``, ``github``, ``pypi``, ``conda-build`` and ``conda``, and
    ``github``'s "Check the created tag names this run's commit". Each tag in
    ``LOREM_TAGS``, split on white space, must name ``LOREM_RUN_SHA``'s
    commit. The first that does not, or does not exist, gets an ``::error`` and
    exits 1; each that does prints ``<tag> -> <commit>``.

    ``version_check`` and ``github``, which run before ``github`` creates the
    tag, also pass ``LOREM_EVENT_NAME``. Where it is one of
    :data:`UNTAGGED`, a tag that does not exist yet passes with a
    ``::notice``, since ``github`` creates it at the run's commit, and on a
    ``workflow_dispatch`` a run on a ref but :data:`BRANCH`,
    ``LOREM_REF``, gets an ``::error`` and exits 1 before any tag is read.
    The checks after ``github`` leave it unset, so require each tag.

    ``version_check``'s also sets ``LOREM_SKIP_TAGGED`` to ``true``. On a
    ``workflow_run`` it then reads each tag on ``origin`` (:func:`released`) and
    writes ``LOREM_TAG_EXISTS`` to ``$GITHUB_OUTPUT``: ``true`` where one
    names any commit, with a ``::notice`` and status 0, as that version is
    released already and the gate, ``conda-dry-run`` and ``github`` skip;
    ``false`` where none exists, before the checks above. A read that fails
    gets an ``::error`` and ends the script with ``git``'s status, no output
    written, since a tag it cannot see may exist.
``python3 util/release_tags.py conda``
    The step "Create Tag" of ``tag``. With ``v<LOREM_VERSION>`` naming the
    run's commit, it creates the annotated tag ``conda-<LOREM_VERSION>+0``
    there and pushes it to ``origin``, never with ``--force``. That tag already
    naming the commit is a re-run's, left alone with a ``::notice``; naming
    another commit, it is never moved, and gets an ``::error``.
``python3 util/release_tags.py previous``
    The step "Find the previous final release" of ``github``, whose
    ``LOREM_PREVIOUS_TAG`` "Create Release" passes as ``previous_tag``, the
    base of GitHub's generated notes (#241). It reads the ``v*`` tags on
    ``origin``, unfetched, and writes the newest whose version is a final
    release, with no pre-, post- or dev part, below ``LOREM_VERSION``, in
    :pep:`440`'s order (:func:`order`); where none is, it writes ``''``, which
    leaves the base to GitHub, with a ``::notice``. A read that fails, or a
    ``LOREM_VERSION`` that is no public version, gets an ``::error`` and ends
    the script with ``git``'s status or 1, no output written.

Each tag the other checks read is fetched from ``origin`` first, a failed fetch
ignored, since the checkout may already hold it; a tag that does not resolve
names no commit. A run commit that does not resolve ends the script with
``git``'s status, as a shell step's ``set -e`` would.

Every job but ``version_check``, which runs it after setup-python, runs it on the
image's ``python3``, so it is standard library only, and :func:`order` sorts
versions as :mod:`packaging` does.

"""

from __future__ import annotations

import argparse
import math
import os
import re
# git, with a fixed argument list and no shell.
import subprocess  # nosec: B404
import sys

try:  # run as `python util/release_tags.py`, with util/ first on sys.path
    import _actions
except ImportError:  # imported as util.release_tags, or loaded by path
    from util import _actions

__all__ = ['BRANCH', 'UNTAGGED', 'REFUSAL', 'PUBLIC', 'PRE', 'exit_status', 'git', 'run_commit', 'resolve',
           'released', 'names', 'order', 'check', 'conda', 'previous', 'main']

#: The one ref a dispatch releases from, since it creates the release tag.
BRANCH = 'refs/heads/main'
#: The events that start a run before its release tag exists, which ``github`` creates.
UNTAGGED = ('workflow_dispatch', 'workflow_run')
#: What a refusal adds after naming the tag and what it resolves to.
REFUSAL = ("Every file of a release comes from its tag's commit, so this run publishes nothing under it; "
           'release from the run that tag started.')
#: A public version as :pep:`440` spells one, in any case: no local part, which no upload may carry.
PUBLIC = re.compile(r'(?:(?P<epoch>[0-9]+)!)?(?P<release>[0-9]+(?:\.[0-9]+)*)'
                    r'(?:[-_.]?(?P<pre>alpha|a|beta|b|preview|pre|rc|c)[-_.]?(?P<pre_n>[0-9]+)?)?'
                    r'(?:-(?P<post_n>[0-9]+)|[-_.]?(?P<post>post|rev|r)[-_.]?(?P<post_l_n>[0-9]+)?)?'
                    r'(?:[-_.]?(?P<dev>dev)[-_.]?(?P<dev_n>[0-9]+)?)?', re.IGNORECASE)
#: Each pre-release spelling's place: alpha, beta, then release candidate.
PRE = {'a': 0, 'alpha': 0, 'b': 1, 'beta': 1, 'c': 2, 'pre': 2, 'preview': 2, 'rc': 2}
#: A version's key in :pep:`440`'s order: its epoch, release, pre-, post- and dev part.
Key = tuple[int, tuple[int, ...], tuple[float, ...], float, float]


def exit_status(code: int) -> int:
    """``code`` as the shell reports it: a signal ``N`` as ``128 + N``."""
    return code if code >= 0 else 128 - code


def git(*args: str, capture: bool = False) -> tuple[int, str]:
    """Run ``git args``: its status as the shell reports it, and with ``capture`` its output.

    The output loses its trailing newlines, as ``$(...)`` gives it. A ``git``
    missing from ``PATH`` is status 127.

    """
    sys.stdout.flush()
    try:
        result = subprocess.run(['git', *args], stdout=subprocess.PIPE if capture else None,  # nosec: B603 B607
                                check=False)
    except FileNotFoundError:
        print('git: command not found', file=sys.stderr, flush=True)
        return 127, ''
    output = result.stdout.decode('utf-8', 'surrogateescape').rstrip('\n') if capture else ''
    return exit_status(result.returncode), output


def run_commit() -> tuple[int, str]:
    """``$LOREM_RUN_SHA``'s commit: ``(0, sha)``, or ``git``'s non-zero status and ``''``."""
    status, sha = git('rev-parse', '--verify', os.environ['LOREM_RUN_SHA'] + '^{commit}', capture=True)
    return status, ('' if status else sha)


def resolve(tag: str) -> str:
    """Fetch ``tag`` from ``origin``, a failure ignored, and return the commit it names, or ``''``."""
    git('fetch', '--quiet', '--force', 'origin', f'refs/tags/{tag}:refs/tags/{tag}')
    _, tagged = git('rev-parse', '-q', '--verify', f'refs/tags/{tag}^{{commit}}', capture=True)
    return tagged


def released(tag: str) -> tuple[int, str]:
    """``tag`` on ``origin``, unfetched: ``(0, commit)`` where it exists, ``(2, '')`` where it does not, and otherwise
    ``git ls-remote``'s status and ``''``, a failed read never taken for a missing tag."""
    ref = f'refs/tags/{tag}'
    status, listed = git('ls-remote', '--exit-code', 'origin', ref, f'{ref}^{{}}', capture=True)
    if status:
        return status, ''
    # A pattern matches a ref's tail, refs/tags/x/<ref> too, so only the ref and its peeled commit count.
    refs = {name: sha for sha, _, name in (line.partition('\t') for line in listed.splitlines())}
    tagged = refs.get(f'{ref}^{{}}') or refs.get(ref, '')
    return (0 if tagged else 2), tagged


def names(tag: str, commit: str, *, untagged: bool = False) -> bool:
    """Whether ``tag`` names ``commit``, or with ``untagged`` does not exist yet; an ``::error`` where neither holds."""
    tagged = resolve(tag)
    if tagged == commit:
        print(f'{tag} -> {commit}', flush=True)
        return True
    if untagged and not tagged:
        _actions.annotate('notice', f'{tag} does not exist yet, so github creates it at {commit} once the release '
                                    'is approved.', title=f'{tag} is not tagged yet', escape=False)
        return True
    _actions.annotate('error', f"{tag} resolves to '{tagged or 'no commit'}', not {commit}, the commit this run "
                               f'was created for. {REFUSAL}', title=f"{tag} is not this run's commit", escape=False)
    return False


def order(version: str) -> tuple[Key, bool] | None:
    """``version``'s key in :pep:`440`'s order, and whether it is a final release, with no pre-, post- or dev part;
    :data:`None` where it is no :data:`PUBLIC` version.

    Keys sort as :mod:`packaging`'s versions do: the release's trailing zeros dropped, a dev release of no pre- or
    post-release before every pre-release, no pre-release after every one, no post-release before any, and no dev
    release after any.

    """
    match = PUBLIC.fullmatch(version.strip())
    if match is None:
        return None
    release = [int(part) for part in match['release'].split('.')]
    while release and not release[-1]:
        release.pop()
    post = int(match['post_n'] or match['post_l_n'] or 0) if match['post_n'] or match['post'] else None
    dev = int(match['dev_n'] or 0) if match['dev'] else None
    if match['pre']:
        pre: tuple[float, ...] = (PRE[match['pre'].lower()], int(match['pre_n'] or 0))
    else:
        pre = (-math.inf if post is None and dev is not None else math.inf,)
    key = (int(match['epoch'] or 0), tuple(release), pre, -math.inf if post is None else post,
           math.inf if dev is None else dev)
    return key, not match['pre'] and post is None and dev is None


def check() -> int:
    """Require each of ``$LOREM_TAGS`` to name the run's commit, or on an event of :data:`UNTAGGED` be missing, and
    on a ``workflow_run`` with ``$LOREM_SKIP_TAGGED`` pass where one exists, at any commit (:func:`released`); the
    exit status."""
    status, commit = run_commit()
    if status:
        return status
    event = os.environ.get('LOREM_EVENT_NAME', '')
    if event == 'workflow_dispatch' and (ref := os.environ['LOREM_REF']) != BRANCH:
        _actions.annotate('error', f'This run was dispatched on {ref}, and a dispatch creates its release tag, which '
                                   f'Create Release does on {BRANCH} alone, so this run releases nothing. Dispatch '
                                   'it on main, or push the v<version> tag.',
                          title='Create Release dispatched off main', escape=False)
        return 1
    tags = os.environ['LOREM_TAGS'].split()
    if event == 'workflow_run' and os.environ.get('LOREM_SKIP_TAGGED') == 'true':
        for tag in tags:
            status, tagged = released(tag)
            if status == 2:
                continue
            if status:
                _actions.annotate('error', f'git ls-remote could not read {tag} on origin, status {status}, so '
                                           'whether that version is released already is unknown and this run '
                                           'releases nothing. Re-run it once origin answers.',
                                  title=f'{tag} could not be read', escape=False)
                return status
            _actions.set_output('LOREM_TAG_EXISTS', 'true')
            _actions.annotate('notice', f'{tag} already names {tagged}, so that release is done and this run '
                                        'releases nothing: the gate, the conda dry run and every publisher skip.',
                              title=f'{tag} is released already', escape=False)
            return 0
        _actions.set_output('LOREM_TAG_EXISTS', 'false')
    for tag in tags:
        if not names(tag, commit, untagged=event in UNTAGGED):
            return 1
    return 0


def conda() -> int:
    """Tag the run's commit ``conda-<version>+0``, where ``v<version>`` names it; the exit status."""
    status, commit = run_commit()
    if status:
        return status
    version = os.environ['LOREM_VERSION']
    if not names(f'v{version}', commit):
        return 1
    tag = f'conda-{version}+0'
    tagged = resolve(tag)
    if tagged == commit:
        _actions.annotate('notice', f'{tag} already names {commit}; nothing to tag.',
                          title=f'{tag} already tagged', escape=False)
        return 0
    if tagged:
        _actions.annotate('error', f'{tag} already names {tagged}, not {commit}. A pushed tag is never moved.',
                          title=f"{tag} is not this run's commit", escape=False)
        return 1
    for args in (('tag', '-m', 'Conda Build', tag, commit), ('push', 'origin', f'refs/tags/{tag}')):
        status, _ = git(*args)
        if status:
            return status
    print(f'{tag} -> {commit}', flush=True)
    return 0


def previous() -> int:
    """Write ``LOREM_PREVIOUS_TAG``, the newest final release's ``v*`` tag on ``origin`` below ``$LOREM_VERSION``, or
    ``''`` where none is; the exit status."""
    version = os.environ['LOREM_VERSION']
    this = order(version)
    if this is None:
        _actions.annotate('error', f'{version} is no public version as PEP 440 spells one, so the release notes have '
                                   'no base and this run releases nothing.',
                          title=f'{version} is no release version', escape=False)
        return 1
    status, listed = git('ls-remote', '--tags', '--refs', 'origin', 'v*', capture=True)
    if status:
        _actions.annotate('error', f'git ls-remote could not read the v* tags on origin, status {status}, so the base '
                                   'of the release notes is unknown and this run releases nothing. Re-run this job '
                                   'once origin answers.', title='The release tags could not be read', escape=False)
        return status
    found = []
    for line in listed.splitlines():
        # A pattern matches a ref's tail, refs/tags/x/<ref> too, so only a tag v<version> counts.
        tag = line.partition('\t')[2].removeprefix('refs/tags/')
        tagged = order(tag[1:]) if tag.startswith('v') else None
        if tagged and tagged[1] and tagged[0] < this[0]:
            found.append((tagged[0], tag))
    tag = max(found)[1] if found else ''
    _actions.set_output('LOREM_PREVIOUS_TAG', tag)
    if tag:
        print(f'v{version} -> notes since {tag}', flush=True)
    else:
        _actions.annotate('notice', f'No v* tag on origin is a final release below {version}, so GitHub picks the '
                                    'base of the release notes.', title='No previous final release', escape=False)
    return 0


def main(argv: list[str] | None = None) -> int:
    """Run the subcommand ``argv`` names; the exit status."""
    parser = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    parser.add_argument('command', choices=('check', 'conda', 'previous'),
                        help="check: each $LOREM_TAGS names the run's commit, or on a dispatch or a workflow_run "
                             'is missing; conda: tag it conda-<version>+0; previous: output the newest final '
                             'release tag below $LOREM_VERSION, the base of the release notes')
    args = parser.parse_args(argv)
    return {'check': check, 'conda': conda, 'previous': previous}[args.command]()


if __name__ == '__main__':
    sys.exit(main())
