"""The coverage leg's report: gather its data, combine it, summarise it, and gate on it (#137).

The coverage leg of :file:`.github/workflows/unit-tests.yml`'s ``test`` job, on
``latest``, runs the suite under ``coverage run --parallel-mode``, writes its tests
step's ``outcome`` to :data:`OUTCOME` beside the data, and uploads both as the
``coverage-data-<attempt>`` artifact, named by ``github.run_attempt``. The
``coverage`` job downloads every attempt's, and its pick step passes the latest
attempt's directory to ``python util/coverage_report.py <directory>``, which runs
in the checkout:

1. :func:`gather`: the data files moved into the checkout, and the tests' outcome
   read. Data that did not arrive writes **Coverage not reported** to the job
   summary and an ``::error`` annotation, and exits 1.
2. :data:`COMMANDS`: ``coverage combine``, ``report``, ``html`` into
   ``coverage-html/`` and ``json`` into ``coverage.json``, reading the checkout's
   coverage configuration. A total below its ``fail_under`` floor, where it sets
   one, makes each but ``combine`` exit :data:`FAIL_UNDER` after writing, so the
   rest still run; any other failure ends the script with its exit status.
3. :func:`summary`: writes ``coverage-comment/coverage-summary.json``, the numbers
   coverage-comment.yml renders as a pull-request comment, appends the per-module
   table to ``$GITHUB_STEP_SUMMARY``, and sets the step output ``total``. A total
   measured over failing tests is marked partial; ``PYTHON`` and ``SHA`` name the
   version and the commit. A total below the floor then exits :data:`FAIL_UNDER`.

On the job's own pull request, ``python util/coverage_report.py --base <checkout>``
is the no-drop gate: :func:`base` measures the base's checkout as the coverage leg
measures the head, and fails when ``TOTAL``, the step output above, is below it. A
base without :data:`TEST_DIR` predates the suite's layout, as 1.3.0.post3 does, so
the leg's command cannot run there and it has no total to drop from: the gate
passes with a notice (:func:`measures_coverage`).

"""

from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import shutil
# coverage, with a fixed argument list and no shell.
import subprocess  # nosec B404
import sys
from typing import TYPE_CHECKING

try:  # run as `python util/<script>.py`, with util/ first on sys.path
    import _actions
except ImportError:  # imported as util.<script>, or loaded by path, from the repository root
    from util import _actions

if TYPE_CHECKING:
    from typing import TextIO

__all__ = ['BASE_COMMANDS', 'COMMANDS', 'DIGITS', 'FAIL_UNDER', 'OUTCOME', 'SUMMARY', 'TESTS', 'TEST_DIR',
           'base', 'gather', 'main', 'measures_coverage', 'module', 'summary']

#: The file the coverage leg writes beside its data: its tests step's ``outcome``.
OUTCOME = 'coverage-tests-outcome'
#: What :func:`summary` writes for coverage-comment.yml, relative to the checkout.
SUMMARY = os.path.join('coverage-comment', 'coverage-summary.json')
#: The coverage commands between :func:`gather` and :func:`summary`, each run as ``python -m coverage``.
COMMANDS = (
    ('combine',),
    ('report',),
    ('html', '-d', 'coverage-html'),
    ('json', '-o', 'coverage.json'),
)
#: coverage's exit status for a total below ``fail_under``.
FAIL_UNDER = 2
#: The decimals a total is reported, and compared with the base's, to.
DIGITS = 2
#: The directory the suite lives in, relative to a checkout.
TEST_DIR = 'tests'
#: The command the coverage leg's tests step measures, after ``coverage run --parallel-mode``.
TESTS = ('-m', 'unittest', 'discover', '-s', TEST_DIR, '-t', '.')
#: What :func:`base` runs in the base's checkout, as the coverage leg and this job do
#: the head; its own ``fail_under`` is not the gate's to apply.
BASE_COMMANDS = (
    ('run', '--parallel-mode', *TESTS),
    ('combine',),
    ('json', '--fail-under=0', '-o', 'coverage.json'),
)
#: The per-file counts :func:`summary` adds up by module.
KEYS = ('num_statements', 'missing_lines', 'num_branches', 'num_partial_branches',
        'covered_lines', 'covered_branches')


def _coverage(*command: str, cwd: str | None = None) -> int:
    """``python -m coverage`` with ``command``, in ``cwd``; its exit status."""
    sys.stdout.flush()
    return subprocess.run([sys.executable, '-m', 'coverage', *command], cwd=cwd, check=False).returncode  # nosec B603


def _not_reported(why: str) -> int:
    """Say no total is reported, and why, in the job summary and an error annotation; 1."""
    _actions.summary(f'**Coverage not reported:** {why}.')
    _actions.annotate('error', f'Coverage data is incomplete: {why}.')
    return 1


def gather(part: str) -> tuple[int, str]:
    """Move the data files the coverage leg uploaded to ``part`` into the checkout; the exit status and the outcome.

    ``part`` holds :data:`OUTCOME` and the ``.coverage.*`` files. Either missing
    fails before anything is moved.

    """
    outcome = os.path.join(part, OUTCOME)
    files = glob.glob(os.path.join(part, '.coverage.*'))
    if not os.path.isfile(outcome) or not files:
        return _not_reported(f'no data in {part}' if os.path.isfile(outcome) else f'no {OUTCOME} in {part}'), ''
    with open(outcome, encoding='utf-8') as file:
        tests = file.read().strip()
    print(f'{part}: {len(files)} data files, tests {tests}')
    for path in files:
        shutil.move(path, os.path.basename(path))
    return 0, tests


def module(path: str) -> str:
    """The row ``path``, a measured file, counts under: a top-level module, or a subpackage whole."""
    parts = path.replace(os.sep, '/').split('/')
    return '/'.join(parts[:2])


def _percent(counts: collections.Counter[str]) -> float:
    total = counts['num_statements'] + counts['num_branches']
    return 100.0 * (counts['covered_lines'] + counts['covered_branches']) / total if total else 100.0


def summary(page: TextIO, tests: str) -> float:
    """Write :data:`SUMMARY` from ``coverage.json``, the table to ``page`` and the output ``total``; the total.

    ``tests`` is the tests' outcome, which marks a total measured over failing
    tests as partial.

    """
    with open('coverage.json', encoding='utf-8') as file:
        data = json.load(file)
    modules: dict[str, collections.Counter[str]] = collections.defaultdict(collections.Counter)
    for path, info in data['files'].items():
        modules[module(path)].update({name: info['summary'][name] for name in KEYS})
    rows = [[name, counts['num_statements'], counts['missing_lines'], counts['num_branches'],
             counts['num_partial_branches'], round(_percent(counts), DIGITS)]
            for name, counts in sorted(modules.items())]
    total = round(data['totals']['percent_covered'], DIGITS)
    os.makedirs(os.path.dirname(SUMMARY), exist_ok=True)
    with open(SUMMARY, 'w', encoding='utf-8') as file:
        json.dump({'total': total, 'tests': tests, 'modules': rows, 'python': os.environ['PYTHON']}, file)
    status = '' if tests == 'success' else f' -- **tests {tests}**, so this is partial'
    print(f"**Coverage: {total:.2f}%**{status} (Python {os.environ['PYTHON']}, "
          f"`{os.environ['SHA'][:9]}`)", file=page)
    print(file=page)
    print('| Module | Statements | Missed | Branches | Partial | Cover |', file=page)
    print('|---|--:|--:|--:|--:|--:|', file=page)
    for row in rows:
        print('| `{}` | {} | {} | {} | {} | {:.2f}% |'.format(*row), file=page)
    print(file=page)
    print('Per-file detail: the `coverage-html` artifact of this run.', file=page)
    _actions.set_output('total', f'{total:.{DIGITS}f}', required=False)
    return total


def _not_compared(why: str) -> int:
    """Say the total was not compared with the base's, and why; 1, so the gate fails closed."""
    _actions.summary(f'**Coverage not compared with the base:** {why}.')
    _actions.annotate('error', f'Coverage not compared with the base: {why}.')
    return 1


def measures_coverage(checkout: str) -> bool:
    """Whether the coverage leg's command runs in ``checkout``: :data:`False` only without :data:`TEST_DIR`."""
    return os.path.isdir(os.path.join(checkout, TEST_DIR))


def base(checkout: str, total: float) -> int:
    """Measure ``checkout``, the base's, by :data:`BASE_COMMANDS` and compare ``total`` with it; 1 if it dropped.

    Both totals are compared as :func:`summary` reports them, to :data:`DIGITS`
    decimals. Failing tests on the base leave a partial total, compared all the
    same with a warning, so a fix to them is not blocked; no total at all fails.
    A base the leg's command cannot run in (:func:`measures_coverage`) is not
    measured, and passes with a notice. ``BASE_SHA`` names the base.

    """
    sha = os.environ['BASE_SHA'][:9]
    if not measures_coverage(checkout):
        why = f'the base, {sha}, has no {TEST_DIR}/ to run, so it has no total to drop from'
        _actions.summary(f'**Coverage not compared with the base:** {why}.')
        _actions.annotate('notice', f'Coverage not compared with the base: {why}.')
        return 0
    with _actions.group(f'Coverage of the base, {sha}'):
        tests = _coverage(*BASE_COMMANDS[0], cwd=checkout)
        for command in BASE_COMMANDS[1:]:
            status = _coverage(*command, cwd=checkout)
            if status:
                return _not_compared(f'`coverage {command[0]}` exited {status} on the base, {sha}')
    with open(os.path.join(checkout, 'coverage.json'), encoding='utf-8') as file:
        data = json.load(file)
    # NOTE: `coverage json` exits 0 when nothing ran, at 0% over the source's
    # files or 100% over none, so a total with no line run is no total.
    if not data['totals']['covered_lines']:
        return _not_compared(f'nothing of the base, {sha}, was measured')
    measured = round(data['totals']['percent_covered'], DIGITS)
    partial = ''
    if tests:
        partial = ', partial as its tests failed'
        _actions.annotate('warning', f'The base, {sha}, failed its tests, so its total is partial.')
    against = f"the base's {measured:.{DIGITS}f}% (`{sha}`{partial})"
    if total < measured:
        _actions.summary(f'**Coverage dropped:** {total:.{DIGITS}f}%, below {against}.')
        _actions.annotate('error', f"Coverage {total:.{DIGITS}f}% is below the base's {measured:.{DIGITS}f}% ({sha}).")
        return 1
    _actions.summary(f'**No coverage drop:** {total:.{DIGITS}f}% against {against}.')
    return 0


def main(argv: list[str] | None = None) -> int:
    """Report ``part``, or with ``--base`` compare ``TOTAL`` with the base; the exit status."""
    parser = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    parser.add_argument('part', nargs='?', help='the directory the coverage leg uploaded')
    parser.add_argument('--base', metavar='CHECKOUT', help="the base's checkout, to compare TOTAL with")
    args = parser.parse_args(argv)
    if (args.part is None) == (args.base is None):
        parser.error('give either PART or --base')
    if args.base is not None:
        try:
            total = float(os.environ['TOTAL'])
        except (KeyError, ValueError):
            return _not_compared(f"TOTAL is {os.environ.get('TOTAL')!r}, not this pull request's total")
        return base(args.base, total)
    status, tests = gather(args.part)
    if status:
        return status
    below = False
    for command in COMMANDS:
        status = _coverage(*command)
        if status == FAIL_UNDER and command[0] != 'combine':
            below = True
        elif status:
            return status
    with _actions.open_summary() as page:
        total = summary(page, tests)
    if below:
        _actions.summary('', f'**Coverage below the floor:** {total:.{DIGITS}f}% is under '
                             "the coverage configuration's `fail_under`.")
        _actions.annotate('error', f"Coverage {total:.{DIGITS}f}% is below the coverage configuration's fail_under.")
        return FAIL_UNDER
    return 0


if __name__ == '__main__':
    sys.exit(main())
