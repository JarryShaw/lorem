# -*- coding: utf-8 -*-
"""The last step of every KTLO matrix job: one warning per failed step (#137, PyPCAPKit#1672).

Each step that can fail on a KTLO leg carries an ``id`` and a
``continue-on-error`` that holds on that leg, so its failure leaves the job, and
``Required checks passed``, at success. This script makes the failure visible
again. The ``KTLO summary`` steps of :file:`.github/workflows/unit-tests.yml`'s
``test-ktlo`` job and :file:`.github/workflows/python-compatibility.yml`'s
``compatibility`` job run::

    python3 util/leg_summary.py ktlo

with ``LEG``, the leg's display name, and ``STEPS``, ``${{ toJSON(steps) }}``, in
the environment. ``STEPS`` holds each earlier step with an ``id``, and its
``outcome`` is the step's result before ``continue-on-error`` applied. For each
step whose ``outcome`` is ``failure``, in the order ``STEPS`` lists them, it writes
one ``::warning`` annotation to standard output and one line to
``$GITHUB_STEP_SUMMARY``. With none, it says so and writes nothing else.

``python3`` is the leg's own interpreter where its setup-python succeeded, the
image's where it failed, and a container leg's image's, Python 3.5 or 3.6, so
this script and :file:`util/_actions.py` keep to what 3.5 parses and runs. It
exits 0 unless ``STEPS`` is not the JSON the runner writes, or the tier is
unknown.

"""

import argparse
import collections
import json
import os
import sys

try:  # run as `python util/<script>.py`, with util/ first on sys.path
    import _actions
except ImportError:  # imported as util.<script>, or loaded by path, from the repository root
    from util import _actions

__all__ = ['REASONS', 'failed_steps', 'main']

#: Why each tier's warning says the job still succeeds, by the tier's argument.
REASONS = {
    'ktlo': 'KTLO legs never block (#132), so this job still succeeds',
}


def failed_steps(steps: 'dict') -> 'list':
    """The ``id`` of each step in ``steps``, ``toJSON(steps)`` parsed, whose ``outcome`` is ``failure``.

    A step with a second attempt, ``<id>-retry``, is left out, since that attempt reports for it.

    """
    return [key for key, value in steps.items()
            if value['outcome'] == 'failure' and '{}-retry'.format(key) not in steps]


def main(argv: 'object' = None) -> 'int':
    """Report each failed step of the leg ``$LEG`` from ``$STEPS``; the exit status."""
    parser = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    parser.add_argument('tier', choices=sorted(REASONS), help='the tier of the leg, which words the warning')
    args = parser.parse_args(argv)  # type: ignore[arg-type]

    leg = os.environ['LEG']
    # Python 3.5's dict keeps no order, and the steps are reported in the runner's.
    failed = failed_steps(json.loads(os.environ['STEPS'], object_pairs_hook=collections.OrderedDict))
    if not failed:
        print('{}: no step failed.'.format(leg))
        return 0
    # The runner splits an annotation's properties on `,`, so the title's are escaped;
    # nothing else is.
    title = leg.replace(',', '%2C')
    with _actions.open_summary() as summary:  # type: ignore[attr-defined]
        for step in failed:
            _actions.annotate('warning', "{}; see the {} step's log.".format(REASONS[args.tier], step),
                              title='{} failed on {}'.format(step, title), escape=False)
            print('- {}: step `{}` failed; non-blocking, so this job still succeeds.'.format(leg, step),
                  file=summary)
    return 0


if __name__ == '__main__':
    sys.exit(main())
