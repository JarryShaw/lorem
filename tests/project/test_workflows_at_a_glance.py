# -*- coding: utf-8 -*-
"""#163: the workflows page's *At a Glance* table and run graph, against the workflow files.

:file:`docs/source/contributing/workflows.rst` tabulates each file under
:file:`.github/workflows/` with its triggers, and draws the runs one workflow starts
in another. Nothing else reads either, so either can drift from the files unnoticed.
Ported from DictDumper's :file:`tests/project/test_workflows_at_a_glance.py`
(DictDumper#296), itself from PyPCAPKit's (PyPCAPKit#1732).

* :class:`TableTests` -- one row per file: its ``name:``, its ``push`` and
  ``pull_request`` branches or tags, *any branch* for a pull request naming none,
  its ``schedule`` in UTC, and its other events in the file's order, a
  ``workflow_run`` with the workflows it is of.
* :class:`GraphTests` -- each ``.. mermaid::`` block under *The Graph*. A node is a
  workflow's where its label is the workflow's ``name:``, as the table's first
  column and ``workflow_run`` give it; any other node stands for the runs a ``push``
  or ``pull_request`` edge into it starts, naming the branch or the
  ``pull_request_target`` workflows. Thick edges are the ``workflow_run`` triggers,
  and solid ones the events the files show a job raising: a dispatch in a ``run:``
  step, and, through the release App's token, a published release and a pull
  request opened or moved, which takes ``contents`` and ``pull-requests`` write.
  Which ref a job pushes is up to its :file:`util/` script, so a ``push`` edge needs
  only a job holding the deploy key or the App's ``contents: write``.

Each check has a fault test on a copy of the page or the files with one fact broken.
The workflows are read with PyYAML, which the test legs do not install, so these skip
there; the source distribution ships neither the page nor :file:`.github/`, so they
skip there too, and fail a checkout missing either.

"""

import collections
import copy
import html
import itertools
import pathlib
import re
import unittest

try:
    import yaml
except ImportError:  # the test legs install nothing
    yaml = None

ROOT = pathlib.Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / '.github' / 'workflows'
DOC = ROOT / 'docs' / 'source' / 'contributing' / 'workflows.rst'
#: Whether this tree is a source distribution, which carries ``PKG-INFO`` at its root.
SDIST = (ROOT / 'PKG-INFO').is_file()

#: The table's header: the events given a column each, then the rest.
HEADER = ['Workflow', 'File', '``push``', '``pull_request``', '``schedule``', 'other']
COLUMNS = ('push', 'pull_request', 'schedule')
#: The ``pull_request`` cell of a trigger naming no base branch, which GitHub reads as any.
ANY_BRANCH = 'any branch'
#: A list-table cell, opening a row (``* -``) or not (``  -``), and a cell's next line.
CELL = re.compile(r'   (?P<row>[* ]) - (?P<text>.*)')
MORE = re.compile(r' {7}(?P<text>\S.*)')
#: A cron entry the table writes as a day and a time: any day of the month, any month.
CRON = re.compile(r'(?P<minute>\d+) (?P<hour>\d+) \* \* (?P<day>[0-6*])')
DAYS = {'0': 'Sun', '1': 'Mon', '2': 'Tue', '3': 'Wed', '4': 'Thu', '5': 'Fri', '6': 'Sat', '*': 'daily'}

#: A ``mermaid`` directive, capturing its indent.
MERMAID = re.compile(r'(?P<indent> *)\.\. mermaid::\s*')
#: A node, by id, with its ``["label"]`` where the statement gives one.
NODE = r'(?P<{0}>\w+)(?:\["(?P<{0}_label>[^"]*)"\])?'
#: An edge: its tail, its arrow, any ``|"event"|`` and its head.
EDGE = re.compile(NODE.format('tail')
                  + r' *(?P<arrow>~~~|[-=.]{2,}>|[-=]{3,}) *(?:\|"?(?P<event>[^"|]*)"?\| *)?'
                  + NODE.format('head'))
LONE = re.compile(NODE.format('node'))
#: The statements that draw no node and no edge.
QUIET = re.compile(r'(?:flowchart|graph) |acc(?:Title|Descr) *:|%%|(?:classDef|class|style|linkStyle|click) ')
#: The arrows: a ``workflow_run``, an event a job raises, and a link that only lays nodes out.
THICK, SOLID, HIDDEN = '==>', '-->', '~~~'
#: The head of a ``push`` or ``pull_request`` edge into a node that is no workflow's.
RUNS = '(the runs it starts)'

#: What raises an event that starts runs: the release App's token, a release it
#: publishes, the maintenance deploy key, and a dispatch, by file, in a ``run:`` step.
APP_TOKEN = 'actions/create-github-app-token'
RELEASE = 'softprops/action-gh-release'
SSH_AGENT = 'webfactory/ssh-agent'
DEPLOY_KEY = 'secrets.LOREM_ACTIONS_DEPLOY_KEY'
DISPATCH = re.compile(r'actions/workflows/(?P<api>[\w.-]+\.ya?ml)/dispatches|gh workflow run (?P<cli>[\w.-]+\.ya?ml)')


if yaml is not None:
    class _Loader(yaml.SafeLoader):  # pylint: disable=too-many-ancestors
        """PyYAML's safe loader, keeping each mapping's order, with the ``on:`` key a string.

        PyYAML reads a bare ``on`` as ``True``, and a dict keeps no order below Python
        3.7, where the *other* column would lose the file's order.

        """

    def _mapping(loader, node):
        loader.flatten_mapping(node)
        mapping = collections.OrderedDict()
        for key_node, value_node in node.value:
            key = loader.construct_object(key_node, deep=True)
            if key is True and key_node.value.lower() == 'on':
                key = 'on'
            mapping[key] = loader.construct_object(value_node, deep=True)
        return mapping

    _Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def load(path):
    """The workflow file at ``path``, parsed."""
    return yaml.load(path.read_text(encoding='utf-8'), Loader=_Loader)  # nosec B506: a SafeLoader subclass


def section(page, title):
    """The body of the section ``title`` of ``page``, up to the next heading."""
    found = re.search(r'^{}\n-+\n(?P<body>.*?)(?=^[^\n]+\n-{{3,}}\n|\Z)'.format(re.escape(title)), page, re.M | re.S)
    if found is None:
        raise AssertionError('{} has no section {!r}'.format(DOC.name, title))
    return found.group('body')


def listed(names):
    """``names`` as prose lists them: ``A``, ``A and B``, ``A, B and C``."""
    return names[0] if len(names) == 1 else '{} and {}'.format(', '.join(names[:-1]), names[-1])


def named(label, names):
    """The workflows ``label`` names, each by its whole name, a longer one first."""
    found = set()
    for name in sorted(names, key=len, reverse=True):
        pattern = r'(?<!\w){}(?!\w)'.format(re.escape(name))
        if re.search(pattern, label):
            found.add(name)
            label = re.sub(pattern, '\0', label)
    return found


def table_rows(page):
    """The *At a Glance* list-table's rows, cell by cell, past its header."""
    rows = []
    for line in section(page, 'At a Glance').splitlines():
        cell = CELL.fullmatch(line)
        more = MORE.fullmatch(line)
        if cell is not None:
            if cell.group('row') == '*' or not rows:
                rows.append([])
            rows[-1].append(cell.group('text').strip())
        elif rows and more is not None:
            rows[-1][-1] += ' ' + more.group('text').strip()
    if rows[:1] != [HEADER]:
        raise AssertionError('a table this test cannot read: its header is {}, not {}'.format(rows[:1], HEADER))
    return rows[1:]


def refs(on, event):
    """The cell of a ``push`` or ``pull_request`` trigger: its branches, or its tags, or :data:`ANY_BRANCH`."""
    if event not in on:
        return '--'
    trigger = on[event] or {}
    filters = [key for key in ('branches', 'tags') if key in trigger]
    if event == 'pull_request' and not {'branches', 'branches-ignore'} & set(trigger):
        return ANY_BRANCH
    if len(filters) != 1:
        raise AssertionError('a {} trigger this test cannot write: {!r}'.format(event, trigger))
    cell = ', '.join('``{}``'.format(ref) for ref in trigger[filters[0]])
    return cell if filters == ['branches'] else 'tags {}'.format(cell)


def times(on):
    """The cell of a ``schedule``: each entry's day and UTC time."""
    found = []
    for entry in on.get('schedule') or []:
        cron = CRON.fullmatch(str(entry.get('cron')))
        if cron is None:
            raise AssertionError('a schedule this test cannot write: {!r}'.format(entry))
        hour, minute = int(cron.group('hour')), int(cron.group('minute'))
        found.append('{} {:02d}:{:02d}'.format(DAYS[cron.group('day')], hour, minute))
    return ', '.join(found) or '--'


def expected_row(name, document):
    """The row the workflow file ``name``, parsed as ``document``, should have."""
    on = document['on']
    if not isinstance(on, dict):
        raise AssertionError('{}: an on: this test cannot read: {!r}'.format(name, on))
    other = []
    for event in on:
        if event == 'workflow_run':
            other.append('``workflow_run`` of {}'.format(listed(on[event]['workflows'])))
        elif event not in COLUMNS:
            other.append('``{}``'.format(event))
    return [document['name'], ':file:`{}`'.format(name), refs(on, 'push'), refs(on, 'pull_request'), times(on),
            ', '.join(other) or '--']


def table_problems(page, documents):
    """Every way the table disagrees with ``documents``, the parsed workflow files by name."""
    found = []
    rows = {}
    for row in table_rows(page):
        match = re.fullmatch(r':file:`(?P<name>[^`]+)`', row[1])
        name = match.group('name') if match else row[1]
        if name in rows:
            found.append('a second table row for {}'.format(name))
        rows[name] = row
    for name, document in sorted(documents.items()):
        want, row = expected_row(name, document), rows.pop(name, None)
        if row is None:
            found.append('no table row for {}'.format(name))
        elif row != want:
            found.append('{}: the row reads {}, the file gives {}'.format(name, row, want))
    return found + ['a table row for {}, which is no file'.format(name) for name in sorted(rows)]


def graphs(page):
    """The statements of each ``mermaid`` block under *The Graph*, stripped, blank lines dropped."""
    lines = section(page, 'The Graph').splitlines()
    found = []
    for index, line in enumerate(lines):
        directive = MERMAID.fullmatch(line)
        if directive is None:
            continue
        body = []
        for text in lines[index + 1:]:
            if text.strip() and len(text) - len(text.lstrip()) <= len(directive.group('indent')):
                break
            if text.strip():
                body.append(text.strip())
        found.append(body)
    if not found:
        raise AssertionError('{}: no mermaid graph under The Graph'.format(DOC.name))
    return found


def read_graph(statements):
    """A graph's node labels, and its edges but the hidden ones, from tail label to head label."""
    labels = collections.OrderedDict()
    edges = []
    described = False
    for statement in statements:
        if described or re.match(r'accDescr *\{', statement):  # an accDescr block, to its "}"
            described = '}' not in statement
            continue
        if QUIET.match(statement):
            continue
        match = EDGE.fullmatch(statement) or LONE.fullmatch(statement)
        if match is None or statement == 'end':
            raise AssertionError('a graph statement this test cannot read: {!r}'.format(statement))
        ends = ('tail', 'head') if 'arrow' in match.groupdict() else ('node',)
        for end in ends:
            labels.setdefault(match.group(end), match.group(end))
            if match.group(end + '_label') is not None:
                labels[match.group(end)] = match.group(end + '_label')
        if len(ends) == 2 and match.group('arrow') != HIDDEN:
            edges.append((match.group('tail'), match.group('arrow'), (match.group('event') or '').strip(),
                          match.group('head')))
    text = {node: ' '.join(html.unescape(re.sub(r'<br */?>', ' ', label)).split()) for node, label in labels.items()}
    return list(text.values()), [(text[tail], arrow, event, text[head]) for tail, arrow, event, head in edges]


def uses(step, action):
    """Whether ``step`` runs ``action``."""
    return str(step.get('uses', '')).startswith(action + '@')


def app_tokens(job):
    """The inputs of each step of ``job`` minting the release App's token, by step id."""
    return {str(step.get('id')): step.get('with') or {} for step in job.get('steps') or [] if uses(step, APP_TOKEN)}


def pushes(job):
    """Whether ``job`` holds what a push that starts runs needs: the deploy key or the App's ``contents: write``."""
    return (any(uses(step, SSH_AGENT) and DEPLOY_KEY in str((step.get('with') or {}).get('ssh-private-key'))
                for step in job.get('steps') or [])
            or any(inputs.get('permission-contents') == 'write' for inputs in app_tokens(job).values()))


def raised(documents):
    """The edges the files give, each with the file whose trigger or job gives it."""
    names = {name: document['name'] for name, document in documents.items()}
    wanted = {}
    publishers = []
    listeners = []
    for name, document in sorted(documents.items()):
        on = document['on']
        for upstream in (on.get('workflow_run') or {}).get('workflows') or []:
            wanted[(upstream, THICK, 'workflow_run', names[name])] = name
        if 'release' in on:
            listeners.append(names[name])
        for job in (document.get('jobs') or {}).values():
            tokens = app_tokens(job)
            for step in job.get('steps') or []:
                for match in DISPATCH.finditer(str(step.get('run', ''))):
                    target = str(match.group('api') or match.group('cli'))
                    wanted[(names[name], SOLID, 'workflow_dispatch', names.get(target, target))] = name
                token = str((step.get('with') or {}).get('token'))
                if uses(step, RELEASE) and any('steps.{}.outputs.token'.format(step_id) in token for step_id in tokens):
                    publishers.append((names[name], name))
            if any(inputs.get('permission-contents') == inputs.get('permission-pull-requests') == 'write'
                   for inputs in tokens.values()):
                wanted[(names[name], SOLID, 'pull_request', RUNS)] = name
    for (publisher, name), listener in itertools.product(publishers, listeners):
        wanted[(publisher, SOLID, 'release', listener)] = name
    return wanted


def render(edge):
    """``edge`` as Mermaid writes it."""
    tail, arrow, event, head = edge
    return '{} {}|{}| {}'.format(tail, arrow, event, head) if event else '{} {} {}'.format(tail, arrow, head)


def graph_problems(page, documents):
    """Every way the graph disagrees with ``documents``, the parsed workflow files by name."""
    names = {document['name'] for document in documents.values()}
    targets = [document['name'] for _, document in sorted(documents.items()) if 'pull_request_target' in document['on']]
    branches = {branch for document in documents.values()
                for branch in (document['on'].get('push') or {}).get('branches') or []}
    pushers = {document['name'] for document in documents.values()
               if any(pushes(job) for job in (document.get('jobs') or {}).values())}
    labels = set()
    edges = set()
    for statements in graphs(page):
        found, drawn = read_graph(statements)
        labels.update(found)
        edges.update(drawn)
    into = {label: {event for _, _, event, head in edges if head == label} for label in labels}
    problems = []
    for label in sorted(labels):
        if not any(label in (tail, head) for tail, _, _, head in edges):
            problems.append('a graph node {!r} with no edge'.format(label))
        elif label in names:
            continue
        elif into[label] == {'pull_request'}:
            missing = [name for name in targets if name not in named(label, names)]
            if missing:
                problems.append('a graph node {!r} that leaves out {}'.format(label, listed(missing)))
        elif into[label] == {'push'}:
            if not any(re.search(r'(?<![\w/.-]){}(?![\w/.-])'.format(re.escape(branch)), label) for branch in branches):
                problems.append('a graph node {!r} that names no branch a push trigger lists'.format(label))
        else:
            problems.append('a graph node {!r} that names no workflow'.format(label))
    keyed = {(tail, arrow, event, RUNS if head not in names and event in ('push', 'pull_request') else head)
             for tail, arrow, event, head in edges}
    wanted = raised(documents)
    problems += ['{}: no graph edge {!r}'.format(name, render(edge)) for edge, name in sorted(wanted.items())
                 if edge not in keyed]
    return problems + ['a graph edge {!r} that no workflow file gives'.format(render(edge)) for edge in sorted(keyed)
                       if edge not in wanted and not (edge[1:] == (SOLID, 'push', RUNS) and edge[0] in pushers)]


@unittest.skipIf(yaml is None, 'PyYAML is not installed')
class _PageTests(unittest.TestCase):
    """Reads the page and every workflow file, skipping where either is not shipped."""

    def setUp(self):
        for path in (DOC, WORKFLOWS):
            if not path.exists():
                name = path.relative_to(ROOT).as_posix()
                if SDIST:
                    self.skipTest('{} is not shipped in the source distribution'.format(name))
                self.fail('{} is missing'.format(name))
        self.page = DOC.read_text(encoding='utf-8')
        files = sorted(list(WORKFLOWS.glob('*.yml')) + list(WORKFLOWS.glob('*.yaml')))
        self.documents = {path.name: load(path) for path in files}

    def edited(self, old, new):
        """The page with ``old``, which it holds once, replaced by ``new``."""
        self.assertEqual(self.page.count(old), 1, '{!r} is not on the page once'.format(old))
        return self.page.replace(old, new)

    def copied(self):
        """The parsed workflow files, to break one fact in."""
        return copy.deepcopy(self.documents)

    def step(self, documents, name, job, action):
        """The one step of ``job`` in the file ``name`` running ``action``, or, for ``run``, a script."""
        found = [step for step in documents[name]['jobs'][job]['steps'] if uses(step, action) or action in step]
        self.assertEqual(len(found), 1, '{}: {} has no one step running {}'.format(name, job, action))
        return found[0]


class TableTests(_PageTests):
    """The *At a Glance* table, a row per workflow file."""

    def test_each_file_has_its_row(self):
        self.assertEqual(table_problems(self.page, self.documents), [])

    def test_a_dropped_row_is_caught(self):
        row = re.search(r'(?m)^   \* - Coverage Comment\n(?:     - .*\n)+', self.page)
        self.assertIsNotNone(row, 'no Coverage Comment row to drop')
        self.assertEqual(table_problems(self.edited(row.group(0), ''), self.documents),
                         ['no table row for coverage-comment.yml'])

    def test_a_second_row_is_caught(self):
        row = re.search(r'(?m)^   \* - Coverage Comment\n(?:     - .*\n)+', self.page)
        self.assertIsNotNone(row, 'no Coverage Comment row to repeat')
        self.assertEqual(table_problems(self.edited(row.group(0), row.group(0) * 2), self.documents),
                         ['a second table row for coverage-comment.yml'])

    def test_a_row_for_no_file_is_caught(self):
        documents = self.copied()
        del documents['lint.yml']
        self.assertEqual(table_problems(self.page, documents), ['a table row for lint.yml, which is no file'])

    def test_a_wrong_cell_is_caught(self):
        lint = ['Lint', ':file:`lint.yml`', '--', '``main``, ``develop``', 'Sat 06:00', '``workflow_dispatch``']
        moved = self.copied()
        moved['lint.yml']['on']['schedule'] = [{'cron': '0 7 * * 6'}]
        reports = self.copied()
        reports['ci-reports.yml']['on']['workflow_run']['workflows'].append('Lint')
        anywhere = self.copied()
        del anywhere['lint.yml']['on']['pull_request']['branches']
        cases = {
            'a schedule moved': (moved, 'lint.yml', lint, lint[:4] + ['Sat 07:00', lint[5]]),
            'a branch filter dropped': (anywhere, 'lint.yml', lint, lint[:3] + [ANY_BRANCH] + lint[4:]),
            'a workflow_run source added': (
                reports, 'ci-reports.yml',
                ['CI Reports', ':file:`ci-reports.yml`', '--', '--', '--',
                 '``workflow_run`` of Unit Tests and Python Compatibility'],
                ['CI Reports', ':file:`ci-reports.yml`', '--', '--', '--',
                 '``workflow_run`` of Unit Tests, Python Compatibility and Lint']),
        }
        for case, (documents, name, row, want) in sorted(cases.items()):
            with self.subTest(case):
                self.assertEqual(table_problems(self.page, documents),
                                 ['{}: the row reads {}, the file gives {}'.format(name, row, want)])

    def test_a_table_or_trigger_it_cannot_read_is_refused(self):
        """A header out of step, or a trigger the table has no cell for, fails rather than passing unread."""
        schedule, push, listed_on, ignored = self.copied(), self.copied(), self.copied(), self.copied()
        schedule['lint.yml']['on']['schedule'] = [{'cron': '0 6 1 * *'}]
        push['lint.yml']['on']['push'] = None
        listed_on['lint.yml']['on'] = ['pull_request']
        ignored['lint.yml']['on']['pull_request'] = {'branches-ignore': ['main']}
        cases = {
            'a header': (self.edited('     - other\n', '     - Other\n'), self.documents),
            'a monthly schedule': (self.page, schedule),
            'an unfiltered push': (self.page, push),
            'a pull request filtered by branches-ignore': (self.page, ignored),
            'a list of events': (self.page, listed_on),
        }
        for case, (page, documents) in sorted(cases.items()):
            with self.subTest(case), self.assertRaises(AssertionError):
                table_problems(page, documents)


class GraphTests(_PageTests):
    """The run graph under *The Graph*."""

    def test_the_graph_is_the_files(self):
        self.assertEqual(graph_problems(self.page, self.documents), [])

    def test_a_dropped_edge_is_caught(self):
        """An edge turned into a layout link leaves its node without one, too, but Create Release's, which
        Unit Tests' ``workflow_run`` still reaches."""
        cases = {
            'workflow_run': ('PC["Python Compatibility"] ==>|"workflow_run"| CR', 'Python Compatibility',
                             "ci-reports.yml: no graph edge 'Python Compatibility ==>|workflow_run| CI Reports'"),
            'workflow_dispatch': ('PSR -->|"workflow_dispatch"| PS', 'Project Status',
                                  'project-status-on-release.yml: no graph edge '
                                  "'Project Status on Release -->|workflow_dispatch| Project Status'"),
            'release': ('REL["Create Release"] -->|"release"| PSR', None,
                        "create-release.yml: no graph edge 'Create Release -->|release| Project Status on Release'"),
            'pull_request': ('PV["Python Versions"] -->|"pull_request"| PRC', 'Python Versions',
                             "cron-python-versions.yml: no graph edge "
                             "'Python Versions -->|pull_request| {}'".format(RUNS)),
        }
        for case, (edge, alone, problem) in sorted(cases.items()):
            with self.subTest(case):
                hidden = self.edited(edge, re.sub(r' (?:==>|-->)\|"[^"]*"\| ', ' {} '.format(HIDDEN), edge))
                self.assertEqual(graph_problems(hidden, self.documents),
                                 ['a graph node {!r} with no edge'.format(alone), problem] if alone else [problem])

    def test_an_edge_the_files_do_not_give_is_caught(self):
        """An edge the page adds, or one whose cause leaves the files."""
        drawn = 'PC["Python Compatibility"] ==>|"workflow_run"| CR\n'
        released, dispatched, opened = self.copied(), self.copied(), self.copied()
        self.step(released, 'create-release.yml', 'github', RELEASE)['with']['token'] = '${{ secrets.GITHUB_TOKEN }}'
        self.step(dispatched, 'project-status-on-release.yml', 'dispatch', 'run')['run'] = 'true'
        del self.step(opened, 'cron-python-versions.yml', 'pr', APP_TOKEN)['with']['permission-pull-requests']
        cases = {
            'a workflow_run': (self.edited(drawn, drawn + '       PC ==>|"workflow_run"| CC\n'), self.documents,
                               "'Python Compatibility ==>|workflow_run| Coverage Comment'"),
            'an arrow the legend gives no meaning': (self.edited(drawn, drawn + '       UT -.-> CC\n'),
                                                     self.documents, "'Unit Tests -.-> Coverage Comment'"),
            'a push from a job holding neither key nor token': (
                self.edited('SD["Sync Develop"] -->|"push"| DPR',
                            'SD["Sync Develop"] ~~~ DPR\n       PSR -->|"push"| DPR'),
                self.documents, "'Project Status on Release -->|push| {}'".format(RUNS)),
            'a release published with GITHUB_TOKEN': (self.page, released,
                                                      "'Create Release -->|release| Project Status on Release'"),
            'a dispatch taken out': (self.page, dispatched,
                                     "'Project Status on Release -->|workflow_dispatch| Project Status'"),
            'a token that cannot open a pull request': (self.page, opened,
                                                        "'Python Versions -->|pull_request| {}'".format(RUNS)),
        }
        for case, (page, documents, edge) in sorted(cases.items()):
            with self.subTest(case):
                self.assertEqual(graph_problems(page, documents),
                                 ['a graph edge {} that no workflow file gives'.format(edge)])

    def test_a_node_the_files_do_not_give_is_caught(self):
        cases = {
            'a label naming no workflow': (self.edited('CC["Coverage Comment"]', 'CC["Coverage Report"]'), [
                "a graph node 'Coverage Report' that names no workflow",
                "coverage-comment.yml: no graph edge 'Unit Tests ==>|workflow_run| Coverage Comment'",
                "a graph edge 'Unit Tests ==>|workflow_run| Coverage Report' that no workflow file gives"]),
            'a pull_request_target workflow left out': (
                self.edited('Milestone and Project Status"]', 'Milestone"]'),
                ["a graph node 'Pull-request checks, Milestone' that leaves out Project Status"]),
            'a branch no push starts runs on': (
                self.edited('DPR["Push runs on develop"]', 'DPR["Push runs on stable"]'),
                ["a graph node 'Push runs on stable' that names no branch a push trigger lists"]),
        }
        for case, (page, problems) in sorted(cases.items()):
            with self.subTest(case):
                self.assertEqual(graph_problems(page, self.documents), problems)

    def test_a_graph_it_cannot_read_is_refused(self):
        """A statement this test cannot read fails rather than dropping what it draws."""
        drawn = 'PC["Python Compatibility"] ==>|"workflow_run"| CR\n'
        cases = {
            'a chained edge': self.edited(drawn, drawn + '       UT & PC ==>|"workflow_run"| CR\n'),
            'a subgraph': self.edited(drawn, drawn + '       subgraph reports\n       end\n'),
            'no mermaid block': self.edited('.. mermaid::\n', '.. code-block:: text\n'),
        }
        for case, page in sorted(cases.items()):
            with self.subTest(case), self.assertRaises(AssertionError):
                graph_problems(page, self.documents)


if __name__ == '__main__':
    unittest.main()
