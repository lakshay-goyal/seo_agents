"""Robots.txt and sitemap XML parsers (pure text parsing)."""

import re

from seo_agents.repo_analysis.tools.parsing.safe_xml_parser import safe_xml_fromstring


def parse_robots(text):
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


def parse_sitemap(text):
    root = safe_xml_fromstring(text)
    kind = root.tag.rsplit('}', 1)[-1]
    urls, children, lastmod, hreflang, images = [], [], 0, 0, 0
    for element in root.iter():
        tag = element.tag.rsplit('}', 1)[-1]
        if tag == 'loc' and element.text:
            urls.append(element.text.strip())
        elif tag == 'lastmod':
            lastmod += 1
        elif tag == 'link' and element.get('hreflang'):
            hreflang += 1
        elif tag == 'image':
            images += 1
    if kind == 'sitemapindex':
        children, urls = urls, []
    return {'type': kind, 'url_count': len(urls), 'urls': urls[:500], 'urls_truncated': len(urls) > 500,
            'children': children[:200], 'lastmod_entries': lastmod, 'hreflang_entries': hreflang, 'image_entries': images}
