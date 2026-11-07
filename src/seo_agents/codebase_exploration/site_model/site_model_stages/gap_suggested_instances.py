"""expand_suggested_instances(): the gap feedback loop that turns gap-worker-suggested route instances into pages.

Called by AssembleStage after the gap answers are applied.
"""

from __future__ import annotations

import json

from seo_agents.shared.workflow_support.step_logger import log


def expand_suggested_instances(model_pages, manifest_pages, config):
    """Gap feedback loop (one pass, no recursion): instances a gap worker found for a dynamic route
    (e.g. slugs in a data file) become source-only pages instead of being dropped. A suggested URL that is
    already a page adds 'gap-suggested' to its manifest row's discovered_by, and so to the model page's too,
    because the page shares that list with the manifest row."""
    import copy
    from seo_agents.codebase_exploration.site_model.url_manifest import merge_suggested_instances, page_id
    sources = [page for page in model_pages if page.get('instances_suggested')]
    if not sources:
        return []
    known = {page['url'] for page in model_pages}
    suggestions = [{'url': url, 'route': p['route'], 'template': p['template'], 'source': p['instances_suggested'].get('source')}
                   for p in sources for url in p['instances_suggested'].get('urls') or []]
    _, rows = merge_suggested_instances(manifest_pages, suggestions)  # only URLs that instantiate a known template
    urls = {(row['url'], row['route']) for row in rows}
    by_route = {p['route']: p for p in sources}
    budget = max(0, config.get('max_pages', 200) - len(model_pages))
    added = []
    for url, route in sorted(urls, key=lambda r: str(r[0])):
        if not url or url in known or route not in by_route or len(added) >= budget:
            continue
        template = by_route[route]
        record = copy.deepcopy({k: v for k, v in template.items() if k != 'instances_suggested'})
        record.update(id=page_id(url), url=url, instance_status='concrete', discovered_by=['gap-suggested'], lens='source',
                      http=None, performance=None)
        record['rendering'] = {'raw_html_words': None, 'rendered_words': None, 'js_dependent': None, 'method': 'source-only'}
        record['limitations'] = [l for l in record.get('limitations', []) if not l.startswith('Route pattern')] + [
            'Instance suggested by a gap worker from ' + json.dumps(template['instances_suggested'].get('source')) +
            '; values describe the template until measured.']
        known.add(url)
        added.append(record)
    if added:
        log(f'gap feedback: {len(added)} suggested instances added to the model')
    return added
