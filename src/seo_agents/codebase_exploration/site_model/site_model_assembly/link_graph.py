"""Internal link graph: in-degree per URL from every page's internal links, and orphan-page candidates."""

from __future__ import annotations

from collections import Counter
from urllib.parse import urljoin

from seo_agents.codebase_exploration.site_model.url_manifest import normalize_path


def annotate_inbound_links_and_orphans(pages):
    """In-degree from internal links across measured/source pages; orphan candidates."""
    incoming = Counter()
    for page in pages:
        targets = set()
        for link in page['links']['out']:
            if link.get('kind') != 'internal' or not link.get('href'):
                continue
            path = normalize_path(urljoin(page['url'], link['href']))
            if path and path != page['url']:
                targets.add(path)
        for target in targets:
            incoming[target] += 1
    for page in pages:
        page['links']['in_count'] = incoming.get(page['url'], 0) if page['instance_status'] != 'template' else None
        page['links']['orphan_candidate'] = page['instance_status'] != 'template' and page['url'] != '/' and incoming.get(page['url'], 0) == 0
    return incoming
