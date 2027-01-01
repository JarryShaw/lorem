# Configuration file for the Sphinx documentation builder.
#
# This file only contains a selection of the most common options. For a full
# list see the documentation:
# https://www.sphinx-doc.org/en/master/usage/configuration.html

from __future__ import annotations

import datetime
import faulthandler
import os
import re

# Read the Docs saves a command's output only when the command exits, so a build it
# kills at its 900 s limit logs nothing of Sphinx. There, a build still running
# after ``BUILD_WATCHDOG`` seconds prints every thread's stack and exits, so its log
# ends where it stalled; armed ahead of the other imports, it covers them too. The
# bound leaves 300 s of the limit for Read the Docs' checkout and install.
BUILD_WATCHDOG = 600
if os.environ.get('READTHEDOCS'):
    faulthandler.dump_traceback_later(BUILD_WATCHDOG, exit=True)

import lorem  # noqa: E402

# -- Path setup --------------------------------------------------------------

# If extensions (or modules to document with autodoc) are in another directory,
# add these directories to sys.path here. If the directory is relative to the
# documentation root, use os.path.abspath to make it absolute, like shown here.
#
# import os
# import sys
# sys.path.insert(0, os.path.abspath('.'))


# -- Project information -----------------------------------------------------

project = 'lorem'
copyright = f'2019-{datetime.date.today().year}, Jarry Shaw'  # pylint: disable=redefined-builtin
author = 'Jarry Shaw'

# The full version, including alpha/beta/rc tags
release = lorem.__version__


# -- General configuration ---------------------------------------------------

# Add any Sphinx extension module names here, as strings. They can be
# extensions coming with Sphinx (named 'sphinx.ext.*') or your custom
# ones.
extensions = [
    'sphinx.ext.viewcode',
    'sphinx.ext.intersphinx',
    'sphinx.ext.autodoc',
    'sphinx.ext.extlinks',
    'sphinx.ext.napoleon',
    'sphinx.ext.todo',

    'sphinx_autodoc_typehints',

    'sphinxext.opengraph',

    'sphinx_copybutton',

    'sphinxcontrib.mermaid',
]

# Roles for tracker references, since a bare ``#NNN`` renders as plain text. Each
# caption is ``#%s``, so converting a bare citation keeps its rendered text, and
# ``:discussion:`` links a number that is a GitHub Discussion rather than an issue.
extlinks = {
    'issue': ('https://github.com/JarryShaw/lorem/issues/%s', '#%s'),
    'pr': ('https://github.com/JarryShaw/lorem/pull/%s', '#%s'),
    'discussion': ('https://github.com/JarryShaw/lorem/discussions/%s', '#%s'),
}

intersphinx_mapping = {
    'python': ('https://docs.python.org/3', None),
}

# Bounds the connect and each read of every inventory fetch, in seconds. Sphinx's
# default is none, so a host that accepts and never answers stalls the build; 30 is
# Sphinx's own ``linkcheck_timeout`` default.
intersphinx_timeout = 30

autodoc_default_options = {
    'member-order': 'bysource',
    'exclude-members': '__weakref__',
    'show-inheritance': True,
}
autodoc_typehints = 'signature'
# NOTE: a default renders as its source text, so ``pool`` reads ``_TEXT`` rather
# than the tuple of every word, and ``sep`` reads ``os.linesep``, not the host's.
autodoc_preserve_defaults = True
autoclass_content = 'class'

# Napoleon settings
napoleon_google_docstring = True
napoleon_numpy_docstring = True
napoleon_include_init_with_doc = True
# NOTE: off, so ``:members:`` lists no private name; one a public docstring or a user
# page links to takes a directive of its own, as ``_TEXT`` does.
napoleon_include_private_with_doc = False
napoleon_include_special_with_doc = True
napoleon_use_admonition_for_examples = True
napoleon_use_admonition_for_notes = True
napoleon_use_admonition_for_references = True
napoleon_use_ivar = True
napoleon_use_param = True
napoleon_use_rtype = True
napoleon_use_keyword = True
napoleon_custom_sections = None
napoleon_preprocess_types = True
napoleon_attr_annotations = True

todo_include_todos = True

typehints_fully_qualified = False
always_document_param_types = False
typehints_document_rtype = True
# NOTE: a ``:rtype: None`` repeats the signature, and one inserted before a
# docstring's trailing directive splits that directive from its content.
typehints_document_rtype_none = False
# NOTE: a union renders as ``X | Y``, as annotated. Otherwise, on Python 3.11,
# sphinx-autodoc-typehints links ``typing.Union`` as data, which ``-n`` fails.
always_use_bars_union = True

# NOTE: ``True`` adds every documented object to furo's page-local table of contents,
# where the API page's headings would be lost among its members' entries.
toc_object_entries = False

# Add any paths that contain templates here, relative to this directory.
templates_path = ['_templates']

# List of patterns, relative to source directory, that match files and
# directories to ignore when looking for source files.
# This pattern also affects html_static_path and html_extra_path.
exclude_patterns: list[str] = []


# -- Options for HTML output -------------------------------------------------

# The theme to use for HTML and HTML Help pages.  See the documentation for
# a list of builtin themes.
#
html_theme = 'furo'

# Add any paths that contain custom static files (such as style sheets) here,
# relative to this directory. They are copied after the builtin static files,
# so a file named "default.css" will overwrite the builtin "default.css".
html_static_path = ['_static']

#: Whether Read the Docs is building this, which sets ``READTHEDOCS`` and gives the
#: version's URL in ``READTHEDOCS_CANONICAL_URL``.
READTHEDOCS = bool(os.environ.get('READTHEDOCS'))
#: This build's version, by its Read the Docs slug: ``READTHEDOCS_VERSION`` there,
#: and ``stable`` on GitHub Pages, whose build of ``main`` Read the Docs' ``stable``
#: mirrors.
DOCS_VERSION = os.environ['READTHEDOCS_VERSION'] if READTHEDOCS else 'stable'
#: What Read the Docs builds it from: ``branch``, ``tag``, or ``external`` for a
#: pull request.
DOCS_VERSION_TYPE = os.environ.get('READTHEDOCS_VERSION_TYPE', '') if READTHEDOCS else 'branch'
#: The branch or tag Read the Docs checks out, or a pull request's number.
DOCS_GIT_IDENTIFIER = os.environ.get('READTHEDOCS_GIT_IDENTIFIER', '') if READTHEDOCS else ''
#: The branch Read the Docs builds as ``latest``: the project's default branch, a
#: setting of the Read the Docs project that nothing here can read.
LATEST_BRANCH = 'develop'
#: Whether it documents a release tag: a tag's own build, or an ``rtd/<tag>`` branch,
#: the tag plus a .readthedocs.yaml, which Read the Docs serves under the tag's slug.
#: Read the Docs builds ``stable`` from the newest release tag where no ``stable``
#: branch exists, so a ``stable`` or ``latest`` build is never a tag's own.
DOCS_TAG = DOCS_VERSION not in ('stable', 'latest') and (
    DOCS_VERSION_TYPE == 'tag'
    or (DOCS_VERSION_TYPE == 'branch' and DOCS_GIT_IDENTIFIER == f'rtd/{DOCS_VERSION}'))
#: The release tags Read the Docs' automation rule builds as they are pushed.
AUTOMATED_RELEASE = re.compile(r'v\d+\.\d+\.\d+(?:\.post\d+)?')

# The branch the edit button edits, the one the build came from: ``main`` for
# ``stable`` and GitHub Pages, which serve its build, and for a release tag the
# automation rule builds, which is cut there; :data:`LATEST_BRANCH` for ``latest``;
# ``develop`` for any other tag and for a pull request, whose branch Read the Docs
# does not expose; and its own for any other branch, an ``rtd/<tag>`` one included.
# Read the Docs sets them as
# https://docs.readthedocs.com/platform/stable/reference/environment-variables.html says.
if DOCS_VERSION == 'stable':
    DOCS_BRANCH = 'main'
elif DOCS_VERSION == 'latest':
    DOCS_BRANCH = LATEST_BRANCH
elif DOCS_VERSION_TYPE == 'external':
    DOCS_BRANCH = 'develop'
elif DOCS_VERSION_TYPE == 'branch':
    DOCS_BRANCH = DOCS_GIT_IDENTIFIER
elif DOCS_VERSION_TYPE == 'tag':
    DOCS_BRANCH = 'main' if AUTOMATED_RELEASE.fullmatch(DOCS_GIT_IDENTIFIER) else 'develop'
else:
    DOCS_BRANCH = 'main'
#: The GitHub repository, which the footer links and the edit button edits.
REPOSITORY = 'https://github.com/JarryShaw/lorem'

# Theme options are theme-specific and customize the look and feel of a theme
# further.  For a list of options available for each theme, see the
# documentation.
html_theme_options = {
    'sidebar_hide_name': False,
    'navigation_with_keys': True,
    'top_of_page_button': 'edit',

    'source_repository': f'{REPOSITORY}/',
    'source_branch': DOCS_BRANCH,
    'source_directory': 'docs/source/',

    # The GitHub mark in the footer, as furo's documentation gives it.
    'footer_icons': [
        {
            'name': 'GitHub',
            'url': REPOSITORY,
            'html': """
                <svg stroke="currentColor" fill="currentColor" stroke-width="0" viewBox="0 0 16 16">
                    <path fill-rule="evenodd" d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0 0 16 8c0-4.42-3.58-8-8-8z"></path>
                </svg>
            """,
            'class': '',
        },
    ],

    'light_css_variables': {
        'font-stack': 'Georgia, serif',
        'font-stack--monospace': "'Consolas', 'Menlo', 'DejaVu Sans Mono', 'Bitstream Vera Sans Mono', monospace",
    },
    'dark_css_variables': {
        'font-stack': 'Georgia, serif',
        'font-stack--monospace': "'Consolas', 'Menlo', 'DejaVu Sans Mono', 'Bitstream Vera Sans Mono', monospace",
    },
}
html_title = 'lorem'
# The logo: the SVG in the sidebar for both modes, its PNG export as the favicon (#159).
html_logo = '../Lorem.svg'
html_favicon = '../Lorem.png'
# furo's own sidebar list, from its ``theme.conf``, with the switch between the
# documentation's versions under the brand.
html_sidebars = {
    '**': [
        'sidebar/brand.html',
        'sidebar/versions.html',
        'sidebar/search.html',
        'sidebar/scroll-start.html',
        'sidebar/navigation.html',
        'sidebar/ethical-ads.html',
        'sidebar/scroll-end.html',
        'sidebar/variant-selector.html',
    ],
}

#: The GitHub Pages site root, which serves ``main``'s build.
GITHUB_PAGES = 'https://jarryshaw.github.io/lorem/'

# Where this build is served, which each page's canonical link and Open Graph URL
# name: the version's own URL on Read the Docs, and otherwise GitHub Pages.
if READTHEDOCS:
    ogp_site_url = os.environ['READTHEDOCS_CANONICAL_URL']
else:
    ogp_site_url = GITHUB_PAGES
html_baseurl = ogp_site_url

#: Where Read the Docs serves each version, under its slug.
READ_THE_DOCS = 'https://lorem.jarryshaw.me/en/'

# The release this build documents, by its slug: a tag's own, and on ``stable`` the
# one ``main`` last released, where Read the Docs builds it.
if DOCS_TAG:
    DOCS_RELEASE: str | None = DOCS_VERSION
elif DOCS_VERSION == 'stable' and AUTOMATED_RELEASE.fullmatch(f'v{release}'):
    DOCS_RELEASE = f'v{release}'
else:
    DOCS_RELEASE = None

#: What the switch calls ``latest``, by the branch it builds.
LATEST_LABEL = f'latest ({LATEST_BRANCH})'

# What the switch calls this build.
if DOCS_VERSION_TYPE == 'external':
    DOCS_VERSION_LABEL = f'pull request #{DOCS_VERSION}'
elif DOCS_VERSION == 'stable':
    DOCS_VERSION_LABEL = f'{release} (stable)'
elif DOCS_VERSION == 'latest':
    DOCS_VERSION_LABEL = LATEST_LABEL
elif DOCS_TAG and DOCS_VERSION.startswith('v'):
    DOCS_VERSION_LABEL = DOCS_VERSION.removeprefix('v')
else:
    DOCS_VERSION_LABEL = DOCS_VERSION

#: The switch's versions, as each slug and its label. Each but ``stable`` opens the
#: same page in that version on Read the Docs, bar this build's own.
DOCS_SWITCH = [('stable', 'stable'), ('latest', LATEST_LABEL),
               *([(DOCS_RELEASE, DOCS_RELEASE)] if DOCS_RELEASE else [])]
#: Where the switch's ``stable`` opens the same page: on the other host, as GitHub
#: Pages and Read the Docs' ``stable`` both serve ``main``'s build.
DOCS_STABLE = GITHUB_PAGES if READTHEDOCS else f'{READ_THE_DOCS}stable/'

# What ``_templates/sidebar/versions.html`` reads.
# Every key is a ``docs_*`` one: a ``READTHEDOCS`` or ``versions`` key would turn on
# furo's own Read the Docs templates, whose context Read the Docs does not supply.
html_context = {
    'docs_read_the_docs': READ_THE_DOCS,
    'docs_version': DOCS_VERSION,
    'docs_version_label': DOCS_VERSION_LABEL,
    'docs_switch': DOCS_SWITCH,
    'docs_stable': DOCS_STABLE,
    'docs_on_read_the_docs': READTHEDOCS,
}

# Mermaid diagrams render at their natural size and shrink only to fit the page
# width. The ``sphinxcontrib-mermaid`` defaults -- ``mermaid_height = '500px'`` with
# the SVG stretched to the full page width -- fit every diagram into the same fixed
# box, so a tall diagram shrinks until its text cannot be read. ``useMaxWidth`` has
# to be off as well, or Mermaid writes ``width="100%"`` on the SVG in place of its
# own size and ``fit-content`` has nothing to size the box from. Each diagram type
# reads its own copy, so a new type needs its own entry. ``startOnLoad`` repeats the
# plugin's default, which this setting replaces wholesale. ``_static/mermaid.css``
# centres a diagram narrower than the page, as the plugin's full-width box does.
#
# ``securityLevel`` repeats Mermaid's default. Its schema says ``'strict'`` disables
# ``click``, but only a callback needs ``'loose'``: an ``href`` link still renders as
# an SVG ``<a>``.
#
# ``mermaid_version`` pins the release, since unset it is the plugin's own default,
# which moves with each plugin release. 12.4.1's defaults -- the ELK layout, the neo
# look, 120px wrapping and a 120px minimum node width -- re-lay out and squeeze the
# diagrams, so ``layout``, ``look``, ``wrappingWidth`` and ``minNodeWidth`` restore
# the classic rendering; the plugin sets ``theme`` itself. A flowchart label is plain
# text, so it writes ``_`` as it is.
mermaid_version = '12.4.1'
mermaid_width = 'fit-content'
mermaid_height = 'auto'
mermaid_init_config = {
    'startOnLoad': False,
    'securityLevel': 'strict',
    'layout': 'dagre',
    'look': 'classic',
    'flowchart': {'useMaxWidth': False, 'wrappingWidth': 200, 'minNodeWidth': 0},
    'state': {'useMaxWidth': False, 'wrappingWidth': 200, 'minNodeWidth': 0},
    'sequence': {'useMaxWidth': False},
}
html_css_files = ['mermaid.css', 'versions.css']
