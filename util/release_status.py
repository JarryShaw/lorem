"""Why a Create Release run did or did not release anything, in one place (#138).

:file:`.github/workflows/create-release.yml`'s ``release_status`` job runs it as
``python3 util/release_status.py``, the step "Report why this run did or did not
release anything", on ``!cancelled()``, so it reports whatever skipped or failed
upstream. It reads each job's ``needs.<job>.result``, ``version_check``'s
outputs and the run's event from the step's ``env:`` and prints one annotation,
the first that applies:

1. ``version_check`` did not succeed: on a dispatch off ``main``, which it
   refuses, a warning saying so, and otherwise a warning, a tag not named
   after the version included.
2. The version is a ``.devN``, which skips the gate, the conda dry run and
   every publisher on purpose: a notice.
3. The release App's push of the tag ``github`` created, whose run released its
   commit, so the gate, the conda dry run and every publisher skipped on
   purpose: a notice.
4. A ``workflow_run`` whose ``v<version>`` is tagged already,
   ``LOREM_TAG_EXISTS`` ``true``, so the gate, the conda dry run and every
   publisher skipped on purpose: a notice.
5. The release test gate did not complete (:func:`incomplete`): a warning.
6. The conda dry run, which ``github`` needs too (#203), did not complete: a
   warning.
7. Every job of :data:`JOBS` succeeded: a notice.
8. A release job did not complete, ``github``'s rejected approval included: a
   warning naming each job's result.
9. Otherwise a release job skipped with nothing upstream to explain it: an
   ``::error``, and status 1, the one outcome that fails the job, since every
   release job runs whenever the gate, the dry run and ``github`` succeed.

A variable the step's ``env:`` names that is unset, which Actions never leaves
it, ends the script with ``<name>: unbound variable`` and status 1, as a shell's
``set -u`` would. The job checks out :file:`util/` alone and has no setup-python,
so this is standard library only.

"""

from __future__ import annotations

import argparse
import os
import sys

try:  # run as `python util/release_status.py`, with util/ first on sys.path
    import _actions
    from release_tags import BRANCH
except ImportError:  # imported as util.release_status, or loaded by path
    from util import _actions
    from util.release_tags import BRANCH

__all__ = ['JOBS', 'Unbound', 'var', 'incomplete', 'report', 'main']

#: Each release job, by the variable carrying its ``needs.<job>.result``: the
#: publishers, with the build and the install test ``conda`` publishes after.
JOBS = (
    ('github', 'LOREM_GITHUB_JOB'),
    ('tag', 'LOREM_TAG_JOB'),
    ('pypi', 'LOREM_PYPI_JOB'),
    ('conda-build', 'LOREM_CONDA_BUILD_JOB'),
    ('conda-test', 'LOREM_CONDA_TEST_JOB'),
    ('conda', 'LOREM_CONDA_JOB'),
)


class Unbound(Exception):
    """A variable read as ``$NAME`` that is unset, which ``set -u`` refuses."""


def var(name: str) -> str:
    """``$name``; :exc:`Unbound` where it is unset."""
    try:
        return os.environ[name]
    except KeyError:
        raise Unbound(name) from None


def incomplete(result: str) -> bool:
    """Whether a job's ``result`` says it did not complete: any but ``success`` or ``skipped``.

    Besides ``failure`` and ``cancelled``, that covers ``abandoned``, which GitHub
    gives a job no runner acquired and does not document, and any result it adds.

    """
    return result not in ('success', 'skipped')


def say(level: str, title: str, message: str) -> None:
    """Print the ``::level`` annotation unescaped, as a shell's ``echo`` writes it."""
    print(_actions.annotation(level, message, title=title, escape=False), flush=True)


def report() -> int:
    """Print the run's outcome; the exit status."""
    version = var('LOREM_VERSION')
    event, ref = var('LOREM_EVENT_NAME'), var('LOREM_REF')
    actor, bot = var('LOREM_ACTOR_ID'), var('LOREM_RELEASE_APP_BOT_ID')
    tagged = var('LOREM_TAG_EXISTS') == 'true'
    if var('LOREM_VERSION_CHECK') != 'success' and event == 'workflow_dispatch' and ref != BRANCH:
        say('warning', 'Dispatch refused',
            f"this run was dispatched on {ref}, and Create Release releases a dispatch from {BRANCH} alone, so "
            'version_check refused it and nothing was released. Dispatch it on main.')
        return 0
    if var('LOREM_VERSION_CHECK') != 'success':
        say('warning', 'Release blocked before it could start',
            f"version_check concluded '{var('LOREM_VERSION_CHECK')}', so neither the release test gate nor any "
            "release job ran. Its log says why, a tag not named after __version__ included.")
        return 0
    if var('LOREM_DEV_RELEASE') == 'true':
        say('notice', 'Nothing to release',
            f'{version} is a development release (.devN), so the gate, the conda dry run and every publisher '
            'skipped on purpose.')
        return 0
    if event == 'push' and bot and actor == bot:
        say('notice', 'Nothing to release',
            f"the release App pushed v{version} from the Create Release run that released its commit, so the gate, "
            'the conda dry run and every publisher skipped on purpose.')
        return 0
    if event == 'workflow_run' and tagged:
        say('notice', 'Nothing to release',
            f'v{version} is tagged already, so its release is done and the gate, the conda dry run and every '
            'publisher skipped on purpose. A version bump on main releases the next.')
        return 0
    if incomplete(var('LOREM_UNIT_TESTS')):
        say('warning', 'Release blocked by the test gate',
            f"the release test gate concluded '{var('LOREM_UNIT_TESTS')}', so no release job ran for "
            f'{version}.')
        return 0
    if incomplete(var('LOREM_CONDA_DRY_RUN')):
        say('warning', 'Release blocked by the conda dry run',
            f"the conda dry run concluded '{var('LOREM_CONDA_DRY_RUN')}', so no release job ran for {version}.")
        return 0
    results = {job: var(name) for job, name in JOBS}
    jobs = ' '.join(f'{job}={result}' for job, result in results.items())
    if all(result == 'success' for result in results.values()):
        say('notice', 'Release complete', f'lorem {version} is released: {jobs}.')
        return 0
    if any(incomplete(result) for result in results.values()):
        say('warning', 'Release did not complete',
            f"{jobs} for {version}. A release job did not complete: it failed, was cancelled, got no runner or had "
            "its approval rejected, so the jobs after it skipped; see its log or annotations, then re-run this run's "
            "failed jobs.")
        return 0
    say('error', 'Release skipped without a cause',
        f"{jobs} for {version}, with the gate '{var('LOREM_UNIT_TESTS')}' and the conda dry run "
        f"'{var('LOREM_CONDA_DRY_RUN')}': a release job skipped though nothing before it failed. Check the jobs' "
        "needs and if: conditions.")
    return 1


def main(argv: list[str] | None = None) -> int:
    """Report the run's outcome from the step's ``env:``; the exit status."""
    argparse.ArgumentParser(description=__doc__.split('\n', 1)[0]).parse_args(argv)
    try:
        return report()
    except Unbound as error:
        sys.stdout.flush()
        print(f'{error}: unbound variable', file=sys.stderr, flush=True)
        return 1


if __name__ == '__main__':
    sys.exit(main())
