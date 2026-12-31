# -*- coding: utf-8 -*-
"""#166: Unit Tests' ``platforms`` job reads the tree with LF line endings, as the other legs do.

Ported from DictDumper#434. The Windows image's Git checks text out with CRLF,
which :file:`.gitattributes`' ``* text=auto`` leaves to it, so the job sets LF
before the checkout, and runs every ``run:`` in bash, Windows' default being
PowerShell. Which of its lines run under the cap is
:mod:`tests.project.test_file_size_caps`'s, and that it gates nothing is
:mod:`tests.project.test_ci_workflows`'.

The source distribution does not ship :file:`.github/`, so these skip there, as
they do without PyYAML.

"""

import unittest

from tests.project.test_ci_workflows import needs_tree, needs_yaml, steps, workflow


@needs_tree
@needs_yaml
class TestTheJob(unittest.TestCase):
    """The ``platforms`` job of :file:`.github/workflows/unit-tests.yml`."""

    def setUp(self):
        self.steps = steps(workflow('unit-tests.yml')['jobs']['platforms'])

    def test_lf_line_endings_come_before_the_checkout(self):
        eol, checkout = self.steps[:2]
        self.assertEqual(eol['name'], 'Keep LF line endings')
        self.assertEqual(eol['run'].splitlines(), ['git config --global core.autocrlf false',
                                                   'git config --global core.eol lf'])
        self.assertTrue(checkout['uses'].startswith('actions/checkout@'), checkout)
        self.assertEqual(checkout['with'], {'persist-credentials': False})

    def test_every_run_is_bash(self):
        runs = [step for step in self.steps if 'run' in step]
        self.assertEqual([step['name'] for step in runs], ['Keep LF line endings', 'Run unit tests'])
        for step in runs:
            with self.subTest(step=step['name']):
                self.assertEqual(step.get('shell'), 'bash')


if __name__ == '__main__':
    unittest.main()
