"""Page assembly: merge measured (rendered / raw HTML) values with source attribution into one page record.

    best_summary()     the best measured lens of one URL: desktop, else mobile, else raw HTML
    merge_measured()   rendered values with source attribution (stage E); falls back to source values
    empty_page()       the source-side record for a URL no template matched
    runtime_performance()  the browser Web Vitals probe per device (every rendered page)
    assemble_page()    the page record written to site_model/pages/<page_id>.json
"""

from __future__ import annotations

import hashlib
import json

from seo_agents.codebase_exploration.site_model.source_lens.value_field_records import value_field_record
from seo_agents.codebase_exploration.site_model.site_model_assembly.eeat_candidates import eeat_candidates
from seo_agents.codebase_exploration.site_model.site_model_assembly.keyword_profile import keyword_profile


def best_summary(result):
    lenses = (result or {}).get('lenses', {})
    for name in ('desktop', 'mobile'):
        if lenses.get(name, {}).get('status') == 'success':
            return lenses[name]
    return (lenses.get('raw') or {}).get('summary')


def merge_measured(page, source, measured, attribute):
    """Rendered values with source attribution (stage E). Falls back to source values."""
    summary = best_summary(measured)
    if summary is None:
        return source, None
    lens = 'raw-html' if summary is ((measured.get('lenses') or {}).get('raw') or {}).get('summary') else 'rendered'
    return attribute(page, source, summary, lens), lens


def empty_page():
    return {'composition': [], 'head': {'title': value_field_record(), 'description': value_field_record(), 'canonical': value_field_record(), 'robots': value_field_record(),
            'lang': value_field_record(), 'viewport': value_field_record(), 'og': {}, 'twitter': {}, 'hreflang': [], 'json_ld': [], 'keywords': value_field_record()},
            'headings': [], 'content': {'main_words': None, 'blocks': []}, 'links': {'out': [], 'in_count': None, 'click_depth': None},
            'images': [], 'limitations': ['No source template matched this URL; values come from measurement only.']}


def runtime_performance(measured):
    """{device: browser Web Vitals probe} from the rendered lenses (browser_web_vitals_probe.py), or None."""
    lenses = (measured or {}).get('lenses') or {}
    probes = {device: (lenses.get(device) or {}).get('web_vitals_probe') for device in ('mobile', 'desktop')}
    probes = {device: probe for device, probe in probes.items() if isinstance(probe, dict) and probe.get('status') == 'success'}
    return probes or None


def assemble_page(page, values, measured, lens, click_depth):
    rendering = (measured or {}).get('rendering') or {'raw_html_words': None, 'rendered_words': None, 'js_dependent': None}
    rendering['method'] = 'measured' if measured else 'source-only'
    raw = ((measured or {}).get('lenses') or {}).get('raw') or {}
    record = {
        'id': page['id'], 'url': page['url'], 'route': page['route'], 'template': page['template'], 'kind': page['kind'],
        'is_dynamic': page['is_dynamic'], 'instance_status': page['instance_status'], 'discovered_by': page['discovered_by'],
        'composition': values.get('composition', []), 'lens': lens or 'source',
        'rendering': rendering,
        'http': {k: raw.get(k) for k in ('status', 'http_status', 'final_url', 'redirect_chain', 'headers', 'request_to_headers_ms')} if raw else None,
        'head': values['head'], 'headings': values['headings'], 'content': values['content'],
        'links': {**values['links'], 'click_depth': click_depth}, 'images': values['images'],
        'structured_data': values['head'].get('json_ld', []),
        'mobile_parity': ((measured or {}).get('lenses') or {}).get('mobile_parity'),
        'landmarks': (best_summary(measured) or {}).get('landmarks') if measured else None,
        'performance': None, 'runtime_performance': runtime_performance(measured), 'eeat': eeat_candidates(values),
        'keywords': keyword_profile(values),
        'limitations': values.get('limitations', []) + ([] if measured else
                       ['Source-only: values are what the source declares; runtime/CMS data and conditional rendering are not observed.']),
        'inputs_sha256': None,
    }
    if page.get('content_source'):
        record['content_source'] = page['content_source']
    if page['instance_status'] == 'template':
        record['limitations'].append('Route pattern: values describe the template, not a specific instance.')
    record['inputs_sha256'] = hashlib.sha256(json.dumps(record['composition']).encode()).hexdigest()[:16]
    return record
