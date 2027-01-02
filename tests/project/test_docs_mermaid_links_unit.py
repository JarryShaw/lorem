# -*- coding: utf-8 -*-
"""#172: each ``click`` link in a Mermaid diagram targets the entry of an indexed ``auto…`` directive.

A Mermaid node links to an API entry with a ``click``. Sphinx's ``-n`` checks a
cross-reference role, but a ``click`` target reaches the page as raw text, so nothing
else checks it.

* :class:`ClickTargetTests` -- each ``click`` under :file:`docs/source/` is a link,
  ``href "<page>.html#<anchor>"`` relative to its page, naming a document there, or
  ``href "#<anchor>"`` on its own page, and ``<anchor>`` is the ``id`` the HTML
  builder gives the entry of an indexed ``auto…`` directive on that document, derived
  as the Python domain derives it. At the page's top level, a class's, exception's,
  function's, decorator's or data's bare name, or a method's, attribute's or
  property's with one dot, takes as its prefix the module the last ``module``,
  ``currentmodule`` or ``automodule`` directive above it names, and any other dotted
  name is the ``id`` as written; a directive's name matches in any case, as docutils
  matches it, but an autodoc one only in lowercase, since autodoc writes no entry for
  any other. Directly under a class or exception directive there, a bare name, or a
  member's with one dot, takes that directive's ``id`` as its prefix, a member led by
  the class's own name or ``id`` dropping it first. Any other directive gives no
  ``id`` -- a name with no module to take, a signature, a directive nested deeper or
  under a hand-written one of the Python domain, or any after a module directive
  indented under another and before the next at the top level -- so a click to it is
  a fault. A callback is a fault, since ``securityLevel: 'strict'`` drops it.
* :class:`MembersTests` -- a top-level class or exception directive's ``:members:``
  writes an entry for each method or property its class's body defines with a
  docstring and a public name, read from the module's source with :mod:`ast`, short
  of those the option does not list and those ``:exclude-members:`` or
  ``autodoc_default_options`` excludes; the check counts no other member.
  :file:`docs/source/lorem/index.rst` links the members ``LoremGenerator``'s
  ``:members:`` writes on :file:`docs/source/lorem/generator.rst`, which is pinned,
  as is that ``autodoc_default_options`` sets nothing else that would change which
  members it writes.

The source distribution ships only the changelog pages of :file:`docs/`, so there
these skip, and a checkout without :file:`docs/source/conf.py` fails. Ported from
DictDumper's, which takes neither ``#<anchor>`` on its own nor ``:members:``.

"""

from __future__ import annotations

#: Test tier (#172): reads the docs and lorem's source as text, a question about the tree.
__tier__ = 'LATEST'

import ast
import pathlib
import posixpath
import re
import tempfile
import unittest

from tests.project.test_docs_config import CONF, ROOT, SOURCE as SOURCE_DIR, assignment, shipped

#: A ``mermaid`` directive, its name in any case as docutils matches one, capturing its indent.
MERMAID = re.compile(r'^(?P<indent>\s*)\.\. +(?i:mermaid)::\s*$')
#: An autodoc directive that writes an entry, capturing its indent, its kind and what it is given. Lowercase only:
#: autodoc crashes on a name not opening with ``auto`` and writes no entry for a kind in another case.
AUTODOC = re.compile(r'^(?P<indent>\s*)\.\. +auto(?P<kind>class|exception|function|decorator|data|method|attribute'
                     r'|property):: +(?P<name>\S.*?)\s*$')
#: The kinds whose nested directives document their members.
SCOPES = ('class', 'exception')
#: The kinds autodoc resolves against a class.
MEMBERS = ('method', 'attribute', 'property')
#: A directive setting the module a name resolves against, capturing that module, ``None`` for none; ``automodule``
#: in lowercase only, as :data:`AUTODOC`.
MODULE = re.compile(r'^\s*\.\. +(?:(?i:(?:py:)?(?:current)?module)|automodule):: +(?P<name>\S+)\s*$')
#: A hand-written directive of the Python domain, in any case, which sets the class a directive nested in it
#: resolves against.
DOMAIN = re.compile(r'^\s*\.\. +(?i:(?:py:)?(?:class|exception|function|decorator|data|method|classmethod'
                    r'|staticmethod|attribute|property|type))::')
#: A dotted name with no signature, as a directive names an object.
DOTTED = re.compile(r'[^\W\d]\w*(?:\.[^\W\d]\w*)*')
#: The options that keep a directive's entry out of the index, and so without an ``id``.
NO_INDEX = (':no-index:', ':noindex:')
#: A ``click`` statement, capturing its node and the rest.
CLICK = re.compile(r'^click\s+(?P<node>\S+)\s+(?P<rest>.*)$')
#: A ``click`` link, capturing its target; a tooltip and a link target may follow.
LINK = re.compile(r'^(?:href\s+)?"(?P<target>[^"]*)"(?:\s+"[^"]*")?(?:\s+_(?:self|blank|parent|top))?$')
#: The ``autodoc_default_options`` keys that change no member :func:`written` derives: the order and the bases
#: line, and the exclusions it reads.
DEFAULTS = frozenset({'member-order', 'show-inheritance', 'exclude-members'})
#: The members :file:`docs/source/lorem/index.rst` links, which ``LoremGenerator``'s ``:members:`` writes (#220).
LOREM_MEMBERS = frozenset({'gen_paragraph', 'gen_sentence', 'gen_word'})


def docs() -> None:
    """Skip the caller where the Sphinx project is not shipped, as in the source distribution; fail a checkout
    without it."""
    shipped(CONF)


def _body(lines: list[str], index: int, indent: int) -> list[str]:
    """The lines after ``lines[index]`` up to the first non-blank one indented no deeper than ``indent``."""
    body: list[str] = []
    for line in lines[index + 1:]:
        if line.strip() and len(line) - len(line.lstrip()) <= indent:
            break
        body.append(line)
    return body


def diagrams(text: str) -> list[list[str]]:
    """The statements of each ``mermaid`` directive in ``text``, stripped, blank lines dropped."""
    lines = text.splitlines()
    return [[line.strip() for line in _body(lines, index, len(match['indent'])) if line.strip()]
            for index, line in enumerate(lines) if (match := MERMAID.match(line)) is not None]


def entry(kind: str, name: str, module: str | None, scope: str | None) -> str | None:
    """The ``id`` the Python domain gives the entry of an ``auto<kind>`` directive given ``name``, at the page's
    top level under ``module`` when ``scope`` is :data:`None`, else directly under the class or exception directive
    whose ``id`` is ``scope``; :data:`None` where autodoc finds no object or the check derives none."""
    head, _, tail = name.rpartition('.')
    if DOTTED.fullmatch(name) is None:
        return None
    if scope is None:  # as autodoc resolves it: a member needs a class; a bare name, or one dot, takes the module
        if not head and kind in MEMBERS:
            return None
        if not head or kind in MEMBERS and '.' not in head:
            return f'{module}.{name}' if module else None
        return name
    if not head:
        return f'{scope}.{name}'
    if kind in MEMBERS and head in (scope, scope.rpartition('.')[2]):  # handle_signature drops the class given again
        return f'{scope}.{tail}'
    return f'{scope}.{name}' if kind in MEMBERS and '.' not in head else None


def _names(option: str) -> set[str]:
    """The names an option such as ``:members: a, b`` lists, a leading ``+`` dropped."""
    return {name.strip() for name in option.split(':', 2)[2].lstrip(' +').split(',') if name.strip()}


def written(code: pathlib.Path, scope: str) -> set[str]:
    """Each member ``:members:`` writes for the class or exception whose ``id`` is ``scope``, as far as the check
    derives one: a method or property its body defines with a docstring and a public name, read from the module's
    source under ``code``; none where that is no top-level class there.

    Autodoc may write more -- Napoleon adds a special name with a docstring, and an
    option may add others -- but the check counts none of them, so it may name a
    live link a fault, never pass a dead one.

    """
    module, _, name = scope.rpartition('.')
    if not module:
        return set()
    base = code.joinpath(*module.split('.'))
    for source in (base.with_suffix('.py'), base / '__init__.py'):
        if source.is_file():
            break
    else:
        return set()
    for node in ast.parse(source.read_text(encoding='utf-8')).body:
        if isinstance(node, ast.ClassDef) and node.name == name:
            return {item.name for item in node.body if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and not item.name.startswith('_') and (doc := ast.get_docstring(item))
                    and ':meta private:' not in doc}
    return set()


def anchors(text: str, code: pathlib.Path | None = None, excluded: frozenset[str] = frozenset()) -> set[str]:
    """The ``id`` of each indexed autodoc directive's entry in ``text``, as :func:`entry` derives it.

    A name at the page's top level resolves against the module the last ``module``,
    ``currentmodule`` or ``automodule`` directive above it names, and one directly
    under a class or exception directive there against that directive's ``id``. One
    nested deeper, under any other autodoc directive or under a hand-written one of
    the Python domain, or after a module directive indented under another and before
    the next at the top level gives none, as does one :func:`entry` derives none for.
    Where ``code`` is given, a top-level class or exception directive's ``:members:``
    adds each member :func:`written` derives under it that the option lists, if it
    lists any, and that neither its ``:exclude-members:`` nor ``excluded`` names.

    """
    lines: list[str] = text.splitlines()
    found: set[str] = set()
    module: str | None = None
    known: bool = True
    scopes: list[tuple[int, str | None]] = []  # each open directive's indent and, for a scope, its id
    for index, line in enumerate(lines):
        indent = len(line) - len(line.lstrip())
        while line.strip() and scopes and scopes[-1][0] >= indent:
            scopes.pop()
        if (match := MODULE.match(line)) is not None:
            known = not indent  # one indented under another is not tracked, up to the next at the top level
            module = None if match['name'] == 'None' else match['name']
            continue
        if DOMAIN.match(line) is not None:
            scopes.append((indent, None))
            continue
        match = AUTODOC.match(line)
        if match is None:
            continue
        if not known or scopes and scopes[-1][1] is None:  # only a top-level scope holds an id
            name = None
        else:
            name = entry(match['kind'], match['name'], module, scopes[-1][1] if scopes else None)
        scope = name if match['kind'] in SCOPES and not scopes else None
        scopes.append((indent, scope))
        options: list[str] = []
        for option in (body.strip() for body in _body(lines, index, indent)):
            if not option.startswith(':'):
                break
            options.append(option)
        if name is None or any(option.split()[0] in NO_INDEX for option in options):
            continue
        found.add(name)
        listed = [_names(option) for option in options if option.split()[0] == ':members:']
        if scope is not None and code is not None and listed:
            skipped = excluded.union(*(_names(option) for option in options
                                       if option.split()[0] == ':exclude-members:'))
            found.update(f'{scope}.{member}' for member in written(code, scope)
                         if (not listed[0] or member in listed[0]) and member not in skipped)
    return found


def faults(page: pathlib.Path, root: pathlib.Path, code: pathlib.Path | None = None,
           excluded: frozenset[str] = frozenset()) -> list[str]:
    """Each ``click`` in a diagram on ``page`` that is no link to an entry a document under ``root`` writes, its
    ``:members:`` read from the sources under ``code`` less ``excluded``, as :func:`anchors` reads them."""
    found: list[str] = []
    docname = page.relative_to(root).with_suffix('').as_posix()
    for statements in diagrams(page.read_text(encoding='utf-8')):
        for statement in statements:
            click = CLICK.match(statement)
            if click is None:
                continue
            where = f'{docname}: click {click["node"]}'
            link = LINK.match(click['rest'])
            if link is None:
                found.append(f"{where}: not a link, and securityLevel 'strict' drops a callback")
                continue
            target = link['target']
            href, _, anchor = target.partition('#')
            if href.startswith('/') or ':' in href or href and not href.endswith('.html') or not anchor:
                found.append(f'{where}: {target} is not <page>.html#<anchor> relative to its page, nor #<anchor>')
                continue
            doc = docname
            if href:
                doc = posixpath.normpath(posixpath.join(posixpath.dirname(docname), href.removesuffix('.html')))
            source = root / f'{doc}.rst'
            if doc.startswith('..') or not source.is_file():
                found.append(f'{where}: {target} names no document under {root.name}/')
            elif anchor not in anchors(source.read_text(encoding='utf-8'), code, excluded):
                found.append(f'{where}: {target} names no indexed entry a directive on {doc}.rst names')
    return found


def defaults() -> dict[str, object]:
    """``autodoc_default_options`` in :file:`docs/source/conf.py`, ``{}`` where it sets none."""
    return assignment('autodoc_default_options') or {}


def default_exclusions() -> frozenset[str]:
    """The names ``autodoc_default_options`` excludes from every directive's members."""
    value = defaults().get('exclude-members', '')
    return frozenset(name.strip() for name in str(value).split(',') if name.strip())


class ClickTargetTests(unittest.TestCase):
    """Each ``click`` target is the ``id`` the HTML build writes for an entry, as :func:`anchors` derives it."""

    def setUp(self) -> None:
        docs()
        self.pages = sorted(SOURCE_DIR.rglob('*.rst'))

    def test_every_link_names_an_entry_the_build_writes(self) -> None:
        """A target the build does not write leaves its node a dead link, and ``-n`` does not see it."""
        self.assertEqual([fault for page in self.pages
                          for fault in faults(page, SOURCE_DIR, ROOT, default_exclusions())], [])

    def test_the_check_reports_each_fault(self) -> None:
        """A callback, an absolute target, a missing document or one above the root, a missing entry, an unindexed
        one, a member clicked by its bare name and one only ``:members:`` writes are each named, as is a name under a
        module, a class or an exception clicked by any ``id`` but the one the build writes, and an entry the check
        derives none for; a ``mermaid`` directive in another case is read too, and an autodoc one is not. A click
        on a node whose id is no bare word, or spaced wider, is read too, and one Mermaid takes for a callback, its
        ``href`` unspaced or in another case, is named. Without sources, ``:members:`` adds no entry."""
        # Each other kind DOMAIN names, hand-written on 'odd' with an autodoc directive in it, whose entry the build
        # writes under the class the hand-written one names or is: the id it would take at the top level is dead.
        hands = ('exception', 'function', 'decorator', 'data', 'method', 'classmethod', 'attribute', 'property')
        pages = {
            'api': ['.. autoclass:: pkg.mod.Cls', '   :members:', '', '   .. autoattribute:: pkg.mod.Cls.attr',
                    '   .. automethod:: meth', '', '.. autoclass:: pkg.mod.Hidden', '   :members:', '   :no-index:', '',
                    '.. autoclass:: pkg.mod.Old', '   :noindex:', '', '.. autoclass:: pkg.mod.Shown', '',
                    '   :no-index:'],
            'mod': ['.. module:: pkg.mod', '', '.. autofunction:: foo', '.. automethod:: Inner.y',
                    '.. automethod:: pkg.mod.Inner.z', '.. automethod:: lone', '.. autofunction:: othermod.foo',
                    '.. autodecorator:: deco', '.. autoproperty:: Inner.p', '.. autodata:: othermod.D',
                    '.. autofunction:: outerf', '', '   .. autofunction:: innerf', '', '.. autoclass:: Cls', '',
                    '   .. automethod:: meth', '   .. automethod:: Inner.x', '   .. automethod:: Cls.other',
                    '   .. autoproperty:: prop', '   .. autofunction:: pkg.mod.foo', '   .. autofunction:: Inner.f',
                    '   .. autofunction:: Cls.g', '   .. automethod:: pkg.mod.Inner.w', '',
                    '.. autoexception:: Err', '', '   .. autoattribute:: code', '', '.. currentmodule:: None', '',
                    '.. autofunction:: bar'],
            'odd': ['.. automodule:: pkg.odd', '', '.. autofunction:: top', '', '.. autoclass:: pkg.odd.Outer', '',
                    '   .. autoclass:: Inner', '', '      .. automethod:: deep', '', '.. class:: Hand', '',
                    '   .. automethod:: meth', '   .. autofunction:: helper', '', '.. py:class:: PyHand', '',
                    '   .. autofunction:: py_helper', '', '.. staticmethod:: smeth', '',
                    '   .. autofunction:: s_helper', '', '.. py:type:: Alias', '', '   .. autofunction:: t_helper',
                    '', '.. CLASS:: Hand2', '', '   .. autofunction:: c_helper', '',
                    *(line for hand in hands for line in (f'.. {hand}:: Hand.h_{hand}', '',
                                                          f'   .. autofunction:: {hand}_helper', '')),
                    '.. autofunction:: sig(a)', '',
                    '.. py:currentmodule:: pkg.other', '', '.. autofunction:: other', '', '.. MODULE:: pkg.third',
                    '', '.. autofunction:: third', '', '.. only:: html', '', '   .. module:: pkg.odd', '',
                    '.. autofunction:: after', '', '.. module:: pkg.odd', '', '.. autofunction:: again'],
            # Not built: autodoc crashes the build on a directive not opening with a lowercase ``auto``, and writes
            # no entry for one whose kind is in another case, logging an error.
            'up': ['.. module:: pkg.up', '', '.. AUTOFUNCTION:: foo', '.. autoFunction:: baz',
                   '.. AUTOMODULE:: pkg.up2', '', '.. autofunction:: bar'],
        }
        # live: ids a Sphinx 9.2.0 build of these pages writes and the check derives; dead: a shape's misreadings,
        # and ids that build writes for a shape the check derives none for.
        live = ('api.html#pkg.mod.Shown', 'mod.html#pkg.mod.foo', 'mod.html#pkg.mod.Inner.y',
                'mod.html#pkg.mod.Inner.z', 'mod.html#othermod.foo', 'mod.html#pkg.mod.deco',
                'mod.html#pkg.mod.Inner.p', 'mod.html#othermod.D', 'mod.html#pkg.mod.outerf',
                'mod.html#pkg.mod.Cls', 'mod.html#pkg.mod.Cls.Inner.x',
                'mod.html#pkg.mod.Cls.other', 'mod.html#pkg.mod.Cls.prop', 'mod.html#pkg.mod.Err',
                'mod.html#pkg.mod.Err.code', 'odd.html#pkg.odd.top', 'odd.html#pkg.odd.Outer.Inner',
                'odd.html#pkg.other.other', 'odd.html#pkg.third.third', 'odd.html#pkg.odd.again')
        dead = ('api.html#pkg.mod.Old', 'mod.html#foo', 'mod.html#Inner.y', 'mod.html#pkg.mod.lone',
                'mod.html#pkg.mod.othermod.foo', 'mod.html#Inner.p', 'mod.html#Cls', 'mod.html#Inner.x',
                'mod.html#pkg.mod.Inner.x', 'mod.html#pkg.mod.Cls.Cls.other', 'mod.html#pkg.mod.Cls.foo',
                'mod.html#pkg.mod.Cls.pkg.mod.foo', 'mod.html#pkg.mod.Cls.Inner.f', 'mod.html#pkg.mod.Cls.g',
                'mod.html#pkg.mod.Cls.pkg.mod.Inner.w', 'mod.html#Err.code', 'mod.html#code',
                'mod.html#pkg.mod.bar', 'mod.html#None.bar', 'mod.html#bar', 'odd.html#top',
                'odd.html#pkg.odd.Outer.Inner.deep', *(f'odd.html#pkg.odd.{hand}_helper' for hand in hands),
                'odd.html#pkg.odd.Hand.meth', 'odd.html#pkg.odd.helper', 'odd.html#pkg.odd.py_helper',
                'odd.html#pkg.odd.s_helper', 'odd.html#pkg.odd.t_helper', 'odd.html#pkg.odd.c_helper',
                'odd.html#pkg.odd.sig', 'odd.html#pkg.odd.sig(a)', 'odd.html#pkg.other.third',
                'odd.html#pkg.odd.after', 'mod.html#pkg.mod.othermod.D', 'mod.html#pkg.mod.outerf.innerf',
                'mod.html#pkg.mod.innerf', 'up.html#pkg.up.foo', 'up.html#pkg.up.baz', 'up.html#pkg.up2.bar')
        with tempfile.TemporaryDirectory() as scratch:
            root = pathlib.Path(scratch) / 'source'
            (root / 'sub').mkdir(parents=True)
            for name, lines in pages.items():
                (root / f'{name}.rst').write_text('\n'.join(lines) + '\n', encoding='utf-8')
            # A document above the root, where click H's target lands, is still none under it.
            (root.parent / 'api.rst').write_text('\n'.join(pages['api']) + '\n', encoding='utf-8')
            (root / 'sub' / 'page.rst').write_text('click A href "../api.html#pkg.mod.Cls"\n'
                                                   '\n'
                                                   '.. mermaid::\n'
                                                   '\n'
                                                   '   flowchart TD\n'
                                                   '       click A href "../api.html#pkg.mod.Cls"\n'
                                                   '       click B "../api.html#pkg.mod.Cls.attr" "tooltip" _self\n'
                                                   '       click C callback\n'
                                                   '       click D href "/api.html#pkg.mod.Cls"\n'
                                                   '       click E href "https://example.com/api.html#pkg.mod.Cls"\n'
                                                   '       click F href "../api.html"\n'
                                                   '       click G href "gone.html#pkg.mod.Cls"\n'
                                                   '       click H href "../../api.html#pkg.mod.Cls"\n'
                                                   '       click I href "../api.html#pkg.mod.Gone"\n'
                                                   '       click J href "../api.html#pkg.mod.Hidden"\n'
                                                   '       click L href "../api.html#meth"\n'
                                                   '       click M href "../api.html#pkg.mod.Cls.meth"\n'
                                                   '       click N href "../api.html#pkg.mod.Cls.other"\n'
                                                   '       click P-1 href "../api.html#pkg.mod.Gone"\n'
                                                   '       click  Q href "../api.html#pkg.mod.Gone"\n'
                                                   '       click R href"../api.html#pkg.mod.Cls"\n'
                                                   '       click S HREF "../api.html#pkg.mod.Cls"\n'
                                                   + ''.join(f'       click {kind}{index} href "../{target}"\n'
                                                             for kind, targets in (('L', live), ('D', dead))
                                                             for index, target in enumerate(targets)) +
                                                   '\n'
                                                   'click K href "../api.html#pkg.mod.Gone"\n'
                                                   '\n'
                                                   '.. MERMAID::\n'
                                                   '\n'
                                                   '   flowchart TD\n'
                                                   '       click O href "../api.html#pkg.mod.Gone"\n', encoding='utf-8')
            self.assertEqual(faults(root / 'sub' / 'page.rst', root), [
                "sub/page: click C: not a link, and securityLevel 'strict' drops a callback",
                'sub/page: click D: /api.html#pkg.mod.Cls is not <page>.html#<anchor> relative to its page,'
                ' nor #<anchor>',
                'sub/page: click E: https://example.com/api.html#pkg.mod.Cls'
                ' is not <page>.html#<anchor> relative to its page, nor #<anchor>',
                'sub/page: click F: ../api.html is not <page>.html#<anchor> relative to its page, nor #<anchor>',
                'sub/page: click G: gone.html#pkg.mod.Cls names no document under source/',
                'sub/page: click H: ../../api.html#pkg.mod.Cls names no document under source/',
                'sub/page: click I: ../api.html#pkg.mod.Gone names no indexed entry a directive on api.rst names',
                'sub/page: click J: ../api.html#pkg.mod.Hidden names no indexed entry a directive on api.rst names',
                'sub/page: click L: ../api.html#meth names no indexed entry a directive on api.rst names',
                'sub/page: click N: ../api.html#pkg.mod.Cls.other names no indexed entry a directive on api.rst names',
                'sub/page: click P-1: ../api.html#pkg.mod.Gone names no indexed entry a directive on api.rst names',
                'sub/page: click Q: ../api.html#pkg.mod.Gone names no indexed entry a directive on api.rst names',
                "sub/page: click R: not a link, and securityLevel 'strict' drops a callback",
                "sub/page: click S: not a link, and securityLevel 'strict' drops a callback",
                *(f'sub/page: click D{index}: ../{target} names no indexed entry a directive on '
                  f'{target.split(".")[0]}.rst names'
                  for index, target in enumerate(dead)),
                'sub/page: click O: ../api.html#pkg.mod.Gone names no indexed entry a directive on api.rst names',
            ])

    def test_a_link_within_its_page_reads_that_page(self) -> None:
        """``#<anchor>`` alone names an entry on the click's own page, as ``<page>.html#<anchor>`` does; an entry
        only another page writes, and a bare ``#`` or ``.html``-less target, are named."""
        with tempfile.TemporaryDirectory() as scratch:
            root = pathlib.Path(scratch)
            (root / 'sub').mkdir()
            (root / 'other.rst').write_text('.. module:: pkg.other\n\n.. autofunction:: there\n', encoding='utf-8')
            (root / 'sub' / 'page.rst').write_text('.. module:: pkg.page\n'
                                                   '\n'
                                                   '.. mermaid::\n'
                                                   '\n'
                                                   '   flowchart TD\n'
                                                   '       click A href "#pkg.page.here"\n'
                                                   '       click B href "page.html#pkg.page.here"\n'
                                                   '       click C "#pkg.page.here"\n'
                                                   '       click D href "#pkg.page.gone"\n'
                                                   '       click E href "#pkg.other.there"\n'
                                                   '       click F href "../other.html#pkg.other.there"\n'
                                                   '       click G href "#"\n'
                                                   '       click H href "page#pkg.page.here"\n'
                                                   '\n'
                                                   '.. autofunction:: here\n', encoding='utf-8')
            self.assertEqual(faults(root / 'sub' / 'page.rst', root), [
                'sub/page: click D: #pkg.page.gone names no indexed entry a directive on sub/page.rst names',
                'sub/page: click E: #pkg.other.there names no indexed entry a directive on sub/page.rst names',
                'sub/page: click G: # is not <page>.html#<anchor> relative to its page, nor #<anchor>',
                'sub/page: click H: page#pkg.page.here is not <page>.html#<anchor> relative to its page, nor #<anchor>',
            ])


class MembersTests(unittest.TestCase):
    """A class's ``:members:`` adds the members :func:`written` derives, and lorem's are pinned."""

    #: A module holding a class whose body defines one member of each shape.
    CODE = ('class Cls:\n'
            '    """A class."""\n'
            '\n'
            '    #: An attribute, which :func:`written` does not read.\n'
            '    attr = 1\n'
            '\n'
            '    def __init__(self):\n'
            '        """Napoleon writes it, which the check does not derive."""\n'
            '\n'
            '    def meth(self):\n'
            '        """Documented."""\n'
            '\n'
            '    async def ameth(self):\n'
            '        """Documented."""\n'
            '\n'
            '    @property\n'
            '    def prop(self):\n'
            '        """Documented."""\n'
            '\n'
            '    def bare(self):\n'
            '        pass\n'
            '\n'
            '    def _private(self):\n'
            '        """Documented, and private."""\n'
            '\n'
            '    def hidden(self):\n'
            '        """Documented.\n'
            '\n'
            '        :meta private:\n'
            '        """\n'
            '\n'
            '    class Nested:\n'
            '        """A nested class, which the check does not derive."""\n'
            '\n'
            '\n'
            'def meth():\n'
            '    """A function outside the class."""\n'
            '\n'
            '\n'
            'class Err(Exception):\n'
            '    def code(self):\n'
            '        """Documented."""\n')

    def test_members_adds_what_the_source_documents(self) -> None:
        """Each documented public method or property is added under the class's ``id``, by a bare ``:members:``, at
        a top-level class or exception directive found in a module's ``.py`` or its package's ``__init__.py``;
        nothing else in the class is, nor a directive without ``:members:`` or with ``:no-index:``, nested under
        another or naming a class no source holds."""
        with tempfile.TemporaryDirectory() as scratch:
            code = pathlib.Path(scratch)
            (code / 'pkg' / 'sub').mkdir(parents=True)
            (code / 'pkg' / 'mod.py').write_text(self.CODE, encoding='utf-8')
            (code / 'pkg' / 'sub' / '__init__.py').write_text(self.CODE, encoding='utf-8')
            self.assertEqual(written(code, 'pkg.mod.Cls'), {'meth', 'ameth', 'prop'})
            self.assertEqual(written(code, 'pkg.sub.Cls'), {'meth', 'ameth', 'prop'})
            self.assertEqual(written(code, 'pkg.mod.Err'), {'code'})
            for scope in ('pkg.mod.Gone', 'pkg.gone.Cls', 'pkg.mod.Cls.Nested', 'Cls', 'pkg.mod.meth'):
                with self.subTest(scope=scope):
                    self.assertEqual(written(code, scope), set())
            text = '\n'.join(('.. module:: pkg.mod', '', '.. autoclass:: Cls', '   :members:', '',
                              '.. autoexception:: Err', '   :show-inheritance:', '   :members:', '',
                              '.. autoclass:: pkg.sub.Cls', '', '.. autoclass:: pkg.mod.Cls', '   :members:',
                              '   :no-index:', '', '.. class:: Hand', '', '   .. autoclass:: Cls', '      :members:',
                              '', '.. autofunction:: meth', '   :members:', ''))
            self.assertEqual(anchors(text, code), {'pkg.mod.Cls', 'pkg.mod.Cls.meth', 'pkg.mod.Cls.ameth',
                                                   'pkg.mod.Cls.prop', 'pkg.mod.Err', 'pkg.mod.Err.code',
                                                   'pkg.sub.Cls', 'pkg.mod.meth'})
            self.assertEqual(anchors(text), {'pkg.mod.Cls', 'pkg.mod.Err', 'pkg.sub.Cls', 'pkg.mod.meth'})

    def test_members_keeps_to_what_the_options_name(self) -> None:
        """A ``:members:`` listing names adds those alone, and ``:exclude-members:``, ``+`` led or not, and the
        default exclusions drop theirs."""
        with tempfile.TemporaryDirectory() as scratch:
            code = pathlib.Path(scratch)
            (code / 'pkg').mkdir()
            (code / 'pkg' / 'mod.py').write_text(self.CODE, encoding='utf-8')
            cases = {
                ':members: meth, bare': ({'meth'}, frozenset()),
                ':members: +prop': ({'prop'}, frozenset()),
                ':members:\n   :exclude-members: meth,prop': ({'ameth'}, frozenset()),
                ':members:\n   :exclude-members: +ameth': ({'meth', 'prop'}, frozenset()),
                ':members:': ({'ameth', 'prop'}, frozenset({'meth'})),
            }
            for options, (members, excluded) in cases.items():
                with self.subTest(options=options, excluded=sorted(excluded)):
                    text = f'.. autoclass:: pkg.mod.Cls\n   {options}\n'
                    self.assertEqual(anchors(text, code, excluded),
                                     {'pkg.mod.Cls', *(f'pkg.mod.Cls.{member}' for member in members)})

    def test_lorem_links_the_members_its_source_documents(self) -> None:
        """The entries only ``:members:`` adds on :file:`docs/source/lorem/generator.rst` are ``LoremGenerator``'s
        documented members, exactly, and the diagram on :file:`docs/source/lorem/index.rst` clicks each (#220)."""
        docs()
        text = (SOURCE_DIR / 'lorem' / 'generator.rst').read_text(encoding='utf-8')
        self.assertEqual(written(ROOT, 'lorem.generator.LoremGenerator'), set(LOREM_MEMBERS))
        added = anchors(text, ROOT, default_exclusions()) - anchors(text)
        self.assertEqual(added, {f'lorem.generator.LoremGenerator.{member}' for member in LOREM_MEMBERS})
        overview = (SOURCE_DIR / 'lorem' / 'index.rst').read_text(encoding='utf-8')
        clicked = {link['target'] for statements in diagrams(overview) for statement in statements
                   if (click := CLICK.match(statement)) is not None
                   and (link := LINK.match(click['rest'])) is not None}
        self.assertLessEqual(added, {target.partition('#')[2] for target in clicked})

    def test_the_defaults_change_no_member_the_check_derives(self) -> None:
        """``autodoc_default_options`` sets no key but those :data:`DEFAULTS` names, which change no entry the
        check derives but by the exclusions it reads; those spare lorem's members, and conf.py connects no
        hook that could skip one."""
        docs()
        self.assertLessEqual(set(defaults()), DEFAULTS, 'teach written() the new default, or drop it')
        self.assertFalse(default_exclusions() & LOREM_MEMBERS)
        self.assertNotRegex(CONF.read_text(encoding='utf-8'), r'(?m)autodoc-skip-member|^def setup\(',
                            'a conf.py hook may skip a member written() counts')


if __name__ == '__main__':
    unittest.main()
