# -*- coding: utf-8 -*-
"""#137: every commit type :file:`CONTRIBUTING.md` allows has a box in the pull request template.

:file:`CONTRIBUTING.md` lists the ``type`` prefixes a commit subject may carry, and
:file:`.github/PULL_REQUEST_TEMPLATE.md` asks the contributor to tick the one their
subject carries, so a type missing from either side leaves a pull request with
nothing true to tick. Ported from DictDumper's, itself from PyPCAPKit's pin of the
same name.

:class:`TestContributingLinks`: the templates link :file:`CONTRIBUTING.md` on
``main``, as PyPCAPKit's do, at a heading it has.

The source distribution ships neither file, so there these checks skip.

"""

from __future__ import annotations

#: Test tier (#172): reads CONTRIBUTING.md and the .github/ templates, a question about the tree.
__tier__ = 'LATEST'

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
CONTRIBUTING = ROOT / 'CONTRIBUTING.md'
TEMPLATE = ROOT / '.github' / 'PULL_REQUEST_TEMPLATE.md'
#: An absolute link to :file:`CONTRIBUTING.md` on a branch, its anchor optional.
LINK = re.compile(r'https://github\.com/JarryShaw/lorem/(?:blob|tree)/(?P<ref>[^/\s)]+)/CONTRIBUTING\.md'
                  r'(?:#(?P<anchor>[^\s)]*))?')


def shipped(*paths: pathlib.Path) -> None:
    """Skip the caller where one of ``paths`` is missing, as in the source distribution."""
    for path in paths:
        if not path.exists():
            raise unittest.SkipTest(f'{path.relative_to(ROOT).as_posix()} is not shipped in the source distribution')


def contributing_types() -> list[str]:
    """The types :file:`CONTRIBUTING.md`'s "``type`` is one of ..." sentence lists, or ``[]``."""
    text = ' '.join(CONTRIBUTING.read_text(encoding='utf-8').split())
    match = re.search(r'`type` is one of (.*?) —', text)
    return re.findall(r'`([a-z]+)`', match.group(1)) if match else []


def template_types() -> list[str]:
    """The commit types the template's boxes offer, in order."""
    return re.findall(r'^- \[ \] `([a-z]+)` — ', TEMPLATE.read_text(encoding='utf-8'), re.MULTILINE)


def anchors(text: str) -> set[str]:
    """The anchors GitHub gives the Markdown headings of ``text``, outside fenced blocks."""
    found: set[str] = set()
    fenced: bool = False
    for line in text.splitlines():
        if line.startswith('```'):
            fenced = not fenced
            continue
        match = None if fenced else re.match(r'#{1,6} (.+?)\s*#*$', line)
        if match is None:
            continue
        slug = re.sub(r'[^\w\- ]', '', match.group(1).lower()).replace(' ', '-')
        count = sum(1 for anchor in found if anchor == slug or re.fullmatch(rf'{re.escape(slug)}-\d+', anchor))
        found.add(f'{slug}-{count}' if count else slug)
    return found


class TestCommitTypes(unittest.TestCase):

    def setUp(self) -> None:
        shipped(CONTRIBUTING, TEMPLATE)

    def test_every_contributing_type_has_a_template_box(self) -> None:
        """Each type :file:`CONTRIBUTING.md` lists is tickable, and nothing else is."""
        listed = contributing_types()
        self.assertGreaterEqual(len(listed), 9, f'only {listed!r} parsed out of CONTRIBUTING.md\'s '
                                                '"`type` is one of ..." sentence; the comparison would pass vacuously')
        self.assertEqual(sorted(template_types()), sorted(listed),
                         "the pull request template's commit-type boxes differ from the types CONTRIBUTING.md lists")

    def test_the_format_is_type_and_scope(self) -> None:
        """The format block is ``type(scope): ...``, not the generated guide's ``subsystem:`` one."""
        text = CONTRIBUTING.read_text(encoding='utf-8')
        self.assertIn('type(scope): what changed (#issue)', text)
        self.assertNotIn('subsystem: what changed', text)
        self.assertNotIn('gaocegege/maintainer', text)


class TestContributingLinks(unittest.TestCase):

    def setUp(self) -> None:
        shipped(CONTRIBUTING, TEMPLATE)
        templates = [TEMPLATE, *sorted((ROOT / '.github' / 'ISSUE_TEMPLATE').glob('*'))]
        self.links = [(path.relative_to(ROOT).as_posix(), match) for path in templates
                      for match in LINK.finditer(path.read_text(encoding='utf-8'))]
        self.assertGreaterEqual(len(self.links), 3, 'the pull request template does not link CONTRIBUTING.md\'s '
                                                    'coding style, changelog and commit format sections')

    def test_every_link_targets_main(self) -> None:
        for path, link in self.links:
            with self.subTest(path=path, link=link.group(0)):
                self.assertEqual(link.group('ref'), 'main')

    def test_every_anchor_is_a_heading(self) -> None:
        headings = anchors(CONTRIBUTING.read_text(encoding='utf-8'))
        for path, link in self.links:
            with self.subTest(path=path, link=link.group(0)):
                self.assertIn(link.group('anchor') or '', headings | {''})


class TestAnchors(unittest.TestCase):

    def test_they_follow_githubs_rule(self) -> None:
        self.assertEqual(anchors('# A Title\n## A `code` heading, too\n```\n# not a heading\n```\n## A Title\n'),
                         {'a-title', 'a-code-heading-too', 'a-title-1'})


if __name__ == '__main__':
    unittest.main()
