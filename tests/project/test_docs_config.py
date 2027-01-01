# -*- coding: utf-8 -*-
"""#139: the Sphinx project under :file:`docs/`, read as text.

Pinned here:

* the API reference names each public module of :mod:`lorem` alone, with a module
  directive for each, and no page documents the test suite (*Resolvable Targets* on
  the documentation conventions page);
* :file:`docs/source/conf.py` bounds every intersphinx inventory fetch, since
  Sphinx's default timeout is none, :file:`docs/requirements.txt` pins, exactly,
  every distribution the configuration loads, plus those in :data:`AUXILIARY`, and the
  ``docs`` extra names those it loads;
* the ``docs`` job of :file:`.github/workflows/unit-tests.yml` installs those pins and
  builds :file:`docs/source` nitpicky, with warnings as errors;
* every Mermaid diagram is a bare, top-down one with its text alternative, a sequence
  diagram wrapping its messages, and each ``click`` targets an entry that the page it
  links documents (*Diagrams*);
* the contributing pages keep the labels other pages link to, at any indent (#164),
  and the root toctree lists them (#163), as
  :file:`tests/project/test_contributing_pages.py` checks;
* ``LATEST_BRANCH`` names ``develop``, the Read the Docs project's default branch,
  which it builds as ``latest`` (#164);
* no link in the documentation or the community files points at ``develop``, and a
  Markdown link to a repository file is an absolute ``blob/main`` URL.

Nothing here imports :mod:`lorem` or Sphinx. A source distribution leaves out most of
:file:`docs/`, so a test skips there on a file it reads, naming it, and fails a
checkout missing it. The docs job's tests skip without :file:`.github/`, which the
source distribution leaves out too, or without PyYAML.

"""

from __future__ import annotations

#: Test tier (#172): reads docs/, pyproject.toml and Unit Tests' docs job, a question about the tree.
__tier__ = 'LATEST'

import ast
import math
import pathlib
import re
import shlex
import tomllib
import unittest

from tests import _workflows
from tests._workflow_files import needs_tree

ROOT = pathlib.Path(__file__).resolve().parents[2]
DOCS = ROOT / 'docs'
SOURCE = DOCS / 'source'
CONF = SOURCE / 'conf.py'
REQUIREMENTS = DOCS / 'requirements.txt'
PYPROJECT = ROOT / 'pyproject.toml'
UNIT_TESTS = _workflows.WORKFLOWS / 'unit-tests.yml'

#: The Markdown community files, whose links GitHub and PyPI render.
MARKDOWN = ('CHANGELOG.md', 'CODE_OF_CONDUCT.md', 'CONTRIBUTING.md', 'SECURITY.md')

#: A directive naming a module, capturing the dotted name.
MODULE = re.compile(r'^\.\. +(?:py:)?(?:module|currentmodule|automodule):: +(\S+)', re.M)
#: An autodoc directive, capturing its kind and the name it documents.
AUTO = re.compile(r'^\.\. +(?:py:)?auto(\w+):: +(\S+)', re.M)
#: An autodoc directive whose content opens with a version note.
AUTO_NOTE = re.compile(r'^\.\. +(?:py:)?auto\w+::[^\n]*\n(?:[ \t]+:[^\n]*\n)*[ \t]*\n'
                       r'[ \t]+\.\. +(?:version|deprecated)', re.M)
#: A version note, capturing its version.
VERSION_NOTE = re.compile(r'^[ \t]*\.\. +(?:version(?:added|changed|deprecated|removed)|deprecated):: +(\d+(?:\.\d+)*)',
                          re.M)
#: A ``.. mermaid::`` block, capturing its options and its indented body.
MERMAID = re.compile(r'^\.\. mermaid::[ \t]*\n((?:[ \t]+:[^\n]*\n)*)((?:[ \t]*\n|[ \t]+[^\n]*\n)+)', re.M)
#: A diagram's leading front matter, capturing its YAML.
FRONT_MATTER = re.compile(r'\A\s*---[ \t]*\n(.*?)\n[ \t]*---[ \t]*\n', re.S)
#: A ``click`` line of a Mermaid diagram, capturing its target.
CLICK = re.compile(r'^\s*click\s+\S+\s+href\s+"([^"]*)"', re.M)
#: A pinned requirement, capturing the distribution name.
PIN = re.compile(r'([A-Za-z0-9][A-Za-z0-9._-]*)==\S+')
#: A requirement's leading distribution name.
NAME = re.compile(r'^\s*([A-Za-z0-9][A-Za-z0-9._-]*)')

#: The distribution each third-party extension, or the theme, is installed from.
DISTRIBUTIONS = {
    'sphinx_autodoc_typehints': 'sphinx-autodoc-typehints',
    'sphinxext.opengraph': 'sphinxext-opengraph',
    'sphinx_copybutton': 'sphinx-copybutton',
    'sphinxcontrib.mermaid': 'sphinxcontrib-mermaid',
    'furo': 'furo',
}
#: The distributions pinned under ``# auxiliary`` though no extension loads them, each
#: with the reason it is pinned.
AUXILIARY = {
    'typing-extensions': 'sphinx-autodoc-typehints needs it below Python 3.15; pinned so Dependabot tracks it',
}


#: Whether this tree is a source distribution, which carries ``PKG-INFO`` at its root
#: where a checkout never does.
SDIST = (ROOT / 'PKG-INFO').is_file()


def shipped(path):
    """Skip the caller in a source distribution leaving ``path`` out; fail a checkout without it."""
    if path.exists():
        return
    name = path.relative_to(ROOT).as_posix()
    if SDIST:
        raise unittest.SkipTest('{} is not shipped in the source distribution'.format(name))
    raise AssertionError('{} is missing'.format(name))


def canonical(name):
    """``name`` normalised as PEP 503 compares distribution names."""
    return re.sub(r'[-_.]+', '-', name).lower()


def pages():
    """Every page under :data:`SOURCE`, by path."""
    return sorted(SOURCE.rglob('*.rst'))


def front_matter(body):
    """A diagram ``body``'s front matter, ``''`` where it has none, and the diagram after it."""
    match = FRONT_MATTER.match(body)
    if match is None:
        return '', body
    return match.group(1), body[match.end():]


def layout_problem(body):
    """Why the diagram ``body`` breaks the *Diagrams* layout rules, or ``None``."""
    config, diagram = front_matter(body)
    words = diagram.split()
    kind = words[0] if words else ''
    if kind == 'flowchart':
        if words[1:2] not in (['TD'], ['TB']):
            return 'a flowchart that is not top-down'
        if any(direction != 'TB' for direction in re.findall(r'^\s*direction\s+(\S+)', diagram, re.M)):
            return 'a subgraph that is not top-down'
    elif kind == 'stateDiagram-v2':
        if re.search(r'(?m)^\s*direction\s+TB\s*$', diagram) is None:
            return 'a state diagram without direction TB'
    elif kind == 'sequenceDiagram':
        if re.search(r'(?m)^\s*wrap:\s*true\s*$', config) is None:
            return 'a sequence diagram whose front matter does not set wrap: true'
    else:
        return 'a diagram of a kind the rules do not allow: {!r}'.format(kind)
    return None


def assignment(name):
    """The literal ``conf.py`` assigns to ``name``, or ``None``, from its text alone.

    Only the first line assigning ``name`` at the margin, and the lines its bracket
    continues onto, are parsed.

    """
    text = CONF.read_text(encoding='utf-8')
    match = re.search(r'^{}[ \t]*=[ \t]*(.*)$'.format(re.escape(name)), text, re.M)
    if match is None:
        return None
    value = match.group(1)
    rest = text[match.end():].split('\n')
    while True:
        try:
            return ast.literal_eval(re.sub(r'#[^\'"\n]*$', '', value, flags=re.M))
        except SyntaxError:
            if not rest:
                raise
            value += '\n' + rest.pop(0)


def public_modules() -> set[str]:
    """Each module of :file:`lorem/` whose name has no leading underscore, :mod:`lorem` itself included."""
    modules = set()
    for path in (ROOT / 'lorem').rglob('*.py'):
        parts = path.relative_to(ROOT).with_suffix('').parts
        if not any(part.startswith('_') and part != '__init__' for part in parts):
            modules.add('.'.join(parts[:-1] if parts[-1] == '__init__' else parts))
    return modules


def exported() -> set[str]:
    """The names :data:`lorem.__all__` lists, read from :file:`lorem/__init__.py` with :mod:`ast`."""
    init = ast.parse((ROOT / 'lorem' / '__init__.py').read_text(encoding='utf-8'))
    return {name for node in init.body if isinstance(node, ast.Assign)
            and [getattr(target, 'id', None) for target in node.targets] == ['__all__']
            for name in ast.literal_eval(node.value)}


class TestTheApiReference(unittest.TestCase):

    def setUp(self):
        shipped(SOURCE / 'lorem' / 'index.rst')

    def test_the_module_directives_name_the_public_modules_alone(self):
        named = set()
        for page in pages():
            named.update(MODULE.findall(page.read_text(encoding='utf-8')))
        self.assertEqual(named, public_modules(), 'a dangling or extra module target: fix the directive')

    def test_every_module_is_documented(self):
        """Every module takes a module directive but a private one, which defines no public function or class, as
        each of lorem's public names is defined in a public module (#220)."""
        private = [path for path in (ROOT / 'lorem').rglob('*.py')
                   if path.stem.startswith('_') and path.stem != '__init__']
        self.assertTrue(private, 'no private module left to check')
        for path in private:
            defined = {node.name for node in ast.parse(path.read_text(encoding='utf-8')).body
                       if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and not node.name.startswith('_')}
            with self.subTest(module=path.name):
                self.assertEqual(defined, set(), 'make the module public and document it, or make the name private')
        modules = public_modules()
        self.assertLessEqual({'lorem', 'lorem.generator', 'lorem.iterators'}, modules)
        named = set()
        for page in pages():
            named.update(MODULE.findall(page.read_text(encoding='utf-8')))
        self.assertEqual(sorted(modules - named), [], 'add a module directive for each')

    def test_no_page_documents_the_test_suite(self):
        for page in pages():
            with self.subTest(page=page.relative_to(SOURCE).as_posix()):
                self.assertFalse(page.name.startswith('test_'))
                for _, name in AUTO.findall(page.read_text(encoding='utf-8')):
                    self.assertNotRegex(name, r'(?:^|\.)tests?(?:_|\.|$)')

    def test_the_version_notes_read_oldest_first(self):
        # A note under an autodoc directive renders after the docstring's own, so each
        # object keeps its notes in its docstring alone, in version order.
        for page in sorted((SOURCE / 'lorem').glob('*.rst')):
            self.assertNotRegex(page.read_text(encoding='utf-8'), AUTO_NOTE)
        noted = set()
        for path in sorted((ROOT / 'lorem').glob('*.py')):
            for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                    versions = [tuple(map(int, version.split('.')))
                                for version in VERSION_NOTE.findall(ast.get_docstring(node) or '')]
                    if versions:
                        noted.add(node.name)
                    with self.subTest(module=path.name, name=node.name):
                        self.assertEqual(versions, sorted(versions))
        public = exported()
        self.assertLessEqual(public, noted, 'the walk misses a module')


class TestTheConfiguration(unittest.TestCase):

    def setUp(self):
        shipped(CONF)

    def test_every_inventory_fetch_is_bounded(self):
        bound = assignment('intersphinx_timeout')
        # NB: ``bool`` is an ``int``, which Sphinx's type check would pass.
        self.assertIn(type(bound), (int, float), 'set intersphinx_timeout, in seconds')
        self.assertTrue(math.isfinite(bound) and bound > 0, 'intersphinx_timeout = {!r} bounds nothing'.format(bound))
        assigned = re.findall(r'(?m)^[ \t]*intersphinx_timeout[ \t]*=', CONF.read_text(encoding='utf-8'))
        self.assertEqual(len(assigned), 1, 'conf.py assigns intersphinx_timeout more than once')

    def pins(self):
        """Each distribution :file:`docs/requirements.txt` pins, by canonical name, failing a line that is no exact
        pin."""
        shipped(REQUIREMENTS)
        pins = set()
        for line in REQUIREMENTS.read_text(encoding='utf-8').splitlines():
            line = line.strip()
            if line and not line.startswith('#'):
                match = PIN.fullmatch(line)
                self.assertIsNotNone(match, '{!r} is not an exact pin'.format(line))
                pins.add(canonical(match.group(1)))
        return pins

    def test_every_loaded_distribution_is_pinned_exactly(self):
        pins = self.pins()
        loaded = {'sphinx'}
        for extension in assignment('extensions') + [assignment('html_theme')]:
            if not extension.startswith('sphinx.ext.'):
                self.assertIn(extension, DISTRIBUTIONS, 'name the distribution {} comes from'.format(extension))
                loaded.add(canonical(DISTRIBUTIONS[extension]))
        self.assertEqual(pins, loaded | set(AUXILIARY))

    def test_the_extra_names_what_the_build_pins(self):
        # An auxiliary pin is for Dependabot to track, and nothing loads it, so the extra leaves it out.
        pins = self.pins()
        with PYPROJECT.open('rb') as file:
            extra = tomllib.load(file)['project']['optional-dependencies']['docs']
        self.assertEqual({canonical(NAME.match(spec).group(1)) for spec in extra}, pins - set(AUXILIARY))

    def test_latest_is_the_default_branch(self):
        # #164: Read the Docs builds ``latest`` from its project's default branch,
        # develop, so the edit button there edits develop.
        self.assertEqual(assignment('LATEST_BRANCH'), 'develop')


@needs_tree
class TestTheDocsJob(unittest.TestCase):

    def setUp(self):
        self.runs = [step['run'] for step in _workflows.steps(UNIT_TESTS.name, 'docs') if 'run' in step]

    def test_it_installs_the_pins(self):
        (install,) = [run for run in self.runs if 'pip install' in run]
        self.assertIn('-r docs/requirements.txt', install)

    def test_it_builds_nitpicky_with_warnings_as_errors(self):
        (build,) = [shlex.split(run) for run in self.runs if 'sphinx' in run]
        self.assertEqual(build[:3], ['python', '-m', 'sphinx'])
        for flag in ('-W', '-n', 'docs/source'):
            with self.subTest(flag=flag):
                self.assertIn(flag, build)


class TestTheDiagrams(unittest.TestCase):

    def setUp(self):
        shipped(SOURCE / 'lorem' / 'index.rst')
        self.diagrams = []
        for page in pages():
            text = page.read_text(encoding='utf-8')
            for options, body in MERMAID.findall(text):
                self.diagrams.append((page, text, options, body))
        self.assertTrue(self.diagrams, 'no Mermaid diagram found, so these checks check nothing')

    def test_each_diagram_is_bare_and_top_down(self):
        for page, _, options, body in self.diagrams:
            with self.subTest(page=page.relative_to(SOURCE).as_posix()):
                self.assertEqual(options, '', 'leave sizing and layout to conf.py')
                self.assertIsNone(layout_problem(body))

    def test_a_layout_off_the_rules_is_caught(self):
        sequence = '---\nconfig:\n  sequence:\n    wrap: true\n---\nsequenceDiagram\n  A->>B: hi\n'
        self.assertIsNone(layout_problem(sequence))
        self.assertIsNone(layout_problem('flowchart TD\n  subgraph s\n    direction TB\n  end\n'))
        self.assertIsNone(layout_problem('stateDiagram-v2\n  direction TB\n'))
        cases = {
            'a flowchart LR': ('flowchart LR\n  A --> B\n', 'a flowchart that is not top-down'),
            'a subgraph LR': ('flowchart TD\n  subgraph s\n    direction LR\n  end\n',
                              'a subgraph that is not top-down'),
            'a state diagram with no direction': ('stateDiagram-v2\n  [*] --> A\n',
                                                  'a state diagram without direction TB'),
            'a sequence diagram with no front matter': ('sequenceDiagram\n  A->>B: hi\n',
                                                        'a sequence diagram whose front matter does not set '
                                                        'wrap: true'),
            'a sequence diagram that does not wrap': (sequence.replace('wrap: true', 'wrap: false'),
                                                      'a sequence diagram whose front matter does not set '
                                                      'wrap: true'),
            'a class diagram': ('classDiagram\n  A <|-- B\n',
                                "a diagram of a kind the rules do not allow: 'classDiagram'"),
        }
        for case, (body, problem) in sorted(cases.items()):
            with self.subTest(case):
                self.assertEqual(layout_problem(body), problem)

    def test_each_diagram_has_its_text_alternative(self):
        for page, _, _, body in self.diagrams:
            with self.subTest(page=page.relative_to(SOURCE).as_posix()):
                self.assertRegex(body, r'(?m)^\s*accTitle:\s*\S')
                self.assertRegex(body, r'(?m)^\s*accDescr:\s*\S')

    def test_each_click_targets_an_entry_its_page_documents(self):
        for page, _, _, body in self.diagrams:
            for target in CLICK.findall(body):
                with self.subTest(page=page.relative_to(SOURCE).as_posix(), target=target):
                    file, _, anchor = target.partition('#')
                    self.assertRegex(file, r'^(?:[\w.]+(?:/[\w.]+)*\.html)?$',
                                     'link a page beside this one or under it, or this one')
                    linked = page.parent / (file[:-len('.html')] + '.rst') if file else page
                    self.assertTrue(linked.is_file(), 'link a page the docs have')
                    text = linked.read_text(encoding='utf-8')
                    module = (MODULE.findall(text) or [''])[0]
                    self.assertTrue(module and anchor.startswith(module + '.'),
                                    'link an entry of the module its page documents')
                    documented = {name for _, name in AUTO.findall(text)}
                    classes = re.findall(r'^\.\. autoclass:: +(\S+)\n(?:[ \t]+:[^\n]*\n)*?[ \t]+:members:[ \t]*\n',
                                         text, re.M)
                    name = anchor[len(module) + 1:]
                    owner, _, member = name.partition('.')
                    if member:
                        self.assertIn(owner, classes, 'document {} with :members:'.format(owner))
                        source = ROOT.joinpath(*module.split('.'))
                        source = source / '__init__.py' if source.is_dir() else source.with_suffix('.py')
                        self.assertRegex(source.read_text(encoding='utf-8'),
                                         r'(?m)^    def {}\('.format(re.escape(member)))
                    else:
                        self.assertIn(name, documented)


class TestTheContributingPages(unittest.TestCase):

    #: Each label another page links to, and the page that defines it.
    LABELS = {
        'process': 'contributing/conventions/process.rst',
        'documentation': 'contributing/conventions/documentation.rst',
        'test-coverage': 'contributing/conventions/test-coverage.rst',
        'release-lines': 'contributing/releasing.rst',
        'documentation-hosting': 'contributing/releasing.rst',
        'sweep-rounds': 'contributing/releasing.rst',
        'release-freeze': 'contributing/releasing.rst',
        'maintenance-workflow': 'contributing/maintenance.rst',
        'maintenance-direct-changes': 'contributing/maintenance.rst',
        'project-pins': 'contributing/workflows.rst',
        'extras': 'index.rst',
    }

    def setUp(self):
        shipped(SOURCE / 'index.rst')

    def test_each_label_is_where_its_links_expect(self):
        for label, page in sorted(self.LABELS.items()):
            with self.subTest(label=label):
                text = (SOURCE / page).read_text(encoding='utf-8')
                self.assertRegex(text, r'(?m)^[ \t]*\.\. _{}:$'.format(re.escape(label)))


class TestTheLinks(unittest.TestCase):

    def files(self):
        found = []
        for path in [ROOT / name for name in MARKDOWN] + [CONF]:
            if path.is_file():
                found.append(path)
            elif not SDIST:
                self.fail('{} is missing'.format(path.relative_to(ROOT).as_posix()))
        if SOURCE.is_dir():
            found.extend(pages())
        if (SOURCE / '_templates').is_dir():
            found.extend(sorted((SOURCE / '_templates').rglob('*.html')))
        elif not SDIST:
            self.fail('docs/source/_templates is missing')
        if not found:
            raise unittest.SkipTest('none of the documentation is shipped in the source distribution')
        return found

    def test_no_link_points_at_develop(self):
        for path in self.files():
            with self.subTest(path=path.relative_to(ROOT).as_posix()):
                self.assertNotRegex(path.read_text(encoding='utf-8'),
                                    r'github\.com/JarryShaw/lorem/(?:blob|tree|raw)/develop\b')

    def test_a_markdown_link_to_a_repository_file_is_absolute_on_main(self):
        for path in self.files():
            if path.suffix != '.md':
                continue
            for target in re.findall(r'\]\(([^)\s]+)\)', path.read_text(encoding='utf-8')):
                with self.subTest(path=path.name, target=target):
                    self.assertRegex(target, r'\A(?:https?://|mailto:|#)',
                                     'link a repository file by its blob/main URL')
                    if 'github.com/JarryShaw/lorem/' in target:
                        self.assertNotRegex(target, r'/(?:blob|tree)/(?!main/)')


if __name__ == '__main__':
    unittest.main()
