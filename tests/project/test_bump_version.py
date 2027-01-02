# -*- coding: utf-8 -*-
"""#136: :file:`util/bump_version.py` reads the tree, and moves :file:`CITATION.cff`.

Every test but :class:`RepositoryCitationTests` works on scratch files:
:func:`~bump_version.main` is given ``--init`` and ``--citation``, or a copy of
the script runs in a scratch tree, so no test rewrites the checkout running it.
:class:`RepositoryCitationTests` reads the real files and fails when the citation
dates its version otherwise than its changelog entry, or when :file:`SECURITY.md`'s
``current stable`` row names another line, or its 1.4.x row another end date (#208),
as a hand-made bump leaves them; :class:`tests.project.test_packaging.TestCitation`
fails when the citation names another version. The script imports :mod:`packaging`,
so every test of it, and the ``current stable`` check, skips without it. Ported from
DictDumper's.

"""

from __future__ import annotations

#: Test tier (#172): drives util/bump_version.py and reads the citation, and imports nothing from lorem.
__tier__ = 'LATEST'

import ast
import contextlib
import datetime
import importlib.util
import io
import os
import pathlib
import re
import shutil
import subprocess  # nosec: B404
import sys
import tempfile
import unittest
from typing import TYPE_CHECKING
from unittest import mock

from tests._workflows import HAS_YAML, NO_YAML

if TYPE_CHECKING:
    from types import ModuleType

try:
    from packaging.version import Version
except ImportError:  # the test legs install nothing
    Version = None

#: A test needing :mod:`packaging`, which the script imports, skips without it.
needs_packaging = unittest.skipIf(Version is None, 'packaging, which the project-tests and gate jobs install, '
                                                   'is not installed')

ROOT = pathlib.Path(__file__).resolve().parents[2]

#: :file:`util/bump_version.py`.
SCRIPT = ROOT / 'util' / 'bump_version.py'

#: A minimal Citation File Format 1.2.0 document, with two traps: ``cff-version``
#: at column zero, which must never move, and an indented ``version`` belonging to
#: a reference.
FIXTURE = """\
# A comment that has to survive the rewrite.
cff-version: 1.2.0
message: If you use this software, please cite it as below.
title: Fixture
type: software
authors:
  - given-names: Ada
    family-names: Lovelace
license: BSD-3-Clause
version: 1.3.0
date-released: '2023-04-23'
references:
  - type: software
    title: Some Dependency
    version: 9.9.9
"""

#: A module whose ``__version__`` assignment has statements after it, so a
#: rewrite that drops the assignment's terminator joins the next line onto it.
INIT_TAIL = """\
__all__ = ['word', 'sentence', 'paragraph']

# version string
__version__ = '1.3.0'

# A statement after the assignment.
__all__.sort()
"""


def load_source(path: pathlib.Path, name: str) -> ModuleType:
    """Load the script at ``path`` as module ``name``."""
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


#: Its bump runs under a ``__main__`` guard, so loading it writes nothing.
bump_version = None if Version is None else load_source(SCRIPT, 'bump_version')


def utc_today() -> datetime.date:
    return datetime.datetime.now(datetime.timezone.utc).date()


class ScratchMixin:
    """Gives each test a scratch directory."""

    def setUp(self) -> None:
        self.tmp_path = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(prefix='lorem-bump-version-')))

    def write(self, text: str, name: str) -> pathlib.Path:
        path = self.tmp_path / name
        path.write_bytes(text.encode('utf-8'))
        return path


@needs_packaging
class CitationVersionTests(unittest.TestCase):
    """The ``version`` field."""

    def test_the_version_field_moves(self) -> None:
        rewritten = bump_version.plan_citation(FIXTURE, '1.3.0.post1', '2026-12-14')

        self.assertIn('\nversion: 1.3.0.post1\n', rewritten)
        self.assertNotIn('\nversion: 1.3.0\n', rewritten)

    def test_a_version_on_the_first_line_moves(self) -> None:
        rewritten = bump_version.plan_citation('version: 1.3.0\ncff-version: 1.2.0\n', '1.3.0.post1', '2026-12-14')

        self.assertEqual(rewritten, 'version: 1.3.0.post1\ncff-version: 1.2.0\n')

    def test_the_format_version_does_not_move(self) -> None:
        rewritten = bump_version.plan_citation(FIXTURE, '1.3.0.post1', '2026-12-14')

        self.assertIn('\ncff-version: 1.2.0\n', rewritten)

    def test_an_indented_version_belongs_to_its_reference(self) -> None:
        rewritten = bump_version.plan_citation(FIXTURE, '1.3.0.post1', '2026-12-14')

        self.assertIn('\n    version: 9.9.9\n', rewritten)

    def test_a_file_with_no_version_field_is_refused(self) -> None:
        # A space before the colon is valid YAML this rewrite does not read, so it
        # is refused rather than passed over.
        for text in (FIXTURE.replace('version: 1.3.0\n', ''), FIXTURE.replace('version: 1.3.0', 'version : 1.3.0')):
            with self.subTest(text=text):
                with self.assertRaises(bump_version.CitationFieldError) as error:
                    bump_version.plan_citation(text, '1.3.0.post1', '2026-12-14', 'CITATION.cff')
                self.assertEqual(str(error.exception), 'refusing to bump: CITATION.cff has no top-level version field')

    def test_the_refusal_is_a_runtime_error(self) -> None:
        self.assertTrue(issubclass(bump_version.CitationFieldError, RuntimeError))


@needs_packaging
class CitationDateTests(unittest.TestCase):
    """The ``date-released`` field."""

    def test_the_release_date_moves_with_the_version(self) -> None:
        rewritten = bump_version.plan_citation(FIXTURE, '1.3.0.post1', '2026-12-14')

        self.assertIn("\ndate-released: '2026-12-14'\n", rewritten)

    def test_the_release_date_defaults_to_today_in_utc(self) -> None:
        opened = utc_today()
        rewritten = bump_version.plan_citation(FIXTURE, '1.3.0.post1')
        closed = utc_today()

        # Both bounds, so a run straddling UTC midnight does not flake.
        self.assertTrue(any(f"\ndate-released: '{day.isoformat()}'\n" in rewritten for day in (opened, closed)),
                        rewritten)

    def test_a_file_without_a_release_date_does_not_gain_one(self) -> None:
        without = FIXTURE.replace("date-released: '2023-04-23'\n", '')

        rewritten = bump_version.plan_citation(without, '1.3.0.post1', '2026-12-14')

        self.assertNotIn('date-released', rewritten)

    @unittest.skipUnless(HAS_YAML, NO_YAML)
    def test_the_rewritten_fields_load_as_strings(self) -> None:
        import yaml  # pylint: disable=import-outside-toplevel

        loaded = yaml.safe_load(bump_version.plan_citation(FIXTURE, '1.3.0.post1', '2026-12-14'))

        self.assertEqual(loaded['version'], '1.3.0.post1')
        self.assertEqual(loaded['date-released'], '2026-12-14')
        self.assertEqual(loaded['cff-version'], '1.2.0')


@needs_packaging
class CitationFormattingTests(unittest.TestCase):
    """Everything the rewrite leaves as it found it."""

    def test_only_the_two_fields_change(self) -> None:
        rewritten = bump_version.plan_citation(FIXTURE, '1.3.0.post1', '2026-12-14')

        moved = [(a, b) for a, b in zip(FIXTURE.splitlines(), rewritten.splitlines(), strict=True) if a != b]
        self.assertEqual(moved, [
            ('version: 1.3.0', 'version: 1.3.0.post1'),
            ("date-released: '2023-04-23'", "date-released: '2026-12-14'"),
        ])

    def test_each_field_keeps_its_quoting(self) -> None:
        quoted = FIXTURE.replace('version: 1.3.0', "version: '1.3.0'").replace(
            "date-released: '2023-04-23'", 'date-released: "2023-04-23"')

        rewritten = bump_version.plan_citation(quoted, '1.3.0.post1', '2026-12-14')

        self.assertIn("\nversion: '1.3.0.post1'\n", rewritten)
        self.assertIn('\ndate-released: "2026-12-14"\n', rewritten)
        # Unquoted, as CITATION.cff writes its version, a value that starts and ends alike, such as 1.0.0a1,
        # is no quoted one; nor is a bare date.
        bare = FIXTURE.replace('version: 1.3.0', 'version: 1.0.0a1').replace(
            "date-released: '2023-04-23'", 'date-released: 2023-04-23')
        rewritten = bump_version.plan_citation(bare, '1.0.0', '2026-12-14')
        self.assertIn('\nversion: 1.0.0\ndate-released: 2026-12-14\n', rewritten)

    def test_a_trailing_comment_after_a_quoted_value_is_lost_and_the_quoting_kept(self) -> None:
        commented = FIXTURE.replace('version: 1.3.0', 'version: "1.3.0"  # the release').replace(
            "date-released: '2023-04-23'", "date-released: '2023-04-23'  # the day")

        rewritten = bump_version.plan_citation(commented, '1.3.0.post1', '2026-12-14')

        self.assertIn('\nversion: "1.3.0.post1"\ndate-released: \'2026-12-14\'\nreferences:\n', rewritten)

    def test_a_quoted_value_holding_its_own_quote_keeps_its_quotes(self) -> None:
        # YAML doubles a single quote inside a single-quoted scalar and escapes a
        # double one, so the quote can recur before the closing one.
        rows = (
            ("version: '1.3''0'", "\nversion: '1.3.0.post1'\n"),
            ("version: '1.3''0'  # it's quoted", "\nversion: '1.3.0.post1'\n"),
            ('version: "1.3\\"0"  # say "quoted"', '\nversion: "1.3.0.post1"\n'),
        )
        for spelling, wanted in rows:
            with self.subTest(spelling=spelling):
                rewritten = bump_version.plan_citation(
                    FIXTURE.replace('version: 1.3.0', spelling), '1.3.0.post1', '2026-12-14')

                self.assertIn(wanted, rewritten)

    def test_a_bare_value_with_a_quote_in_its_comment_stays_bare(self) -> None:
        # Only a quote opening the value makes it quoted, not one in a comment.
        commented = FIXTURE.replace('version: 1.3.0', 'version: 1.3.0  # "bare"')

        rewritten = bump_version.plan_citation(commented, '1.3.0.post1', '2026-12-14')

        self.assertIn('\nversion: 1.3.0.post1\n', rewritten)

    def test_a_trailing_comment_is_lost(self) -> None:
        # An acknowledged limit: telling it from a ``#`` in a quoted scalar needs
        # the YAML round trip this rewrite avoids.
        commented = FIXTURE.replace('version: 1.3.0', 'version: 1.3.0  # a comment')

        rewritten = bump_version.plan_citation(commented, '1.3.0.post1', '2026-12-14')

        self.assertIn('\nversion: 1.3.0.post1\n', rewritten)

    def test_crlf_endings_and_a_missing_final_newline_survive(self) -> None:
        rewritten = bump_version.plan_citation(FIXTURE.replace('\n', '\r\n'), '1.3.0.post1', '2026-12-14')
        self.assertIn('\r\nversion: 1.3.0.post1\r\n', rewritten)
        self.assertEqual(rewritten.count('\r\n'), rewritten.count('\n'))

        rewritten = bump_version.plan_citation('cff-version: 1.2.0\nversion: 1.3.0', '1.3.0.post1', '2026-12-14')
        self.assertEqual(rewritten, 'cff-version: 1.2.0\nversion: 1.3.0.post1')


@needs_packaging
class VersionBumpTests(unittest.TestCase):
    """:func:`~bump_version.bump`, the version arithmetic."""

    def test_each_counter_goes_up_by_one(self) -> None:
        for current, bumped in (('1.0.0b4', '1.0.0b5'), ('1.0.0a1', '1.0.0a2'), ('1.0.0rc1', '1.0.0rc2'),
                                ('1.0.0.dev1', '1.0.0.dev2'), ('1.3.0.post42', '1.3.0.post43'),
                                ('1.3.0', '1.3.0.post1')):
            with self.subTest(current=current):
                self.assertEqual(bump_version.bump(current), bumped)

    def test_a_development_release_keeps_its_pre_and_post_segments(self) -> None:
        self.assertEqual(bump_version.bump('1.0.0rc1.dev2'), '1.0.0rc1.dev3')
        self.assertEqual(bump_version.bump('1.0.0.post1.dev0'), '1.0.0.post1.dev1')
        self.assertEqual(bump_version.bump('1.0.0rc1.post1.dev2'), '1.0.0rc1.post1.dev3')

    def test_every_dev_bump_sorts_after_its_input(self) -> None:
        for epoch in ('', '1!'):
            for pre in ('', 'a1', 'b2', 'rc1'):
                for post in ('', '.post1'):
                    current = f'{epoch}1.0.0{pre}{post}.dev2'
                    with self.subTest(current=current):
                        self.assertGreater(Version(bump_version.bump(current)), Version(current))

    def test_every_bumped_version_carries_a_non_numeric_suffix(self) -> None:
        # Which is what lets ``version`` stay unquoted in YAML.
        for current in ('1.0.0b4', '1.0.0.dev1', '1.3.0.post42', '1.3.0', '2.0', '3'):
            with self.subTest(current=current):
                self.assertRegex(bump_version.bump(current), r'[a-z]')


class BumpMixin(ScratchMixin):
    """Runs :func:`~bump_version.main` on a scratch module, and a scratch citation file where one is written."""

    def setUp(self) -> None:
        super().setUp()
        self.init = self.write(INIT_TAIL, 'init.py')
        self.citation = self.tmp_path / 'CITATION.cff'

    def args(self, *extra: str) -> list[str]:
        return ['--init', str(self.init), '--citation', str(self.citation), *extra]

    def main(self, *extra: str) -> tuple[int, str, str]:
        """The exit code, standard output and standard error of a run."""
        with contextlib.redirect_stdout(io.StringIO()) as stdout, contextlib.redirect_stderr(io.StringIO()) as stderr:
            code = bump_version.main(self.args(*extra))
        return code, stdout.getvalue(), stderr.getvalue()


@needs_packaging
class InitRewriteTests(BumpMixin, unittest.TestCase):
    """The ``__version__`` rewrite, which keeps every other line."""

    def bump_tail(self, ending: str) -> tuple[bytes, bytes]:
        """Bump :data:`INIT_TAIL`, with ``ending`` terminators, three times."""
        self.init = self.write(INIT_TAIL.replace('\n', ending), 'init.py')
        before = self.init.read_bytes()
        for _ in range(3):
            self.main()
        return before, self.init.read_bytes()

    def test_only_the_assignment_moves(self) -> None:
        for ending in ('\n', '\r\n'):
            with self.subTest(ending=ending):
                before, after = self.bump_tail(ending)

                expected = [f"__version__ = '1.3.0.post3'{ending}".encode('utf-8')
                            if line.startswith(b'__version__') else line
                            for line in before.splitlines(keepends=True)]
                self.assertEqual(after.splitlines(keepends=True), expected)
                ast.parse(after)

    def test_a_missing_final_newline_is_not_added(self) -> None:
        self.init = self.write("# version string\n__version__ = '1.3.0'", 'init.py')

        self.main()

        self.assertEqual(self.init.read_bytes(), b"# version string\n__version__ = '1.3.0.post1'")

    def assertRefused(self, text: str, fragment: str) -> None:
        """Bumping a module holding ``text`` raises naming ``fragment``, and leaves it as it was."""
        self.init = self.write(text, 'init.py')

        with self.assertRaises(RuntimeError) as error:
            self.main()

        self.assertIn(fragment, str(error.exception))
        self.assertEqual(self.init.read_bytes(), text.encode('utf-8'))

    def test_a_rewrite_that_would_not_parse_is_refused(self) -> None:
        # The line rewrite keeps only the first line of a value spanning lines.
        self.assertRefused("__version__ = (\n    '1.3.0'\n)\n", 'would not read back')

    def test_a_rewrite_that_would_not_hold_the_version_is_refused(self) -> None:
        # Not at the start of its line, so the rewrite never reaches it.
        refusal = f'refusing to bump {self.init} to 1.3.0.post1: it would not read back'
        self.assertRefused("__all__ = []; __version__ = '1.3.0'\n", refusal)


@needs_packaging
class VersionReadTests(unittest.TestCase):
    """:func:`~bump_version.read_version`, which reads the module through :mod:`ast`."""

    def read(self, text: str) -> str:
        return bump_version.read_version(text)

    def test_a_plain_assignment_is_read(self) -> None:
        self.assertEqual(self.read(INIT_TAIL), '1.3.0')
        # Beside assignments to an attribute, an item and several names, which assign no __version__.
        self.assertEqual(self.read("import os\nos.sep = '/'\nos.environ['X'] = '1'\nfirst, second = 1, 2\n"
                                   "__version__ = '1.3.0'\n"), '1.3.0')
        # And one naming it among other names.
        self.assertEqual(self.read("__version__ = VERSION = '1.3.0'\n"), '1.3.0')

    def test_the_last_assignment_counts(self) -> None:
        """As on import."""
        self.assertEqual(self.read("__version__ = '1.2.0'\n__version__ = '1.3.0'\n"), '1.3.0')

    def test_a_last_assignment_that_is_no_string_literal_is_refused(self) -> None:
        with self.assertRaisesRegex(RuntimeError, 'not a string literal'):
            self.read("__version__ = '1.3.0'\n__version__ = VERSION\n")

    def test_a_trailing_comment_is_not_read_as_the_version(self) -> None:
        self.assertEqual(self.read("__version__ = '1.3.0.post2'# a comment\n"), '1.3.0.post2')

    def test_a_file_without_the_assignment_is_refused(self) -> None:
        for text in ('# nothing here\n', "def f():\n    __version__ = '1.3.0'\n", '__version_info__ = (1, 3, 0)\n'):
            with self.subTest(text=text):
                with self.assertRaisesRegex(RuntimeError, 'no module-level __version__ assignment'):
                    self.read(text)

    def test_a_number_is_refused(self) -> None:
        with self.assertRaisesRegex(RuntimeError, 'not a string literal'):
            self.read('__version__ = 1.3\n')

    def test_a_name_is_refused(self) -> None:
        with self.assertRaisesRegex(RuntimeError, 'not a string literal'):
            self.read('__version__ = VERSION\n')

    def test_a_file_that_does_not_parse_is_refused(self) -> None:
        with self.assertRaises(SyntaxError):
            self.read("__version__ = '1.3.0'__all__ = []\n")

    def test_the_tree_is_read_not_the_installed_package(self) -> None:
        # An installed lorem elsewhere on sys.path must not answer for the tree.
        init = ROOT / 'lorem' / '__init__.py'
        declared = re.search(r"^__version__ = '([^']+)'", init.read_text(encoding='utf-8'), re.MULTILINE)
        assert declared is not None
        installed = type(sys)('lorem')
        installed.__version__ = '0.0.0'  # type: ignore[attr-defined]
        with mock.patch.dict(sys.modules, {'lorem': installed}):
            with contextlib.redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(bump_version.main(['--print-version']), 0)
        self.assertEqual(stdout.getvalue(), declared.group(1) + '\n')
        self.assertEqual(pathlib.Path(bump_version.INIT).resolve(), init)
        self.assertEqual(pathlib.Path(bump_version.CITATION).resolve(), ROOT / 'CITATION.cff')


@needs_packaging
class BumpRunTests(BumpMixin, unittest.TestCase):
    """:func:`~bump_version.main` over a scratch tree."""

    def setUp(self) -> None:
        super().setUp()
        self.citation = self.write(FIXTURE, 'CITATION.cff')

    def assertUntouched(self, init: str = INIT_TAIL) -> None:
        self.assertEqual(self.init.read_text(encoding='utf-8'), init)
        self.assertEqual(self.citation.read_text(encoding='utf-8'), FIXTURE)

    def test_a_bump_moves_the_version_and_the_citation(self) -> None:
        opened = utc_today()
        self.assertEqual(self.main()[0], 0)
        closed = utc_today()

        self.assertEqual(bump_version.read_version(self.init.read_text(encoding='utf-8')), '1.3.0.post1')
        written = self.citation.read_text(encoding='utf-8')
        self.assertIn('\nversion: 1.3.0.post1\n', written)
        self.assertTrue(any(f"\ndate-released: '{day.isoformat()}'\n" in written for day in (opened, closed)),
                        written)

    def test_the_new_version_is_printed(self) -> None:
        # The run's one line of output, for a caller to read.
        self.assertEqual(self.main()[1], '1.3.0.post1\n')

    def test_a_bump_keeps_each_fields_quoting(self) -> None:
        rows = (
            (("version: '1.3.0'", 'date-released: "2023-04-23"'), ("version: '1.3.0.post1'", 'date-released: "{}"')),
            (('version: "1.3.0"', 'date-released: 2023-04-23'), ('version: "1.3.0.post1"', 'date-released: {}')),
        )
        for (version, released), (moved, dated) in rows:
            with self.subTest(version=version, released=released):
                self.init = self.write(INIT_TAIL, 'init.py')
                self.citation = self.write(FIXTURE.replace('version: 1.3.0', version).replace(
                    "date-released: '2023-04-23'", released), 'CITATION.cff')
                opened = utc_today()
                self.main()
                closed = utc_today()

                written = self.citation.read_text(encoding='utf-8')
                self.assertTrue(any(f'\n{moved}\n{dated.format(day.isoformat())}\n' in written
                                    for day in (opened, closed)), written)

    def test_a_bump_moves_a_version_on_the_first_line(self) -> None:
        self.citation = self.write("version: 1.3.0\ndate-released: '2023-04-23'\n", 'CITATION.cff')

        self.assertEqual(self.main()[0], 0)

        self.assertRegex(self.citation.read_text(encoding='utf-8'),
                         r"^version: 1\.3\.0\.post1\ndate-released: '\d{4}-\d{2}-\d{2}'\n$")

    def test_the_citation_is_read_and_written_untranslated(self) -> None:
        text = FIXTURE.replace('\n', '\r\n')
        self.citation = self.write(text, 'CITATION.cff')

        self.main()

        written = self.citation.read_bytes().decode('utf-8')
        self.assertEqual(written.count('\r\n'), text.count('\r\n'))
        self.assertEqual(written.count('\n'), text.count('\n'))

    def test_an_absent_citation_does_not_stop_the_bump(self) -> None:
        self.citation.unlink()

        code, _, stderr = self.main()

        self.assertEqual(code, 0)
        self.assertIn(f'{self.citation} is absent', stderr)
        self.assertEqual(bump_version.read_version(self.init.read_text(encoding='utf-8')), '1.3.0.post1')
        self.assertFalse(self.citation.exists())

    def test_a_citation_without_a_release_date_is_reported(self) -> None:
        without = FIXTURE.replace("date-released: '2023-04-23'\n", '')
        self.citation = self.write(without, 'CITATION.cff')

        code, _, stderr = self.main()

        self.assertEqual(code, 0)
        self.assertNotIn('date-released', self.citation.read_text(encoding='utf-8'))
        self.assertIn("'date-released:'", stderr)

    def test_print_version_prints_and_writes_nothing(self) -> None:
        code, stdout, _ = self.main('--print-version')

        self.assertEqual(code, 0)
        self.assertEqual(stdout, '1.3.0\n')
        self.assertUntouched()

    def test_a_refused_citation_writes_nothing(self) -> None:
        citation = FIXTURE.replace('version: 1.3.0\n', '')
        self.citation = self.write(citation, 'CITATION.cff')

        with self.assertRaises(RuntimeError):
            self.main()

        self.assertEqual(self.init.read_text(encoding='utf-8'), INIT_TAIL)
        self.assertEqual(self.citation.read_text(encoding='utf-8'), citation)

    def test_a_refused_init_writes_nothing(self) -> None:
        init = "__version__ = (\n    '1.3.0'\n)\n"
        self.init = self.write(init, 'init.py')

        with self.assertRaises(RuntimeError):
            self.main()

        self.assertEqual(self.init.read_text(encoding='utf-8'), init)
        self.assertEqual(self.citation.read_text(encoding='utf-8'), FIXTURE)

    def test_the_script_runs_from_outside_the_checkout(self) -> None:
        result = subprocess.run(  # nosec: B603
            [sys.executable, '-B', str(SCRIPT), *self.args()],
            cwd=self.tmp_path, capture_output=True, text=True, check=False, timeout=60)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, '1.3.0.post1\n')
        self.assertEqual(bump_version.read_version(self.init.read_text(encoding='utf-8')), '1.3.0.post1')

    def test_a_bump_writes_no_conda_build(self) -> None:
        # Create Release sets the conda build number, LOREM_BUILD, so the bump writes none. A copy of the
        # script runs on its defaults in a scratch tree holding a stand-in conda recipe.
        (self.tmp_path / 'util').mkdir()
        shutil.copy(SCRIPT, self.tmp_path / 'util' / 'bump_version.py')
        (self.tmp_path / 'lorem').mkdir()
        init = self.write(INIT_TAIL, 'lorem/__init__.py')
        (self.tmp_path / 'conda' / 'lorem').mkdir(parents=True)
        recipe = self.write("{% set build_number = environ['LOREM_BUILD'] %}\nbuild:\n  number: {{ build_number }}\n",
                            'conda/lorem/meta.yaml')
        before = recipe.read_bytes()

        result = subprocess.run(  # nosec: B603
            [sys.executable, '-B', str(self.tmp_path / 'util' / 'bump_version.py')],
            cwd=self.tmp_path, capture_output=True, text=True, check=False, timeout=60)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(bump_version.read_version(init.read_text(encoding='utf-8')), '1.3.0.post1')
        self.assertEqual(sorted(path.name for path in (self.tmp_path / 'conda').iterdir()), ['lorem'])
        self.assertEqual(sorted(path.name for path in (self.tmp_path / 'conda' / 'lorem').iterdir()), ['meta.yaml'])
        self.assertEqual(recipe.read_bytes(), before)


#: The end date :file:`SECURITY.md`'s 1.4.x row holds until 2.0.0's bump writes it (#208).
PLACEHOLDER = 'YYYY-MM-DD'


def one_year_on(day: datetime.date) -> datetime.date:
    """The date 12 months after ``day``, 28 February for a 29th."""
    try:
        return day.replace(year=day.year + 1)
    except ValueError:
        return day.replace(year=day.year + 1, day=28)


def security_line_problems(security: str, version: str, shipped: str | None, released: str) -> list[str]:
    """What :file:`SECURITY.md`'s 1.4.x row gets wrong for ``version``, dated ``released`` (#208).

    ``shipped`` is 2.0.0's date, or ``None`` while it has no dated entry. Until 2.0.0 is
    dated the row keeps :data:`PLACEHOLDER`, and a final 2.x release is refused; from
    then on, in every release, a pre-release included, the row gives the date 12 months
    after ``shipped``, until a final release on or after that date drops it.
    """
    match = re.fullmatch(r'(\d+)\.\d+(?:\.\d+)*(?P<pre>(?:a|b|rc)\d+)?(?:\.post\d+)?(?P<dev>\.dev\d+)?', version)
    if match is None:
        return [f'{version} is not a version this check reads']
    final = not match.group('pre') and not match.group('dev')
    cells = re.findall(r'^\|\s*1\.4\.x\s*\|\s*✅ until (\S+)\s*\|([^|\n]*)\|$', security, re.MULTILINE)
    if shipped is None:
        if int(match.group(1)) >= 2 and final:
            return [f'{version} is a final 2.x release, and 2.0.0 has no dated changelog entry']
        if [until for until, _ in cells] != [PLACEHOLDER]:
            return [f'2.0.0 is not dated, so the 1.4.x row reads "✅ until {PLACEHOLDER}"']
        return []
    end = one_year_on(datetime.date.fromisoformat(shipped))
    if not cells:
        if not final:
            return [f'{version} is a pre-release, so it keeps the 1.4.x row, which a final release drops']
        if datetime.date.fromisoformat(released) < end:
            return [f'{version}, released {released}, drops the 1.4.x row before its end, {end}']
        return []
    (until, note), = cells
    problems = []
    if until != end.isoformat():
        problems.append(f'the 1.4.x row ends {until}, and 12 months after 2.0.0 ({shipped}) is {end}')
    if note.strip() != 'security fixes only':
        problems.append(f'the 1.4.x row notes "{note.strip()}", not "security fixes only"')
    return problems


class SecurityLineTests(unittest.TestCase):
    """:func:`security_line_problems` on scratch tables (#208)."""

    BEFORE = '| Version | Supported | Notes |\n| 1.4.x | ✅ until YYYY-MM-DD | current stable |\n'
    AFTER = ('| Version | Supported | Notes |\n| 2.0.x | ✅ | current stable |\n'
             '| 1.4.x | ✅ until 2028-01-15 | security fixes only |\n')

    def test_the_placeholder_stands_until_2_0_0_is_dated(self) -> None:
        for version in ('1.4.0', '1.4.1.post2', '2.0.0a1', '2.0.0rc1', '2.0.0.dev3'):
            with self.subTest(version=version):
                self.assertEqual(security_line_problems(self.BEFORE, version, None, '2027-01-15'), [])

    def test_a_release_after_2_0_0_keeps_the_date(self) -> None:
        for version in ('2.0.1.dev1', '2.0.1rc1', '2.1.0a1', '2.1.0', '3.0.0a1'):
            with self.subTest(version=version):
                self.assertEqual(security_line_problems(self.AFTER, version, '2027-01-15', '2027-03-01'), [])
                self.assertNotEqual(security_line_problems(self.BEFORE, version, '2027-01-15', '2027-03-01'), [])

    def test_a_date_before_2_0_0_is_refused(self) -> None:
        self.assertEqual(len(security_line_problems(self.AFTER, '1.4.1', None, '2027-01-15')), 1)

    def test_a_final_2x_release_refuses_the_placeholder(self) -> None:
        for version in ('2.0.0', '2.0.1', '2.1.0.post1'):
            with self.subTest(version=version):
                self.assertNotEqual(security_line_problems(self.BEFORE, version, '2027-01-15', '2027-01-15'), [])

    def test_a_final_2x_release_dates_the_row_12_months_after_2_0_0(self) -> None:
        self.assertEqual(security_line_problems(self.AFTER, '2.0.0', '2027-01-15', '2027-01-15'), [])
        self.assertEqual(len(security_line_problems(self.AFTER, '2.0.0', '2027-01-16', '2027-01-16')), 1)

    def test_a_final_2x_release_needs_2_0_0_dated(self) -> None:
        self.assertEqual(len(security_line_problems(self.AFTER, '2.0.0', None, '2027-01-15')), 1)

    def test_the_row_leaves_only_at_its_end(self) -> None:
        dropped = '| Version | Supported | Notes |\n| 2.0.x | ✅ | current stable |\n'
        self.assertEqual(len(security_line_problems(dropped, '2.0.1', '2027-01-15', '2028-01-14')), 1)
        self.assertEqual(security_line_problems(dropped, '2.1.0', '2027-01-15', '2028-01-15'), [])

    def test_only_a_final_release_drops_the_row(self) -> None:
        dropped = '| Version | Supported | Notes |\n| 2.0.x | ✅ | current stable |\n'
        for version in ('2.1.0a1', '2.1.0rc1', '2.1.0.dev1', '3.0.0b2'):
            with self.subTest(version=version):
                self.assertEqual(len(security_line_problems(dropped, version, '2027-01-15', '2028-06-01')), 1)
        self.assertEqual(security_line_problems(dropped, '2.1.0.post1', '2027-01-15', '2028-06-01'), [])

    def test_a_29_february_ends_on_28_february(self) -> None:
        self.assertEqual(one_year_on(datetime.date(2028, 2, 29)), datetime.date(2029, 2, 28))


class RepositoryCitationTests(unittest.TestCase):
    """The committed :file:`CITATION.cff` dates the packaged version, and :file:`SECURITY.md` names its line."""

    def test_the_citation_dates_its_version_as_the_changelog_does(self) -> None:
        """The commit naming a final release dates its changelog entry with the ``date-released`` it gives."""
        text = (ROOT / 'CITATION.cff').read_text(encoding='utf-8')
        cited = re.search(r'^version:[ \t]*[\'"]?([^\'"\s]+)', text, re.MULTILINE)
        released = re.search(r'^date-released:[ \t]*[\'"]?([^\'"\s]+)', text, re.MULTILINE)
        self.assertIsNotNone(cited, 'no top-level version field in CITATION.cff')
        self.assertIsNotNone(released, 'no top-level date-released field in CITATION.cff')
        assert cited is not None and released is not None
        entry = ROOT / 'docs' / 'source' / 'changelog' / f'{cited.group(1)}.rst'
        if not entry.is_file():
            self.skipTest(f'{cited.group(1)} has no changelog page, so there is no entry to compare the date with')
        title = entry.read_text(encoding='utf-8').partition('\n')[0]
        self.assertEqual(title, f'{cited.group(1)} -- {released.group(1)}',
                         f'CITATION.cff dates {cited.group(1)} {released.group(1)}, and its changelog entry otherwise')

    @needs_packaging
    def test_security_names_the_packaged_line_current_stable(self) -> None:
        """SECURITY.md's ``current stable`` row names the ``X.Y.x`` line of ``__version__``."""
        security = ROOT / 'SECURITY.md'
        if not security.is_file():
            self.skipTest('SECURITY.md is not shipped in the source distribution')
        init = (ROOT / 'lorem' / '__init__.py').read_text(encoding='utf-8')
        declared = re.search(r"^__version__ = '([^']+)'", init, re.MULTILINE)
        assert declared is not None
        version = Version(declared.group(1))
        if version.is_prerelease:
            self.skipTest(f'{version} is a pre-release, whose line is stable only from its final release')
        rows = re.findall(r'^\|\s*(\S+)\s*\|[^|\n]*\|\s*current stable\s*\|$', security.read_text(encoding='utf-8'),
                          re.MULTILINE)
        self.assertEqual(rows, [f'{version.major}.{version.minor}.x'], 'SECURITY.md names another current stable line')

    def test_security_dates_the_1_4_line_once_2_0_0_ships(self) -> None:
        """SECURITY.md's 1.4.x row ends 12 months after 2.0.0, from its final release on (#208)."""
        security = ROOT / 'SECURITY.md'
        if not security.is_file():
            self.skipTest('SECURITY.md is not shipped in the source distribution')
        init = (ROOT / 'lorem' / '__init__.py').read_text(encoding='utf-8')
        declared = re.search(r"^__version__ = '([^']+)'", init, re.MULTILINE)
        citation = (ROOT / 'CITATION.cff').read_text(encoding='utf-8')
        released = re.search(r'^date-released:[ \t]*[\'"]?([^\'"\s]+)', citation, re.MULTILINE)
        assert declared is not None and released is not None
        entry = ROOT / 'docs' / 'source' / 'changelog' / '2.0.0.rst'
        title = entry.read_text(encoding='utf-8').partition('\n')[0] if entry.is_file() else ''
        shipped = re.fullmatch(r'2\.0\.0 -- (\d{4}-\d{2}-\d{2})', title)
        self.assertEqual(security_line_problems(security.read_text(encoding='utf-8'), declared.group(1),
                                                shipped and shipped.group(1), released.group(1)), [])


if __name__ == '__main__':
    unittest.main()
