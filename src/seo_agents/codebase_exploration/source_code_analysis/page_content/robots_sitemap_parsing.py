"""Robots.txt and sitemap XML parsers (pure text parsing).

parse_sitemap() tallies elements through SITEMAP_ELEMENT_RULES_IN_PRIORITY_ORDER (<loc> with text, <lastmod>,
<link hreflang>, <image>: the first rule that matches an element counts it; other elements are ignored).
"""

from collections.abc import Callable
from dataclasses import dataclass
import re

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.safe_xml_parser import safe_xml_fromstring
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule


def parse_robots_groups_and_sitemaps(text):
    """robots.txt -> user-agent groups with allow/disallow/crawl-delay rules (with line numbers) and sitemaps."""
    groups, current = [], None
    sitemaps = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.split('#', 1)[0].strip()
        match = re.match(r'^([\w-]+)\s*:\s*(.*)$', line)
        if not match:
            continue
        key, value = match.group(1).lower(), match.group(2).strip()
        if key == 'user-agent':
            if current is None or current['rules']:
                current = {'user_agents': [], 'rules': [], 'line': number}
                groups.append(current)
            current['user_agents'].append(value)
        elif key in {'allow', 'disallow', 'crawl-delay'} and current is not None:
            current['rules'].append({'directive': key, 'value': value, 'line': number})
        elif key == 'sitemap':
            sitemaps.append({'url': value, 'line': number})
    return {'groups': groups, 'sitemaps': sitemaps,
            'blocks_all': any('*' in g['user_agents'] and any(r['directive'] == 'disallow' and r['value'] == '/'
                                                             for r in g['rules']) for g in groups)}


def robots_policy_for(parsed, agent):
    """'allow' | 'disallow' | 'partial' | None for a user agent, from parsed robots groups (most specific group wins)."""
    agent = agent.lower()
    specific = [g for g in parsed['groups'] if any(u.lower() == agent for u in g['user_agents'])]
    groups = specific or [g for g in parsed['groups'] if '*' in g['user_agents']]
    if not groups:
        return None
    rules = [r for g in groups for r in g['rules'] if r['directive'] in {'allow', 'disallow'}]
    if any(r['directive'] == 'disallow' and r['value'] == '/' for r in rules):
        return 'disallow' if not any(r['directive'] == 'allow' and r['value'] for r in rules) else 'partial'
    if any(r['directive'] == 'disallow' and r['value'] for r in rules):
        return 'partial'
    return 'allow'


def _collect_location(tally, element):
    tally['urls'].append(element.text.strip())


def _count_lastmod(tally, element):
    tally['lastmod'] += 1


def _count_hreflang(tally, element):
    tally['hreflang'] += 1


def _count_image(tally, element):
    tally['images'] += 1


@dataclass(frozen=True)
class SitemapElementRule:
    """One sitemap element kind: when an element is that kind, and how it is tallied.

    matches(tag, element) -> truthy for this kind (tag = local name without namespace); apply(tally, element)."""

    name: str
    matches: Callable[[str, object], object]
    apply: Callable[[dict, object], None]


SITEMAP_ELEMENT_RULES_IN_PRIORITY_ORDER = (
    SitemapElementRule('<loc> with text', matches=lambda tag, element: tag == 'loc' and element.text, apply=_collect_location),
    SitemapElementRule('<lastmod>', matches=lambda tag, element: tag == 'lastmod', apply=_count_lastmod),
    SitemapElementRule('<link hreflang>', matches=lambda tag, element: tag == 'link' and element.get('hreflang'),
                       apply=_count_hreflang),
    SitemapElementRule('<image>', matches=lambda tag, element: tag == 'image', apply=_count_image),
)


def parse_sitemap(text):
    root = safe_xml_fromstring(text)
    kind = root.tag.rsplit('}', 1)[-1]
    tally = {'urls': [], 'lastmod': 0, 'hreflang': 0, 'images': 0}
    for element in root.iter():
        tag = element.tag.rsplit('}', 1)[-1]
        rule = first_matching_rule(SITEMAP_ELEMENT_RULES_IN_PRIORITY_ORDER, tag, element)
        if rule:
            rule.apply(tally, element)
    urls, children, lastmod, hreflang, images = tally['urls'], [], tally['lastmod'], tally['hreflang'], tally['images']
    if kind == 'sitemapindex':
        children, urls = urls, []
    return {'type': kind, 'url_count': len(urls), 'urls': urls[:500], 'urls_truncated': len(urls) > 500,
            'children': children[:200], 'lastmod_entries': lastmod, 'hreflang_entries': hreflang, 'image_entries': images}
