"""parse_jsx_routes(): nested React Router `<Route path>` JSX trees -> (start, end, full_path) spans.

Index routes take their parent's path; a child path is joined onto its parent's (join_route).
"""

import re

from seo_agents.codebase_exploration.source_code_analysis.route_discovery.route_declaration_parsers.route_path_joining import join_route
from seo_agents.codebase_exploration.source_code_analysis.source_text_scanning.start_tag_end_scanner import StartTagEndScanner

ROUTE_PATH_ATTR = re.compile(r'''\bpath\s*=\s*\{?\s*(['"`])([^'"`]*)\1''')


def parse_jsx_routes(text):
    """(start, end, full_path) for nested <Route path> trees; index routes take the parent path."""
    found, stack = [], []
    for match in re.finditer(r'<Route\b|</Route\s*>', text):
        if match.group(0).startswith('</'):
            if stack:
                stack.pop()
            continue
        end = StartTagEndScanner(text, match.end(), backslash_escapes=True,
                                 brace_depth_floor_at_zero=True).index_after_tag_end() or len(text)
        tag = text[match.start():end]
        self_closing = tag.rstrip('>').rstrip().endswith('/')
        attr = ROUTE_PATH_ATTR.search(tag)
        parent = stack[-1] if stack else ''
        full = None
        if attr:
            full = join_route(parent, attr.group(2))
        elif re.search(r'\bindex\b', tag):
            full = parent or '/'
        if full is not None:
            found.append((match.start(), end, full))
        if not self_closing:
            stack.append(full if full is not None else parent)
    return found
