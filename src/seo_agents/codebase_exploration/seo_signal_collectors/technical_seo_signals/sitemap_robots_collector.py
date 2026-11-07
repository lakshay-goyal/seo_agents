"""Sitemap/robots sources (static files, generators, templates) plus parsed robots groups, sitemap URLs
and per-source robots directives (meta robots, X-Robots-Tag, framework metadata) with their values."""

import re

from seo_agents.codebase_exploration.source_code_analysis.page_content.robots_sitemap_parsing import parse_robots_groups_and_sitemaps, parse_sitemap
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.safe_xml_parser import XMLParseError
from seo_agents.codebase_exploration.source_code_analysis.signal_profiles.signal_profile_runner import records_of, run_signal_profile
from seo_agents.codebase_exploration.seo_signal_collectors.base_seo_signal_collector import BaseSeoSignalCollector

TEMPLATE_SYNTAX = re.compile(r'\{\{|\{%|<\?php|<%|\A---\s*\n|\A\+\+\+\s*\n')


def robots_directive_records(result):
    """[{source, value, noindex, nofollow, file, line}] for every robots directive with a captured value."""
    directives = []
    for source, signal in (('meta-robots', 'meta-robots'), ('x-robots-tag', 'x-robots-tag'), ('metadata', 'metadata-robots')):
        for record in records_of(result, signal):
            value = (record.get('value') or '').strip()
            lowered = value.lower().replace(' ', '')
            noindex = 'noindex' in lowered or lowered in {'none'} or 'index:false' in lowered
            directives.append({'source': source, 'value': value or None, 'noindex': noindex,
                               'nofollow': 'nofollow' in lowered or 'follow:false' in lowered,
                               'file': record['location']['file'], 'line': record['location']['line_start']})
    return directives


def check_sitemap_and_robots(index):
    result = run_signal_profile(index, 'sitemap-robots')
    robots = []
    for record in records_of(result, 'robots-file'):
        path = record['location']['file']
        if path not in index.files:
            continue
        text = index.files[path]
        entry = {'file': path, 'record_id': record['id']}
        if TEMPLATE_SYNTAX.search(text):
            entry['generated'] = 'template'
        robots.append({**entry, **parse_robots_groups_and_sitemaps(text)})
    sitemaps = []
    for record in records_of(result, 'sitemap-file'):
        path = record['location']['file']
        if path.endswith('.gz') or path not in index.files:
            sitemaps.append({'file': path, 'record_id': record['id'], 'compressed': path.endswith('.gz'),
                             'note': 'Compressed or binary sitemap; contents not parsed.'})
            continue
        text = index.files[path]
        if TEMPLATE_SYNTAX.search(text):
            sitemaps.append({'file': path, 'record_id': record['id'], 'generated': 'template',
                             'note': 'Sitemap is rendered from a template at build time; URLs come from the site content.'})
            continue
        try:
            sitemaps.append({'file': path, 'record_id': record['id'], **parse_sitemap(text)})
        except XMLParseError as error:
            sitemaps.append({'file': path, 'record_id': record['id'], 'parse_error': str(error)})
    result['robots_files'] = robots
    result['sitemap_files'] = sitemaps
    result['robots_directives'] = robots_directive_records(result)
    result['noindex_sources'] = [d for d in result['robots_directives'] if d['noindex']]
    return result


class SitemapRobotsCollector(BaseSeoSignalCollector):
    """Collector: Sitemap/robots sources (static files, generators, templates) plus parsed robots groups, sitemap URLs and per-source robots directives (meta robots, X-Robots-Tag, framework metadata) with their values."""

    name = 'sitemap_robots'
    seo_category = 'technical'
    description = 'Sitemap/robots sources (static files, generators, templates) plus parsed robots groups, sitemap URLs and per-source robots directives (meta robots, X-Robots-Tag, framework metadata) with their values.'
    signal_profile = 'sitemap-robots'
    requires = ()

    def run(self, index, results):
        return check_sitemap_and_robots(index)
