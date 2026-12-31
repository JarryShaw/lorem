# -*- coding: utf-8 -*-
"""#139: the watchdog :file:`docs/source/conf.py` arms on a Read the Docs build.

Read the Docs saves a command's output only when the command exits, so a build it
kills at its 900 s limit logs nothing of Sphinx. Armed, the watchdog prints every
thread's stack and exits first, so the log ends where the build stalled.

* :class:`ArmedTests` -- :file:`conf.py` arms it on Read the Docs alone, with a
  bound under that limit, ahead of every import that could stall, read by AST.
  :mod:`tests.project.test_docs_footer_github_unit` runs the statements of
  :file:`conf.py` that read the host with ``READTHEDOCS`` set, and the arming is not
  among them.
* :class:`FiresTests` -- :file:`conf.py`'s arming, its bound cut to seconds, run in
  a child whose output is one pipe, as Read the Docs captures it: a stalled child
  exits with every thread's stack after what it printed. The Sphinx test needs
  Sphinx, and skips without it.

The source distribution ships only the changelog pages of :file:`docs/`, so there
every test skips. Ported from DictDumper's.

"""

from __future__ import annotations

#: Test tier (#172): reads docs/source/conf.py and runs its arming in a child, a question about the tree.
__tier__ = 'LATEST'

import ast
import importlib.util
import math
import os
import subprocess  # nosec: B404 - runs this interpreter on generated scripts
import sys
import tempfile
import textwrap
import time
import unittest

from tests.project.test_docs_footer_github_unit import conf_code
from tests.project.test_pages_versions import CONF, shipped

#: Read the Docs' build time limit, in seconds, which the bound must beat.
LIMIT = 900
#: What faulthandler prints ahead of the stacks once the bound passes.
TIMEOUT = 'Timeout ('
#: The bound a script child runs with, in seconds, in place of conf.py's.
BOUND = 1
#: The bound a Sphinx child runs with: Sphinx loads its built-in extensions between
#: conf.py's arming and the stall, which takes seconds on a loaded runner.
SPHINX_BOUND = 15 * BOUND
#: How long a stalled child blocks, far past either bound: without the watchdog it
#: would exit 0 after this, with no stack.
STALL = 4 * SPHINX_BOUND
HAS_SPHINX = importlib.util.find_spec('sphinx') is not None
NO_SPHINX = 'Sphinx, from the docs extra, is not installed'


def module() -> tuple[str, list[ast.stmt]]:
    """The text of :file:`conf.py`, and its statements at module level."""
    shipped(CONF)
    with open(CONF, encoding='utf-8') as file:
        text = file.read()
    return text, ast.parse(text).body


def arms(node: ast.AST) -> bool:
    """Whether *node* calls ``faulthandler.dump_traceback_later`` anywhere."""
    return any(isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
               and call.func.attr == 'dump_traceback_later'
               and isinstance(call.func.value, ast.Name) and call.func.value.id == 'faulthandler'
               for call in ast.walk(node))


def arming() -> tuple[str, int, ast.If]:
    """The text of :file:`conf.py`, and the position and node of the one module-level ``if`` arming the watchdog."""
    text, body = module()
    found = [(index, node) for index, node in enumerate(body) if arms(node)]
    if len(found) != 1 or not isinstance(found[0][1], ast.If):
        raise AssertionError(f'conf.py arms the watchdog in {len(found)} module-level statements, '
                             'not in one if statement')
    return text, found[0][0], found[0][1]


def armed_call(node: ast.AST) -> ast.Call:
    """The ``dump_traceback_later`` call in *node*."""
    return next(call for call in ast.walk(node) if isinstance(call, ast.Call) and arms(call))


def bounded_by_name(call: ast.Call) -> bool:
    """Whether *call* takes its bound from ``BUILD_WATCHDOG``, which a child can cut short."""
    return bool(call.args) and isinstance(call.args[0], ast.Name) and call.args[0].id == 'BUILD_WATCHDOG'


def assigned(name: str) -> object:
    """The literal value :file:`conf.py` assigns to *name* at module level."""
    found = [ast.literal_eval(node.value) for node in module()[1] if isinstance(node, ast.Assign)
             and any(isinstance(target, ast.Name) and target.id == name for target in node.targets)]
    if len(found) != 1:
        raise AssertionError(f'conf.py assigns {name} {len(found)} times, not once')
    return found[0]


def child(body: str, bound: int) -> str:
    """A script running :file:`conf.py`'s arming with *bound* as its bound, then *body*."""
    text, _, node = arming()
    if not bounded_by_name(armed_call(node)):
        raise AssertionError('conf.py arms the watchdog with no BUILD_WATCHDOG to cut short')
    return (f'import faulthandler, os\nBUILD_WATCHDOG = {bound!r}\n'
            f'{ast.get_source_segment(text, node)}\n{textwrap.dedent(body)}')


def run(args: list[str], *, on_read_the_docs: bool, cwd: str) -> dict[str, object]:
    """Run *args*, stdout and stderr on one pipe, and return its output, exit code and duration."""
    env = {key: value for key, value in os.environ.items() if key != 'READTHEDOCS'}
    if on_read_the_docs:
        env['READTHEDOCS'] = 'True'
    start = time.monotonic()
    done = subprocess.run(args, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,  # nosec: B603
                          timeout=STALL * 2, check=False)
    return {'output': done.stdout.decode('utf-8', 'replace'), 'returncode': done.returncode,
            'seconds': time.monotonic() - start}


def stalled() -> str:
    """A script body that prints, then stalls with a second thread blocked too."""
    return f'''
import threading, time
print('before the stall', flush=True)
threading.Thread(target=threading.Event().wait, daemon=True).start()
def stall():
    time.sleep({STALL})
stall()
'''


class ArmedTests(unittest.TestCase):

    def test_it_is_armed_on_read_the_docs_alone(self) -> None:
        text, _, node = arming()
        self.assertIn('READTHEDOCS', ast.get_source_segment(text, node.test) or '',
                      'armed off Read the Docs too, where a build has no time limit to beat')
        keywords = {keyword.arg: keyword.value for keyword in armed_call(node).keywords}
        self.assertIn('exit', keywords, 'a dump with no exit is lost with the rest when the build is killed')
        self.assertIs(ast.literal_eval(keywords['exit']), True)

    def test_the_bound_fires_before_the_limit(self) -> None:
        bound = assigned('BUILD_WATCHDOG')
        self.assertIn(type(bound), (int, float), 'faulthandler takes the bound in seconds')
        self.assertTrue(math.isfinite(bound) and bound > 0, f'BUILD_WATCHDOG = {bound!r} bounds nothing')
        self.assertLess(bound, LIMIT, 'Read the Docs kills the build first, and its log keeps nothing')
        self.assertTrue(bounded_by_name(armed_call(arming()[2])), 'the bound is not BUILD_WATCHDOG')

    def test_it_is_armed_ahead_of_every_other_import(self) -> None:
        text, position, _ = arming()
        late = [ast.get_source_segment(text, node) for node in module()[1][:position]
                if isinstance(node, (ast.Import, ast.ImportFrom))
                and not all((alias.name if isinstance(node, ast.Import) else node.module or '').split('.')[0]
                            in sys.stdlib_module_names for alias in node.names)]
        self.assertEqual(late, [], 'imported before the watchdog is armed, so a stall there goes unlogged')

    def test_the_footer_tests_never_arm_it(self) -> None:
        arming()
        self.assertNotIn('dump_traceback_later', conf_code().co_names,
                         'test_docs_footer_github_unit would arm it inside the suite, which it kills once the '
                         'bound passes')


class FiresTests(unittest.TestCase):

    def setUp(self) -> None:
        self.tmp = self.enterContext(tempfile.TemporaryDirectory(prefix='lorem-139-'))

    def script(self, text: str) -> str:
        path = os.path.join(self.tmp, 'stalled.py')
        with open(path, 'w', encoding='utf-8') as file:
            file.write(text)
        return path

    def test_a_stalled_build_prints_every_stack_and_exits(self) -> None:
        done = run([sys.executable, self.script(child(stalled(), BOUND))], on_read_the_docs=True, cwd=self.tmp)
        output = str(done['output'])
        self.assertEqual(done['returncode'], 1, output)
        self.assertLess(done['seconds'], STALL, output)
        self.assertIn(TIMEOUT, output)
        self.assertLess(output.index('before the stall'), output.index(TIMEOUT), output)
        self.assertIn('in stall', output)
        self.assertGreaterEqual(output.count('most recent call first'), 2, 'not every thread was dumped')

    def test_off_read_the_docs_it_is_not_armed(self) -> None:
        # Past the bound, so an armed watchdog would fire inside the sleep.
        body = f'import time\ntime.sleep({3 * BOUND})\n'
        done = run([sys.executable, self.script(child(body, BOUND))], on_read_the_docs=False, cwd=self.tmp)
        self.assertEqual(done['returncode'], 0, done['output'])
        self.assertNotIn(TIMEOUT, str(done['output']))

    @unittest.skipUnless(HAS_SPHINX, NO_SPHINX)
    def test_sphinx_output_ahead_of_the_stall_is_kept(self) -> None:
        src = os.path.join(self.tmp, 'src')
        os.mkdir(src)
        with open(os.path.join(src, 'index.rst'), 'w', encoding='utf-8') as file:
            file.write('Index\n=====\n')
        conf = child(f'''
import time
def stall(app):
    time.sleep({STALL})
def setup(app):
    app.connect('builder-inited', stall)
''', SPHINX_BOUND)
        with open(os.path.join(src, 'conf.py'), 'w', encoding='utf-8') as file:
            file.write(conf)
        done = run([sys.executable, '-m', 'sphinx', '-T', '-b', 'html', '-D', 'html_theme=basic', src,
                    os.path.join(self.tmp, 'out')], on_read_the_docs=True, cwd=src)
        output = str(done['output'])
        self.assertEqual(done['returncode'], 1, output)
        self.assertLess(output.index('Running Sphinx v'), output.index(TIMEOUT), output)
        self.assertIn('in stall', output)


if __name__ == '__main__':
    unittest.main()
