"""rails_route_spans(): config/routes.rb -> (start, end, route) spans, with namespace / scope / nested resources.

Each code line goes through RAILS_ROUTE_LINE_RULES_IN_PRIORITY_ORDER (root, get/match/post, resources, resource,
namespace, scope): the first rule that matches adds its routes and returns the prefix a following `do` block opens.
"""

from collections.abc import Callable
from dataclasses import dataclass
import re

from seo_agents.codebase_exploration.source_code_analysis.route_discovery.route_declaration_parsers.route_path_joining import join_route
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule


def _rails_root_route(code, prefix, start, offset, found):
    found.append((start, offset, prefix or '/'))
    return None


def _rails_verb_route(code, prefix, start, offset, found):
    path = re.match(r'''(?:get|match|post)\s*\(?\s*['"]([^'"]+)['"]''', code).group(1)
    if code.startswith('get') or 'via: :get' in code or 'via: [:get' in code:
        found.append((start, offset, join_route(prefix, path)))
    return None


def _rails_resources_routes(code, prefix, start, offset, found):
    name = re.match(r'resources\s+:(\w+)', code).group(1)
    only = re.search(r'only:\s*\[([^\]]*)\]|only:\s*:(\w+)', code)
    actions = set(re.findall(r':(\w+)', only.group(1) or '')) | ({only.group(2)} if only and only.group(2) else set()) if only else {'index', 'show'}
    base = join_route(prefix, name)
    if 'index' in actions:
        found.append((start, offset, base))
    if 'show' in actions:
        found.append((start, offset, base + '/:id'))
    return base + '/:' + name.rstrip('s') + '_id'


def _rails_singular_resource_route(code, prefix, start, offset, found):
    name = re.match(r'resource\s+:(\w+)', code).group(1)
    base = join_route(prefix, name)
    found.append((start, offset, base))
    return base


def _rails_namespace_prefix(code, prefix, start, offset, found):
    return join_route(prefix, re.match(r'namespace\s+:(\w+)', code).group(1))


def _rails_scope_prefix(code, prefix, start, offset, found):
    return join_route(prefix, re.match(r'''scope\s*\(?\s*(?:path:\s*)?['"]([^'"]+)['"]''', code).group(1))


@dataclass(frozen=True)
class RailsRouteLineRule:
    """One routes.rb statement kind: when a code line is that statement, and what it adds.

    matches(code) -> truthy for this statement; apply(code, prefix, start, offset, found) appends (start, end, route)
    spans to `found` and returns the prefix a following `do` block opens (None: no new prefix)."""

    name: str
    matches: Callable[[str], object]
    apply: Callable[[str, str, int, int, list], str | None]


RAILS_ROUTE_LINE_RULES_IN_PRIORITY_ORDER = (
    RailsRouteLineRule('root', matches=lambda code: re.match(r'''root\b\s*\(?\s*(?:to:\s*)?['"]?''', code) and code.startswith('root'),
                       apply=_rails_root_route),
    RailsRouteLineRule('get / match / post', matches=lambda code: re.match(r'''(?:get|match|post)\s*\(?\s*['"]''', code),
                       apply=_rails_verb_route),
    RailsRouteLineRule('resources', matches=lambda code: re.match(r'resources\s+:(\w+)', code), apply=_rails_resources_routes),
    RailsRouteLineRule('resource (singular)', matches=lambda code: re.match(r'resource\s+:(\w+)', code),
                       apply=_rails_singular_resource_route),
    RailsRouteLineRule('namespace', matches=lambda code: re.match(r'namespace\s+:(\w+)', code), apply=_rails_namespace_prefix),
    RailsRouteLineRule('scope', matches=lambda code: re.match(r'''scope\s*\(?\s*(?:path:\s*)?['"]([^'"]+)['"]''', code),
                       apply=_rails_scope_prefix),
)


def rails_route_spans(text):
    """(start, end, route) from config/routes.rb with namespace/scope/nested resources."""
    found, stack = [], []
    offset = 0
    for line in text.splitlines(keepends=True):
        start, offset = offset, offset + len(line)
        code = line.split('#', 1)[0].strip()
        if not code:
            continue
        prefix = next((p for p in reversed(stack) if p is not None), '')
        opens_block = bool(re.search(r'\bdo\b(?:\s*\|[^|]*\|)?\s*$', code))
        rule = first_matching_rule(RAILS_ROUTE_LINE_RULES_IN_PRIORITY_ORDER, code)
        pushed = rule.apply(code, prefix, start, offset, found) if rule else None
        if opens_block:
            stack.append(pushed)
        elif code == 'end' and stack:
            stack.pop()
    return found
