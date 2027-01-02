# -*- coding: utf-8 -*-
"""#159: the README, the logo and the dotfiles, in DictDumper's form, read as text.

* :class:`TestTheLogo` -- the README opens with the logo, centred and 160 px wide, above its title, and the
  docs show the same SVG in the sidebar and its PNG export as the favicon (DictDumper #579).
* :class:`TestTheReadmeLinks` -- each README image is a raw URL on ``main`` with alt text, each link is
  absolute, one to a file of this repository is on ``main``, and either names a file in the tree, as PyPI
  resolves no relative link and should show released files (DictDumper #272, #291). A link into the
  documentation names a page it has, and a fragment, here or from another page, a heading the README has.
* :class:`TestTheReadmeFacts` -- the README installs the project by its distribution name and keeps its
  *Troubleshooting* (#142), states the ``requires-python`` floor, lists each public name with its
  parameters as the modules of :file:`lorem/` define them, says ``word_range`` bounds each clause of a sentence,
  and shows a seeded call printing what the same call's docstring example shows, which the doctests check.
* :class:`TestTheDotfiles` -- :file:`.editorconfig` has the sections of DictDumper's that apply here, and
  :file:`.gitignore` ignores the environments and editor state DictDumper's does, but no tracked file.

Nothing here imports :mod:`lorem`, which is read with :mod:`ast`. The source distribution ships the README,
:file:`pyproject.toml` and the package but not the other files, so a check of one skips there, naming it,
and fails a checkout missing it.

"""

import ast
import doctest
import os
import pathlib
import re
import shutil
import subprocess  # nosec: B404
import unittest
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parents[2]
README = ROOT / 'README.md'
PACKAGE = ROOT / 'lorem'
PYPROJECT = ROOT / 'pyproject.toml'
DOCS = ROOT / 'docs' / 'source'
CONF = DOCS / 'conf.py'
EDITORCONFIG = ROOT / '.editorconfig'
GITIGNORE = ROOT / '.gitignore'

#: Where a README image is served from: this repository's ``main``, raw.
RAW = 'https://raw.githubusercontent.com/JarryShaw/lorem/main/'
#: Where the documentation is served, whose API pages the README links each public name into.
SITE = 'https://jarryshaw.github.io/lorem/'
#: The logo, and its PNG export, by path.
LOGO = 'docs/Lorem.svg'
FAVICON = 'docs/Lorem.png'

#: A fenced code block, of backticks or tildes.
FENCE = re.compile(r'^(?P<mark>`{3,}|~{3,})[^\n]*\n.*?^(?P=mark)[ \t]*$', re.M | re.S)
#: A Python fence, and the quoted output shown after it, as ``tests/project/test_readme_examples.py`` reads them.
PYTHON = re.compile(r'^```python\n(?P<code>.*?)^```\n(?:\n(?P<shown>(?:> [^\n]*\n)+))?', re.M | re.S)
#: An ATX heading, capturing its level and its text.
HEADING = re.compile(r'^(?P<level>#{1,6})[ \t]+(?P<text>.+?)[ \t]*$', re.M)
#: A Markdown image, capturing its alt text and its URL ahead of any title.
IMAGE = re.compile(r'!\[(?P<alt>[^\]]*)\]\((?P<url>[^)\s]+)(?:\s[^)]*)?\)')
#: A Markdown link or image, whose text may hold one bracketed level, capturing its URL ahead of any title.
LINK = re.compile(r'(?P<bang>!?)\[(?:[^\[\]]|\[[^\[\]]*\])*\]\((?P<url>[^)\s]+)(?:\s[^)]*)?\)')
#: An HTML ``<img>`` or ``<a>`` tag, and one of its attributes, its value in double quotes, single quotes or none.
TAG = re.compile(r'<(?P<tag>img|a)\b(?P<attributes>[^>]*)>', re.I)
ATTRIBUTE = re.compile(r'''(?P<name>[^\s"'>/=]+)\s*=\s*'''
                       r'''(?:"(?P<double>[^"]*)"|'(?P<single>[^']*)'|(?P<bare>[^\s"'=<>`]+))''')
#: A link reference definition, which the checks here do not follow.
DEFINITION = re.compile(r'^ {0,3}\[(?!\^)[^\]]+\]:', re.M)
#: A link to a file of this repository, capturing the branch and the path.
REPOSITORY = re.compile(r'https://(?:github\.com/JarryShaw/lorem/(?:blob|tree|raw)|'
                        r'raw\.githubusercontent\.com/JarryShaw/lorem)/(?P<ref>[^/?#]+)/(?P<path>[^?#]*)')
#: A row of the README's table of public names: the name, its link, and its parameters.
ROW = re.compile(r'^\| \[`(?P<name>\w+)(?P<call>\(\))?`\]\((?P<url>[^)\s]+)\) \|[^|\n]*\| `(?P<parameters>[^`]*)` \|$',
                 re.M)

#: Whether this tree is a source distribution, which carries ``PKG-INFO`` at its root where a checkout never does.
SDIST = (ROOT / 'PKG-INFO').is_file()


def shipped(path):
    """Skip the caller in a source distribution leaving ``path`` out; fail a checkout without it."""
    if path.exists():
        return
    name = path.relative_to(ROOT).as_posix()
    if SDIST:
        raise unittest.SkipTest('{} is not shipped in the source distribution'.format(name))
    raise AssertionError('{} is missing'.format(name))


def read(path):
    """The text of ``path``, once :func:`shipped` has passed it."""
    shipped(path)
    return path.read_text(encoding='utf-8')


def prose(text):
    """``text`` with its fenced code blocks blanked, so only what Markdown renders as links is read."""
    return FENCE.sub('', text)


def attributes(tag):
    """The attributes of the tag ``tag`` holds, by lowercase name."""
    found = {}
    for match in ATTRIBUTE.finditer(tag):
        value = [value for value in match.group('double', 'single', 'bare') if value is not None][0]
        found[match.group('name').lower()] = value
    return found


def images(text):
    """Each image in ``text``, Markdown or HTML, as its alt text and its URL."""
    found = [(match.group('alt'), match.group('url')) for match in IMAGE.finditer(text)]
    for match in TAG.finditer(text):
        if match.group('tag').lower() == 'img':
            values = attributes(match.group('attributes'))
            found.append((values.get('alt', ''), values.get('src', '')))
    return found


def links(text):
    """Each link in ``text``, Markdown or HTML, by its URL."""
    found = [match.group('url') for match in LINK.finditer(text) if not match.group('bang')]
    for match in TAG.finditer(text):
        if match.group('tag').lower() == 'a':
            found.append(attributes(match.group('attributes')).get('href', ''))
    return found


def slugs(text):
    """The fragment GitHub gives each heading of ``text``, by heading level."""
    found = {}
    for match in HEADING.finditer(prose(text)):
        slug = re.sub(r'[^\w\- ]', '', match.group('text').strip().lower()).replace(' ', '-')
        found[slug] = len(match.group('level'))
    return found


def page_module(page):
    """The module ``page``, a docname under :file:`docs/source/lorem/`, documents: its ``index`` the package (#220)."""
    return re.sub(r'\.index\Z', '', page.replace('/', '.'))


def module_page(module):
    """The docname of the page documenting ``module``: ``lorem/index`` for the package itself (#220)."""
    return module.replace('.', '/') + ('' if '.' in module else '/index')


def normalised(text):
    """``text`` with its whitespace collapsed, as :data:`doctest.NORMALIZE_WHITESPACE` compares it."""
    return ' '.join(text.split())


def literal(text, name):
    """The literal ``text`` assigns to ``name`` on one line of its own, or ``None``."""
    match = re.search(r'^{}[ \t]*=[ \t]*(.+?)[ \t]*$'.format(re.escape(name)), text, re.M)
    return None if match is None else ast.literal_eval(match.group(1))


def project_field(name):
    """The string :file:`pyproject.toml`'s ``[project]`` table gives ``name``."""
    table = read(PYPROJECT).split('\n[project]\n', 1)[1].split('\n[', 1)[0]
    return re.search(r'^{} = "([^"]*)"$'.format(re.escape(name)), table, re.M).group(1)


class TestTheLogo(unittest.TestCase):
    """The logo opens the README, sits in the docs sidebar and is the favicon (DictDumper #579)."""

    def setUp(self):
        self.text = read(README)

    def test_the_readme_opens_with_the_centred_logo(self):
        first = self.text.lstrip('\n').split('\n', 1)[0]
        match = re.fullmatch(r'<p align="center">(<img\b[^>]*>)</p>', first)
        self.assertIsNotNone(match, 'open the README with <p align="center"><img ...></p>')
        values = attributes(match.group(1))
        self.assertEqual(values.get('src'), RAW + LOGO)
        self.assertEqual(values.get('width'), '160')
        self.assertTrue(values.get('alt', '').strip(), 'give the logo its alt text')
        headings = list(HEADING.finditer(prose(self.text)))
        self.assertTrue(headings)
        self.assertEqual(headings[0].group('level'), '#', 'the logo sits above the title')

    def test_the_docs_show_the_logo_in_the_sidebar_and_its_png_as_favicon(self):
        conf = read(CONF)
        for name, path in (('html_logo', LOGO), ('html_favicon', FAVICON)):
            with self.subTest(name=name):
                value = literal(conf, name)
                self.assertIsInstance(value, str, 'set {} in docs/source/conf.py'.format(name))
                self.assertEqual(os.path.normpath(str(CONF.parent / value)), os.path.normpath(str(ROOT / path)))
        shipped(ROOT / LOGO)
        self.assertRegex((ROOT / LOGO).read_text(encoding='utf-8'), r'\A(?:<\?xml[^>]*>\s*)?<svg\b')
        shipped(ROOT / FAVICON)
        self.assertEqual((ROOT / FAVICON).read_bytes()[:8], b'\x89PNG\r\n\x1a\n')


class TestTheReadmeLinks(unittest.TestCase):
    """Each README image and link renders on GitHub and on PyPI alike."""

    def setUp(self):
        self.text = read(README)
        self.prose = prose(self.text)

    def in_tree(self, path):
        """Fail unless ``path`` names a file or directory of the tree, which a source distribution leaves unchecked."""
        if not SDIST:
            self.assertTrue((ROOT / urllib.parse.unquote(path)).exists(), '{} is not in the tree'.format(path))

    def test_the_readme_has_an_image_and_a_link(self):
        """A README whose images or links the parsers miss would pass the checks below vacuously."""
        self.assertTrue(images(self.prose))
        self.assertTrue(links(self.prose))
        self.assertIsNone(DEFINITION.search(self.prose), 'write each link inline, as these checks read it')

    def test_every_image_is_a_raw_url_on_main_with_alt_text(self):
        for alt, url in images(self.prose):
            with self.subTest(url=url):
                self.assertTrue(alt.strip(), 'give the image its alt text')
                self.assertTrue(url.startswith(RAW), 'serve the image raw from main')
                self.in_tree(url[len(RAW):])

    def test_every_link_is_absolute(self):
        for url in links(self.prose):
            with self.subTest(url=url):
                self.assertRegex(url, r'\A(?:https?://|mailto:|#)', 'PyPI resolves no relative link')

    def test_a_link_to_a_repository_file_is_on_main_and_names_a_file(self):
        for url in links(self.prose):
            match = REPOSITORY.match(url)
            if match is not None:
                with self.subTest(url=url):
                    self.assertEqual(match.group('ref'), 'main')
                    self.in_tree(match.group('path'))

    def test_no_link_points_at_develop(self):
        self.assertNotRegex(self.text, r'github\.com/JarryShaw/lorem/(?:blob|tree|raw)/develop\b')
        self.assertNotRegex(self.text, r'raw\.githubusercontent\.com/JarryShaw/lorem/develop\b')

    def test_a_link_into_the_documentation_names_a_page_it_has(self):
        for url in links(self.prose):
            if not url.startswith(SITE):
                continue
            path, _, fragment = url[len(SITE):].partition('#')
            page = 'index' if path == '' else re.sub(r'\.html\Z', '', path)
            with self.subTest(url=url):
                if path:
                    self.assertTrue(path.endswith('.html'), 'link a page by its .html')
                module = page_module(page)
                api = page.startswith('lorem/')  # the package's pages, under lorem/ (#220)
                if api and fragment:
                    self.assertRegex(fragment, r'\A{}\.\w+\Z'.format(re.escape(module)),
                                     'link an API entry by its dotted name, on the page of its module')
                if SDIST and not (DOCS / (page + '.rst')).is_file():
                    continue
                source = read(DOCS / (page + '.rst'))
                if fragment and api:
                    self.assertRegex(source, r'(?m)^\.\. auto\w+:: {}$'.format(re.escape(fragment[len(module) + 1:])))
                elif fragment:
                    self.assertRegex(source, r'(?m)^\.\. _{}:$'.format(re.escape(fragment)))

    def test_each_fragment_names_a_readme_heading(self):
        headings = slugs(self.text)
        for url in links(self.prose):
            if url.startswith('#'):
                with self.subTest(url=url):
                    self.assertIn(url[1:], headings)
        others = [ROOT / name for name in ('CHANGELOG.md', 'CODE_OF_CONDUCT.md', 'CONTRIBUTING.md', 'SECURITY.md')]
        for directory, pattern in ((ROOT / '.github', '*.md'), (DOCS, '*.rst')):
            others.extend(sorted(directory.rglob(pattern)) if directory.is_dir() else [])
        for path in others:
            if not path.is_file():
                continue
            for fragment in re.findall(r'github\.com/JarryShaw/lorem/blob/main/README\.md#([\w-]+)',
                                       path.read_text(encoding='utf-8')):
                with self.subTest(path=path.relative_to(ROOT).as_posix(), fragment=fragment):
                    self.assertIn(fragment, headings)


class TestTheReadmeFacts(unittest.TestCase):
    """What the README says of lorem is what the project and the modules of :file:`lorem/` define, each top-level
    name in one module alone, and :data:`lorem.__all__` in :file:`lorem/__init__.py` (#220)."""

    def setUp(self):
        self.text = read(README)
        self.nodes = {}
        self.modules = {}
        for path in sorted(PACKAGE.glob('*.py')):
            for node in ast.parse(read(path)).body:
                if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                    self.assertNotIn(node.name, self.nodes, 'defined in two modules')
                    self.nodes[node.name] = node
                    self.modules[node.name] = 'lorem' if path.stem == '__init__' else 'lorem.' + path.stem
        self.assertIn('LoremGenerator', self.nodes)
        for node in ast.parse(read(PACKAGE / '__init__.py')).body:
            if isinstance(node, ast.Assign) and [getattr(target, 'id', None) for target in node.targets] == ['__all__']:
                self.public = ast.literal_eval(node.value)

    def parameters(self, name):
        """The parameters ``name`` takes, as the README lists them: ``*`` ahead of the keyword-only ones."""
        node = self.nodes[name]
        if isinstance(node, ast.ClassDef):
            node = [item for item in node.body if isinstance(item, ast.FunctionDef) and item.name == '__init__'][0]
        arguments = node.args
        names = [argument.arg for argument in getattr(arguments, 'posonlyargs', []) + arguments.args]
        if isinstance(self.nodes[name], ast.ClassDef):
            names = names[1:]
        if arguments.vararg is not None:
            names.append('*' + arguments.vararg.arg)
        elif arguments.kwonlyargs:
            names.append('*')
        names.extend(argument.arg for argument in arguments.kwonlyargs)
        if arguments.kwarg is not None:
            names.append('**' + arguments.kwarg.arg)
        return ', '.join(names)

    def test_it_installs_and_imports_by_their_names(self):
        name = project_field('name')
        self.assertIn('\npip install {}\n'.format(name), self.text)
        self.assertIn('installs as `{}` and imports as `lorem`'.format(name), normalised(self.text))

    def test_it_keeps_its_troubleshooting_section(self):
        """The install note and the bug report template link to it (#142)."""
        self.assertEqual(slugs(self.text).get('troubleshooting'), 2)
        self.assertIn('](#troubleshooting)', self.text)

    def test_it_states_the_requires_python_floor(self):
        floor = re.fullmatch(r'>=(\d+(?:\.\d+)*)', project_field('requires-python')).group(1)
        self.assertEqual(re.findall(r'Requires\s+\*\*Python\s+(\d+(?:\.\d+)*)\*\*\s+or\s+later', self.text),
                         [floor])

    def test_it_security_md_and_the_front_page_pin_an_older_python_to_the_1x_line(self):
        """Below the floor, ``pip install "python-lorem<2"`` keeps the 1.x line (#208)."""
        floor = re.fullmatch(r'>=(\d+(?:\.\d+)*)', project_field('requires-python')).group(1)
        for path in (README, ROOT / 'SECURITY.md', DOCS / 'index.rst'):
            with self.subTest(path=path.relative_to(ROOT).as_posix()):
                text = read(path)
                self.assertEqual(re.findall(r'On a Python older than (\d+(?:\.\d+)*), pin', normalised(text)), [floor])
                self.assertIn('python-lorem<2', text)

    def test_the_table_lists_each_public_name_with_its_parameters(self):
        rows = list(ROW.finditer(self.text))
        self.assertEqual(sorted(row.group('name') for row in rows), sorted(self.public))
        for row in rows:
            name = row.group('name')
            with self.subTest(name=name):
                module = self.modules[name]
                self.assertEqual(row.group('url'),
                                 '{}{}.html#{}.{}'.format(SITE, module_page(module), module, name))
                self.assertEqual(bool(row.group('call')), isinstance(self.nodes[name], ast.FunctionDef),
                                 'write a function as name(), a class as its name')
                self.assertEqual(row.group('parameters'), self.parameters(name))

    def test_word_range_bounds_the_words_of_each_clause(self):
        """``gen_sentence`` draws ``word_range`` again after each comma, so it bounds a clause, not a sentence."""
        rows = [line for line in prose(self.text).splitlines()
                if line.startswith('| ') and '`word_range`' in line and not ROW.match(line)]
        self.assertTrue(rows, 'say what word_range bounds')
        for row in rows:
            with self.subTest(row=row):
                self.assertIn('the words in each of its clauses', row)
                self.assertNotRegex(row, r"sentence's[^|.]*\bwords\b|\bwords\s+(?:in|of)\s+(?:each|a)\s+sentence\b")

    def test_each_api_link_names_a_public_name(self):
        """A link to an API entry names a public name on the page of the module defining it (#220)."""
        found = 0
        for url in links(prose(self.text)):
            match = re.fullmatch(re.escape(SITE) + r'(lorem(?:/\w+)*)\.html#(lorem(?:\.\w+)*)\.(\w+)', url)
            if url.startswith(SITE + 'lorem') and '#' in url:
                found += 1
                with self.subTest(url=url):
                    self.assertIsNotNone(match, 'link the entry on its own page')
                    self.assertEqual(match.group(2), page_module(match.group(1)), 'link its module\'s page')
                    self.assertIn(match.group(3), self.public)
                    self.assertEqual(match.group(2), self.modules[match.group(3)])
        self.assertTrue(found, 'no API link found, so this checks nothing')

    def test_the_seeded_example_prints_what_the_docstring_example_shows(self):
        examples = []
        for node in self.nodes.values():
            examples.append([(example.source.strip(), example.want) for example in
                             doctest.DocTestParser().get_examples(ast.get_docstring(node) or '')])
        seeded = [fence for fence in PYTHON.finditer(self.text) if 'random.seed(' in fence.group('code')]
        self.assertTrue(seeded, 'show a seeded call and what it prints')
        for fence in seeded:
            with self.subTest(code=fence.group('code')):
                self.assertIsNotNone(fence.group('shown'), 'show what the seeded call prints')
                calls = [re.sub(r'\blorem\.', '', line.strip()) for line in fence.group('code').splitlines()
                         if line.strip() and not re.match(r'(?:import|from)\s', line.strip())]
                shown = normalised(' '.join(line[2:] for line in fence.group('shown').splitlines()))
                matched = []
                for found in examples:
                    for start in range(len(found)):
                        if [source for source, _ in found[start:start + len(calls)]] == calls:
                            matched.append(normalised(''.join(want for _, want in found[start:start + len(calls)])))
                self.assertIn(shown, matched, 'seed and call as a docstring example does, and show what it shows')


class TestTheDotfiles(unittest.TestCase):
    """:file:`.editorconfig` and :file:`.gitignore` follow DictDumper's, where they apply."""

    #: Each section :file:`.editorconfig` holds, and its properties.
    SECTIONS = {
        '*': {'indent_style': 'space', 'indent_size': '4', 'end_of_line': 'lf', 'charset': 'utf-8',
              'trim_trailing_whitespace': 'true', 'insert_final_newline': 'true'},
        '*.yml': {'indent_size': '2'},
        '*.json': {'indent_size': '2'},
        'Makefile': {'indent_style': 'tab'},
        '*.rst': {'indent_size': '3'},
        'requirements.txt': {'indent_size': '2'},
    }
    #: What :file:`.gitignore` ignores, by pattern: agent worktrees, environments, and editors' state.
    IGNORED = ('.claude/', '.codex-worktrees/', '.venv', 'venv/', 'env/', 'pyvenv.cfg', '.ipynb_checkpoints',
               '.idea/*', '.vscode/*')

    def test_editorconfig_has_dictdumpers_sections(self):
        preamble, sections, current = {}, {}, None
        for line in read(EDITORCONFIG).splitlines():
            line = line.strip()
            if not line or line.startswith(('#', ';')):
                continue
            header = re.fullmatch(r'\[(.+)\]', line)
            if header is not None:
                current = header.group(1)
                self.assertNotIn(current, sections, 'one section per glob')
                sections[current] = {}
                continue
            key, _, value = line.partition('=')
            (preamble if current is None else sections[current])[key.strip()] = value.strip()
        self.assertEqual(preamble, {'root': 'true'})
        self.assertEqual(sections, self.SECTIONS)

    def test_gitignore_ignores_agent_worktrees_environments_and_editor_state(self):
        patterns = {line.strip() for line in read(GITIGNORE).splitlines()}
        for pattern in self.IGNORED:
            with self.subTest(pattern=pattern):
                self.assertIn(pattern, patterns)

    def test_gitignore_ignores_no_tracked_file(self):
        shipped(GITIGNORE)
        git = shutil.which('git')
        if git is None or not (ROOT / '.git').exists():
            self.skipTest('needs git and a checkout')

        def ignored(*extra):
            command = [git, '-C', str(ROOT), 'ls-files', '-z', '--cached', '--ignored',
                       '--exclude-per-directory=.gitignore'] + list(extra)
            result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,  # nosec: B603
                                    universal_newlines=True)
            if result.returncode:
                self.skipTest('git cannot read the checkout: {}'.format(result.stderr.strip()))
            return [path for path in result.stdout.split('\0') if path]

        # A positive control: the same listing names a tracked file an extra pattern ignores.
        self.assertIn('README.md', ignored('--exclude=README.md'))
        self.assertEqual(ignored(), [], 'narrow the .gitignore pattern that ignores these tracked files')


if __name__ == '__main__':
    unittest.main()
