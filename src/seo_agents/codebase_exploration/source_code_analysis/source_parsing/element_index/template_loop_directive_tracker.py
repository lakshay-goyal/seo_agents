"""TemplateLoopDirectiveTracker: which template-language loops and blocks are open at each point of a markup file.

MarkupIndexer feeds it the directive text it meets ({% for %} ... {% endfor %}, {#each} ... {/each}, @foreach,
{{ range }} ... {{ end }}, `.each do |x|` ... <% end %>) and asks for the innermost open loop when it records an element.
"""

from __future__ import annotations

import re

LOOP_OPEN = [
    (re.compile(r'\{%-?\s*for\s+(?P<param>\w+)(?:\s*,\s*\w+)?\s+in\s+(?P<source>[\w.\[\]\'"]+)'), 'for'),       # Liquid/Jinja/Twig/Nunjucks
    (re.compile(r'\{#each\s+(?P<source>[\w.$\[\]]+)\s+as\s+(?P<param>\w+)(?:\s*,\s*(?P<index>\w+))?'), 'each'),  # Svelte
    (re.compile(r'\{\{#each\s+(?P<source>[\w.@/]+)(?:\s+as\s+\|(?P<param>\w+))?'), 'hbs-each'),                 # Handlebars
    (re.compile(r'@foreach\s*\(\s*\$?(?P<source>[\w\->.\[\]\'"]+)\s+as\s+(?:\$\w+\s*=>\s*)?\$(?P<param>\w+)'), 'blade'),
    (re.compile(r'\bforeach\s*\(\s*\$(?P<source>[\w\->\[\]\'"]+)\s+as\s+(?:\$\w+\s*=>\s*)?\$(?P<param>\w+)\s*\)\s*:'), 'php'),
    (re.compile(r'\bwhile\s*\(\s*(?P<source>(?:\$\w+->)?have_posts\s*\(\s*\))\s*\)\s*:'), 'php'),                 # WordPress loop
    (re.compile(r'\{\{-?\s*range\s+(?:\$(?P<index>\w+)\s*,\s*)?(?:\$(?P<param>\w+)\s*:=\s*)?(?P<source>[\w.$]+)'), 'go'),
    (re.compile(r'(?P<source>[@\w.]+)\.each(?:_with_index)?\s+do\s*\|\s*(?P<param>\w+)'), 'erb'),
]
LOOP_CLOSE = {
    'for': re.compile(r'\{%-?\s*endfor\b'), 'each': re.compile(r'\{/each\}'), 'hbs-each': re.compile(r'\{\{/each\}\}'),
    'blade': re.compile(r'@endforeach\b'), 'php': re.compile(r'\bend(?:foreach|while)\s*;'),
}
GO_BLOCK_OPEN = re.compile(r'\{\{-?\s*(?:if|with|range|define|block)\b')
GO_BLOCK_END = re.compile(r'\{\{-?\s*end\s*-?\}\}')
ERB_BLOCK_OPEN = re.compile(r'<%-?\s*(?:if|unless|case|while|for)\b|\bdo\s*(?:\|[^|]*\|)?\s*-?%>')
ERB_BLOCK_END = re.compile(r'<%-?\s*end\s*-?%>')


class TemplateLoopDirectiveTracker:
    """Two stacks, innermost last, updated by the directive events of each scanned text chunk.

        loops   open loops: {'param', 'source', 'index', 'syntax'}
        blocks  open Go-template / ERB blocks: ('loop' | 'block', 'go' | 'erb'), so a generic `{{ end }}` /
                `<% end %>` closes the right one (and the loop it opened, if any)

    scan() collects the four kinds of events (loop open, loop close, block open, block end) and applies them in
    source order, each through its own step method.
    """

    def __init__(self):
        self.loops = []
        self.blocks = []

    def innermost_loop(self):
        return self.loops[-1] if self.loops else None

    def scan(self, text):
        """Apply every loop / block directive event in `text`, in source order."""
        step_by_action = {'open': self._open_loop, 'close': self._close_loop, 'block': self._open_block, 'end': self._end_block}
        for _, action, kind, match in sorted(self._directive_events(text), key=lambda event: event[0]):
            step_by_action[action](kind, match)

    @staticmethod
    def _directive_events(text):
        """(offset, action, kind, match) for every directive in `text`, collected kind by kind (ties keep this order)."""
        events = []
        for regex, kind in LOOP_OPEN:
            for match in regex.finditer(text):
                events.append((match.start(), 'open', kind, match))
        for kind, regex in LOOP_CLOSE.items():
            for match in regex.finditer(text):
                events.append((match.start(), 'close', kind, match))
        for match in GO_BLOCK_OPEN.finditer(text):
            if not re.match(r'\{\{-?\s*range\b', match.group(0)):
                events.append((match.start(), 'block', 'go', match))
        for match in GO_BLOCK_END.finditer(text):
            events.append((match.start(), 'end', 'go', match))
        for match in ERB_BLOCK_OPEN.finditer(text):
            if not re.search(r'\.each(?:_with_index)?\s+do', text[max(0, match.start() - 80):match.end()]):
                events.append((match.start(), 'block', 'erb', match))
        for match in ERB_BLOCK_END.finditer(text):
            events.append((match.start(), 'end', 'erb', match))
        return events

    def _open_loop(self, kind, match):
        """A loop directive opens: push it; Go `range` / ERB `.each do` loops also open a block that `end` closes."""
        groups = match.groupdict()
        self.loops.append({'param': groups.get('param'), 'source': (groups.get('source') or '')[:120],
                           'index': groups.get('index'), 'syntax': kind})
        if kind in {'go', 'erb'}:
            self.blocks.append(('loop', kind))

    def _close_loop(self, kind, match):
        """A loop-specific close ({% endfor %}, {/each}, @endforeach ...): drop the innermost loop of that syntax and
        every loop opened inside it."""
        self._drop_innermost_loop_of(kind)

    def _open_block(self, kind, match):
        self.blocks.append(('block', kind))

    def _end_block(self, kind, match):
        """A generic `end`: close the innermost open block of that syntax; when it was a loop, drop that loop too."""
        for index in range(len(self.blocks) - 1, -1, -1):
            if self.blocks[index][1] == kind:
                popped = self.blocks.pop(index)
                if popped[0] == 'loop':
                    self._drop_innermost_loop_of(kind)
                break

    def _drop_innermost_loop_of(self, syntax):
        for index in range(len(self.loops) - 1, -1, -1):
            if self.loops[index]['syntax'] == syntax:
                del self.loops[index:]
                break
