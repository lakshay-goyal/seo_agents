"""RouteObjectTreeParser: `{ path, children: [...] }` route objects (React Router, Vue Router, Angular) -> spans."""

import re

from seo_agents.codebase_exploration.source_code_analysis.route_discovery.route_declaration_parsers.route_path_joining import join_route

OBJECT_TOKENS = re.compile(r'''children\s*:\s*\[|\bpath\s*:\s*(['"`])([^'"`]*)\1|[\[\]{}]''')
ROUTE_OBJECT_KEYS = re.compile(r'''\b(?:element|component|Component|lazy|loadComponent|loadChildren|children|redirectTo|redirect|index|errorElement|components)\s*:''')


class RouteObjectTreeParser:
    """(start, end, full_path) for `{ path, children: [...] }` route objects at any depth (React Router, Vue Router,
    Angular route arrays).

    Walks the OBJECT_TOKENS stream once, keeping two stacks:
        open_objects  one entry per `{` not closed yet: the prefix inherited from the enclosing `children: [`, the
                      object's own full path (its first `path:` key) and that key's span (`hit`)
        open_arrays   one entry per `[` not closed yet: ('children', prefix) for `children: [`, ('plain', None) otherwise
    Each token kind has one step method. Only router-shaped objects count: `{ path: '/api/v1' }` without
    element/component/children/... is configuration, not a page.
    """

    def __init__(self, text):
        self.text = text
        self.found = []
        self.open_objects = []   # {'prefix': str, 'path': full or None, 'start': offset, 'hit': (s, e, full) | None}
        self.open_arrays = []    # ('children', prefix) | ('plain', None)

    def route_spans(self):
        """Every router-shaped object's (start, end, full_path), sorted by position."""
        for match in OBJECT_TOKENS.finditer(self.text):
            token = match.group(0)
            if token.startswith('children'):
                self._open_children_array()
            elif token == '[':
                self.open_arrays.append(('plain', None))
            elif token == ']':
                self._close_array()
            elif token == '{':
                self._open_object(match)
            elif token == '}':
                self._close_object(match)
            else:
                self._read_path_key(match)
        self.found.sort()
        return self.found

    def _open_children_array(self):
        """`children: [`: its objects inherit the enclosing object's path (or that object's own prefix)."""
        current = self.open_objects[-1] if self.open_objects else None
        prefix = (current['path'] if current and current['path'] is not None
                  else current['prefix'] if current else '')
        self.open_arrays.append(('children', prefix))

    def _close_array(self):
        if self.open_arrays:
            self.open_arrays.pop()

    def _open_object(self, match):
        """`{`: a new object whose prefix is the innermost open `children: [` array's prefix ('' outside any)."""
        prefix = next((p for kind, p in reversed(self.open_arrays) if kind == 'children'), '')
        self.open_objects.append({'prefix': prefix, 'path': None, 'start': match.start(), 'hit': None})

    def _close_object(self, match):
        """`}`: the object counts as a route when it had a `path:` key and a router key (element, children, ...)."""
        if self.open_objects:
            current = self.open_objects.pop()
            if current['hit'] and ROUTE_OBJECT_KEYS.search(self.text[current['start']:match.end()]):
                self.found.append(current['hit'])

    def _read_path_key(self, match):
        """`path: '...'`: only the object's own first `path:` key sets its full path."""
        value = match.group(2)
        current = self.open_objects[-1] if self.open_objects else {'prefix': '', 'path': None, 'start': 0, 'hit': None}
        if current['path'] is not None:
            return
        full = join_route(current['prefix'], value)
        current['path'] = full
        current['hit'] = (match.start(), match.end(), full)
