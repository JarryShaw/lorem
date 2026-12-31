# -*- coding: utf-8 -*-
"""#139: the docs footer links the GitHub repository, with furo's GitHub mark.

:file:`docs/source/conf.py` sets furo's ``footer_icons``, read here from its own
statements for each host's build, and keeps the edit button beside it.
:class:`TestTheRender` builds a scratch furo project with those icons, and skips
without Sphinx and furo. Every test skips in the source distribution, which ships only
the changelog pages of :file:`docs/`. Ported from DictDumper's.

"""

from __future__ import annotations

#: Test tier (#172): reads docs/source/conf.py and builds a scratch furo project, a question about the tree.
__tier__ = 'LATEST'

import ast
import html.parser
import importlib.util
import io
import pathlib
import re
import tempfile
import types
import unittest
from typing import TYPE_CHECKING

from tests.project.test_pages_versions import CONF, READ_THE_DOCS, shipped

if TYPE_CHECKING:
    from typing import Any

#: The repository the footer links.
REPOSITORY = 'https://github.com/JarryShaw/lorem'
HAS_FURO = all(importlib.util.find_spec(name) is not None for name in ('sphinx', 'furo'))
#: An SVG path's outline.
PATH = re.compile(r'<path\b[^>]*\bd="(?P<d>[^"]+)"')

#: The names conf.py binds from the host.
CONF_NAMES = frozenset({
    'READTHEDOCS', 'DOCS_VERSION', 'DOCS_VERSION_TYPE', 'DOCS_GIT_IDENTIFIER', 'LATEST_BRANCH', 'DOCS_TAG',
    'AUTOMATED_RELEASE', 'DOCS_BRANCH', 'REPOSITORY', 'html_theme_options', 'html_sidebars', 'GITHUB_PAGES',
    'ogp_site_url', 'html_baseurl', 'html_css_files', 'READ_THE_DOCS', 'DOCS_RELEASE', 'LATEST_LABEL',
    'DOCS_VERSION_LABEL', 'DOCS_SWITCH', 'DOCS_STABLE', 'html_context',
})


def conf_code() -> types.CodeType:
    """The statements of conf.py that bind one of :data:`CONF_NAMES`, or branch on one."""
    body = []
    for node in ast.parse(pathlib.Path(CONF).read_text(encoding='utf-8')).body:
        targets = {target.id for target in getattr(node, 'targets', []) if isinstance(target, ast.Name)}
        inside = {name.id for name in ast.walk(node) if isinstance(name, ast.Name)}
        if targets & CONF_NAMES or (isinstance(node, ast.If) and inside & CONF_NAMES):
            body.append(node)
    return compile(ast.Module(body=body, type_ignores=[]), str(CONF), 'exec')


def conf_settings(release: str = '1.3.0', **environ: str) -> dict[str, Any]:
    """What those statements set, for ``release`` as ``lorem.__version__`` and ``environ`` as the environment."""
    namespace: dict[str, Any] = {'os': types.SimpleNamespace(environ=environ), 're': re, 'release': release}
    exec(conf_code(), namespace)  # nosec: B102 - conf.py's own statements
    return namespace


def read_the_docs(version: str, kind: str, identifier: str) -> dict[str, str]:
    """The variables Read the Docs sets for building ``version`` from a ``kind`` checked out as ``identifier``."""
    return {'READTHEDOCS': 'True', 'READTHEDOCS_VERSION': version, 'READTHEDOCS_VERSION_TYPE': kind,
            'READTHEDOCS_GIT_IDENTIFIER': identifier, 'READTHEDOCS_CANONICAL_URL': f'{READ_THE_DOCS}{version}/'}


#: Each host's build, the environment it sets and the release it builds: each branch of
#: conf.py's choice of the edit button's branch, and of the version it documents.
HOSTS = (
    ('GitHub Pages', {}, '1.3.0'),
    ('GitHub Pages, a post-release', {}, '1.3.0.post3'),
    ('GitHub Pages, a pre-release', {}, '1.4.0a1'),
    ('Read the Docs stable', read_the_docs('stable', 'branch', 'stable'), '1.3.0'),
    ('Read the Docs latest', read_the_docs('latest', 'branch', 'develop'), '1.4.0a1'),
    ('Read the Docs rtd/<tag> branch', read_the_docs('v1.3.0', 'branch', 'rtd/v1.3.0'), '1.3.0'),
    ('Read the Docs other branch', read_the_docs('feature-x', 'branch', 'feature/x'), '1.4.0a1'),
    ('Read the Docs tag', read_the_docs('v1.3.0.post3', 'tag', 'v1.3.0.post3'), '1.3.0.post3'),
    ('Read the Docs pre-release tag', read_the_docs('v1.4.0a1', 'tag', 'v1.4.0a1'), '1.4.0a1'),
    ('Read the Docs pull request', read_the_docs('172', 'external', '172'), '1.4.0a1'),
    ('Read the Docs unknown type', read_the_docs('v1.3.0', 'unknown', 'v1.3.0'), '1.3.0'),
)


def icons(release: str = '1.3.0', **environ: str) -> list[dict[str, Any]]:
    return conf_settings(release, **environ)['html_theme_options']['footer_icons']


def furo_github_mark() -> str:
    """The outline of the GitHub mark furo's own footer draws on Read the Docs."""
    import furo  # pylint: disable=import-outside-toplevel
    page = (pathlib.Path(furo.__file__).parent / 'theme' / 'furo' / 'page.html').read_text(encoding='utf-8')
    link = page[page.index('aria-label="On GitHub"'):]
    return PATH.search(link)['d']  # type: ignore[index]


class TestTheConf(unittest.TestCase):

    def setUp(self) -> None:
        shipped(CONF)

    def test_every_build_links_the_repository(self) -> None:
        for host, environ, release in HOSTS:
            found = icons(release, **environ)
            with self.subTest(host=host):
                self.assertEqual([{key: value for key, value in icon.items() if key != 'html'} for icon in found],
                                 [{'name': 'GitHub', 'url': REPOSITORY, 'class': ''}])
                self.assertRegex(found[0]['html'], r'(?s)^\s*<svg\b[^>]*\bfill="currentColor".*</svg>\s*$')

    def test_the_edit_button_stays(self) -> None:
        options = conf_settings()['html_theme_options']
        self.assertEqual(options['top_of_page_button'], 'edit')
        self.assertEqual((options['source_repository'], options['source_directory']),
                         (f'{REPOSITORY}/', 'docs/source/'))

    @unittest.skipUnless(HAS_FURO, 'furo is not installed')
    def test_the_mark_is_furos(self) -> None:
        self.assertEqual(PATH.findall(icons()[0]['html']), [furo_github_mark()])


class Footer(html.parser.HTMLParser):
    """Each footer icon's link: its ``aria-label``, URL and the tags inside it."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self.links: list[tuple[str | None, str | None, list[str]]] = []
        self.depth = 0
        self.inside = False
        self.feed(text)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        found = dict(attrs)
        if tag == 'div' and 'icons' in (found.get('class') or '').split():
            self.inside, self.depth = True, 0
        if not self.inside:
            return
        if tag == 'div':
            self.depth += 1
        elif tag == 'a':
            self.links.append((found.get('aria-label'), found.get('href'), []))
        elif self.links:
            self.links[-1][2].append(tag)

    def handle_endtag(self, tag: str) -> None:
        if self.inside and tag == 'div':
            self.depth -= 1
            self.inside = self.depth > 0


@unittest.skipUnless(HAS_FURO, 'furo is not installed')
class TestTheRender(unittest.TestCase):

    def setUp(self) -> None:
        shipped(CONF)

    def test_the_footer_shows_the_mark_linking_the_repository(self) -> None:
        # pylint: disable=import-outside-toplevel
        from sphinx.application import Sphinx
        from sphinx.util.docutils import docutils_namespace
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            src = root / 'src'
            src.mkdir()
            (src / 'conf.py').write_text(f"html_theme = 'furo'\nhtml_theme_options = {{'footer_icons': {icons()!r}}}\n",
                                         encoding='utf-8')
            (src / 'index.rst').write_text('Index\n=====\n\nA page.\n', encoding='utf-8')
            warnings = io.StringIO()
            with docutils_namespace():
                app = Sphinx(str(src), str(src), str(root / 'out'), str(root / 'doctrees'), 'html',
                             confoverrides={'project': 'x'}, status=None, warning=warnings, freshenv=True)
                app.build()
            footer = Footer((root / 'out' / 'index.html').read_text(encoding='utf-8'))
        self.assertEqual(warnings.getvalue(), '')
        self.assertEqual(footer.links, [('GitHub', REPOSITORY, ['svg', 'path'])])


if __name__ == '__main__':
    unittest.main()
