"""robots.txt reading, shared by the technical checks. Two parsers on purpose: they group User-agent lines
differently and keep different lines, and each check's output depends on its own rules.

    parse_robots_txt_with_diagnostics(body)                  crawlability: every group, Sitemap, Crawl-delay, unknown and
                                                             malformed lines (for advice on the file itself)
    allow_disallow_rules_for_user_agent(body, agent)         indexability: the Allow/Disallow rules that apply to `agent`
    robots_txt_allows_path(body, path, agent)                is `path` crawlable for `agent` (longest match wins)
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

# Google supports user-agent/allow/disallow/sitemap; crawl-delay/host/clean-param are other engines' extensions.
KNOWN_DIRECTIVES = {'user-agent', 'allow', 'disallow', 'sitemap', 'crawl-delay', 'host', 'clean-param'}


def parse_robots_txt_with_diagnostics(body):
    """robots.txt -> {groups: [{agents, rules: [(directive, value)]}], sitemaps, crawl_delays, unknown, malformed}.

    Grouping: a run of consecutive User-agent lines opens a new group; an unknown directive also ends the run.
    Every known directive line is kept (crawl-delay, host, ...), so the crawlability check can report on them."""
    out = {'groups': [], 'sitemaps': [], 'crawl_delays': [], 'unknown': [], 'malformed': []}
    group, last_was_agent = None, False
    for number, raw in enumerate((body or '').splitlines(), 1):
        line = raw.split('#', 1)[0].strip()
        if not line:
            continue
        if ':' not in line:
            out['malformed'].append({'line': number, 'text': raw.strip()[:120]})
            continue
        key, val = line.split(':', 1)
        key, val = key.strip().lower(), val.strip()
        if key not in KNOWN_DIRECTIVES:
            out['unknown'].append({'line': number, 'directive': key[:40], 'text': raw.strip()[:120]})
            last_was_agent = False
            continue
        if key == 'sitemap':
            out['sitemaps'].append(val)
            continue
        if key == 'user-agent':
            if group is None or not last_was_agent:
                group = {'agents': [], 'rules': []}
                out['groups'].append(group)
            group['agents'].append(val.lower())
            last_was_agent = True
            continue
        last_was_agent = False
        if group is None:
            out['malformed'].append({'line': number, 'text': raw.strip()[:120], 'issue': 'rule before any User-agent'})
            continue
        if key == 'crawl-delay':
            out['crawl_delays'].append({'agents': list(group['agents']), 'value': val})
        group['rules'].append((key, val))
    return out


def allow_disallow_rules_for_user_agent(body, agent='googlebot'):
    """[(allow, pattern)] of the group that applies to `agent` (its own group(s) override `*`).

    Grouping: User-agent lines collect until the next Allow/Disallow line; only Allow/Disallow rules are kept and any
    other directive is skipped without ending the run (unlike parse_robots_txt_with_diagnostics)."""
    groups, agents, rules, in_agents = [], [], [], False
    for raw in str(body or '').splitlines():
        line = raw.split('#', 1)[0].strip()
        if ':' not in line:
            continue
        key, _, val = line.partition(':')
        key, val = key.strip().lower(), val.strip()
        if key == 'user-agent':
            if not in_agents and agents:
                groups.append((agents, rules))
                agents, rules = [], []
            agents.append(val.lower())
            in_agents = True
        elif key in ('allow', 'disallow'):
            in_agents = False
            if agents:
                rules.append((key == 'allow', val))
    if agents:
        groups.append((agents, rules))
    agent = (agent or '*').lower()
    if any(agent in names for names, _ in groups if agent != '*'):
        return [r for names, rs in groups if agent in names for r in rs]
    return [r for names, rs in groups if '*' in names for r in rs]


def robots_pattern_regex(pattern):
    """A robots.txt path pattern as a regex: `*` = any characters, a trailing `$` anchors the end."""
    anchored = pattern.endswith('$')
    body = pattern[:-1] if anchored else pattern
    return re.compile(''.join('.*' if c == '*' else re.escape(c) for c in body) + ('$' if anchored else ''))


def robots_txt_allows_path(body, path, agent='googlebot'):
    """Is `path` (path + optional query) crawlable for `agent` under robots.txt `body`? Longest match wins; Allow wins ties;
    `*` and `$` wildcards; an empty Disallow allows everything."""
    path = str(path or '/')
    if not path.startswith('/'):
        path = urlsplit(path).path or '/' if '://' in path else '/' + path
    if path == '/robots.txt':
        return True
    best = None  # (length, allow)
    for allow, pattern in allow_disallow_rules_for_user_agent(body, agent):
        if not pattern:
            continue
        try:
            if not robots_pattern_regex(pattern).match(path):
                continue
        except re.error:
            continue
        length = len(pattern)
        if best is None or length > best[0] or (length == best[0] and allow and not best[1]):
            best = (length, allow)
    return True if best is None else best[1]
