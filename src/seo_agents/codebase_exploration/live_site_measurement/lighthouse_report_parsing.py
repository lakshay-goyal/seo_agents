"""Read one Lighthouse JSON report (CLI or PageSpeed Insights) into the compact record the site model stores.

Lighthouse 13 (Oct 2025) removed many audits that Lighthouse 12 had and replaced them with "insight" audits
(`largest-contentful-paint-element` -> `lcp-breakdown-insight`, `render-blocking-resources` -> `render-blocking-insight`,
`uses-long-cache-ttl` -> `cache-insight`, ...). Both generations are read here and normalized to one `topic` name, so
the checks never depend on which Lighthouse version produced the report.

    parse_report(report) -> {
        metrics            {lcp_ms, fcp_ms, cls, tbt_ms, si_ms, tti_ms, ttfb_ms}   lab values of THIS run
        scores             {performance, seo, accessibility, best-practices}       0..1 (Lighthouse's own weighting)
        lcp_element        {selector, snippet, label}                             the element that was the LCP
        lcp_resource       {url, transfer_bytes, priority}                        its image request (network-requests)
        lcp_breakdown      {time_to_first_byte, resource_load_delay, resource_load_duration, element_render_delay} ms
        lcp_discovery      {request_discoverable, eagerly_loaded, priority_hinted}  True = good
        layout_shift_culprits  [{selector, snippet, label, score, causes}]       which elements moved and why
        long_tasks         [{url, duration_ms, start_ms}]                         main-thread tasks > 50 ms
        javascript_execution   [{url, total_ms, scripting_ms, parse_compile_ms}]  per-script CPU time
        main_thread_breakdown  {group: ms}                                        script, style/layout, paint, ...
        third_parties      [{entity, transfer_bytes, main_thread_ms}]
        resource_summary   {type: {requests, transfer_bytes}}                     script / image / font / ...
        document_latency   {no_redirects, server_responds_quickly, uses_compression}
        opportunities      [{id, topic, savings_ms, savings_bytes, metric_savings, items}]  FAILING audits only
        failed_seo_audits  [audit ids]
        tool, lighthouse_major, form_factor, throttling, simulated_network {throughput_kbps, rtt_ms, cpu_slowdown}
    }

Important when reading the numbers: Lighthouse's default mobile run SIMULATES a slow 4G phone (throttlingMethod
'simulate'), so `metrics` are estimates for that device, while `lcp_breakdown` durations come from the unthrottled
trace. On a fast (local) server that trace hides download time, so the LCP resource's size is also converted to an
estimated download time on the simulated network (web_vitals_diagnosis.diagnose_lcp).
"""

from __future__ import annotations

import re

from seo_agents.shared.config.web_vitals_thresholds import LIGHTHOUSE_METRIC_AUDITS

# audit id (Lighthouse 12 and 13) -> topic. A topic is what the checks reason about.
AUDIT_TOPICS = {
    'render-blocking-resources': 'render_blocking', 'render-blocking-insight': 'render_blocking',
    'unused-javascript': 'unused_javascript', 'unused-css-rules': 'unused_css',
    'unminified-javascript': 'unminified_javascript', 'unminified-css': 'unminified_css',
    'uses-text-compression': 'text_compression',
    'uses-responsive-images': 'image_delivery', 'modern-image-formats': 'image_delivery', 'uses-webp-images': 'image_delivery',
    'uses-optimized-images': 'image_delivery', 'efficient-animated-content': 'image_delivery', 'offscreen-images': 'image_delivery',
    'image-delivery-insight': 'image_delivery',
    'prioritize-lcp-image': 'lcp_discovery', 'lcp-lazy-loaded': 'lcp_discovery', 'lcp-discovery-insight': 'lcp_discovery',
    'server-response-time': 'server_response', 'redirects': 'redirects', 'document-latency-insight': 'document_latency',
    'legacy-javascript': 'legacy_javascript', 'legacy-javascript-insight': 'legacy_javascript',
    'duplicated-javascript': 'duplicated_javascript', 'duplicated-javascript-insight': 'duplicated_javascript',
    'uses-rel-preconnect': 'network_dependency_chain', 'critical-request-chains': 'network_dependency_chain',
    'network-dependency-tree-insight': 'network_dependency_chain',
    'uses-long-cache-ttl': 'cache_lifetimes', 'cache-insight': 'cache_lifetimes',
    'font-display': 'font_display', 'font-display-insight': 'font_display',
    'third-party-summary': 'third_parties', 'third-parties-insight': 'third_parties',
    'dom-size': 'dom_size', 'dom-size-insight': 'dom_size',
    'forced-reflow-insight': 'forced_reflow', 'non-composited-animations': 'non_composited_animations',
    'unsized-images': 'unsized_images', 'layout-shifts': 'layout_shift_culprits', 'cls-culprits-insight': 'layout_shift_culprits',
    'bootup-time': 'javascript_execution', 'mainthread-work-breakdown': 'main_thread_work',
    'total-byte-weight': 'total_byte_weight', 'viewport-insight': 'viewport', 'uses-http2': 'modern_http',
    'modern-http-insight': 'modern_http',
}
# Diagnostics measure a cost, not a saving: their numericValue is a total (bytes, ms, elements), never "savings".
DIAGNOSTIC_TOPICS = {'total_byte_weight', 'main_thread_work', 'javascript_execution', 'dom_size', 'layout_shift_culprits',
                     'unsized_images', 'network_dependency_chain', 'lcp_discovery', 'third_parties', 'non_composited_animations',
                     'forced_reflow', 'viewport'}
NOT_SCORED_MODES = {'informative', 'notApplicable', 'manual', 'error'}
LCP_PHASE_NAMES = {'TTFB': 'time_to_first_byte', 'Load Delay': 'resource_load_delay', 'Load Time': 'resource_load_duration',
                   'Render Delay': 'element_render_delay', 'timeToFirstByte': 'time_to_first_byte',
                   'resourceLoadDelay': 'resource_load_delay', 'resourceLoadDuration': 'resource_load_duration',
                   'elementRenderDelay': 'element_render_delay'}
LCP_DISCOVERY_NAMES = {'requestDiscoverable': 'request_discoverable', 'eagerlyLoaded': 'eagerly_loaded',
                       'priorityHinted': 'priority_hinted'}
DOCUMENT_LATENCY_NAMES = {'noRedirects': 'no_redirects', 'serverResponseIsFast': 'server_responds_quickly',
                          'usesCompression': 'uses_compression'}
ITEM_KEYS = ('url', 'wastedBytes', 'totalBytes', 'wastedMs', 'cacheLifetimeMs')
TOP_ROWS = 5


def number(raw):
    return raw if isinstance(raw, (int, float)) and not isinstance(raw, bool) else None


def details_of(audit):
    return (audit or {}).get('details') or {} if isinstance(audit, dict) else {}


def node_record(node):
    """A Lighthouse node -> {selector, snippet, label}; None when it is not a DOM node."""
    if not isinstance(node, dict) or node.get('type') not in (None, 'node') or not (node.get('selector') or node.get('snippet')):
        return None
    return {'selector': node.get('selector'), 'snippet': (node.get('snippet') or '')[:300], 'label': node.get('nodeLabel')}


def walk_items(details):
    """Every row of a details block, descending into list/list-section/table containers."""
    for item in details.get('items') or [] if isinstance(details, dict) else []:
        if not isinstance(item, dict):
            continue
        if item.get('type') in ('table', 'list', 'checklist', 'list-section') and ('items' in item or 'value' in item):
            yield item
            yield from walk_items(item if 'items' in item else item.get('value') or {})
        else:
            yield item


def lab_metrics(audits):
    metrics = {}
    for key, audit_id in LIGHTHOUSE_METRIC_AUDITS.items():
        value = number((audits.get(audit_id) or {}).get('numericValue'))
        if value is not None:
            metrics[key] = round(value, 4 if key == 'cls' else 1)
    return metrics


def lcp_element_and_breakdown(audits):
    """(element, breakdown ms) from `lcp-breakdown-insight` (13) or `largest-contentful-paint-element` (12)."""
    element, breakdown = None, {}
    for audit_id in ('lcp-breakdown-insight', 'largest-contentful-paint-element'):
        for row in walk_items(details_of(audits.get(audit_id))):
            element = element or node_record(row) or node_record(row.get('node'))
            phase = LCP_PHASE_NAMES.get(row.get('subpart') or row.get('phase'))
            duration = number(row.get('duration') if 'duration' in row else row.get('timing'))
            if phase and duration is not None:
                breakdown[phase] = round(duration, 1)
        if element or breakdown:
            break
    return element, breakdown


def checklist(details, names):
    """A Lighthouse 13 checklist {name: {label, value}} -> {our name: bool}."""
    for block in [details] + list(walk_items(details)):
        if isinstance(block, dict) and block.get('type') == 'checklist' and isinstance(block.get('items'), dict):
            return {names[k]: bool(v.get('value')) for k, v in block['items'].items() if k in names and isinstance(v, dict)}
    return {}


def lcp_discovery(audits):
    found = checklist(details_of(audits.get('lcp-discovery-insight')), LCP_DISCOVERY_NAMES)
    if not found:  # Lighthouse 12: two separate audits
        lazy = audits.get('lcp-lazy-loaded') or {}
        if lazy.get('score') is not None:
            found['eagerly_loaded'] = lazy['score'] >= 0.9
        preload = audits.get('prioritize-lcp-image') or {}
        if preload.get('score') is not None and preload.get('scoreDisplayMode') not in NOT_SCORED_MODES:
            found['priority_hinted'] = preload['score'] >= 0.9
    return found


def layout_shift_culprits(audits):
    rows = []
    for audit_id in ('cls-culprits-insight', 'layout-shifts'):
        for row in walk_items(details_of(audits.get(audit_id))):
            element = node_record(row.get('node'))
            if not element:
                continue
            causes = [sub.get('cause') for sub in ((row.get('subItems') or {}).get('items') or []) if isinstance(sub, dict) and sub.get('cause')]
            culprits = [node_record(sub.get('extra')) for sub in ((row.get('subItems') or {}).get('items') or []) if isinstance(sub, dict)]
            rows.append({**element, 'score': round(number(row.get('score')) or 0, 4), 'causes': sorted(set(causes)),
                         'culprit_elements': [c for c in culprits if c][:3]})
        if rows:
            break
    return sorted(rows, key=lambda r: -r['score'])[:TOP_ROWS]


def table_rows(audits, audit_id, mapping):
    rows = []
    for row in walk_items(details_of(audits.get(audit_id))):
        out = {ours: (round(row[theirs], 1) if isinstance(number(row.get(theirs)), float) else row.get(theirs))
               for ours, theirs in mapping.items() if row.get(theirs) is not None}
        if out:
            rows.append(out)
    return rows[:TOP_ROWS]


def third_parties(audits):
    for audit_id in ('third-parties-insight', 'third-party-summary'):
        rows = []
        for row in walk_items(details_of(audits.get(audit_id))):
            entity = row.get('entity')
            entity = entity.get('text') if isinstance(entity, dict) else entity
            if entity:
                rows.append({'entity': entity, 'transfer_bytes': number(row.get('transferSize')),
                             'main_thread_ms': round(number(row.get('mainThreadTime')) or 0, 1)})
        if rows:
            return sorted(rows, key=lambda r: -(r['main_thread_ms'] or 0))[:TOP_ROWS]
    return []


def resource_summary(audits):
    out = {}
    for row in walk_items(details_of(audits.get('resource-summary'))):
        if row.get('resourceType'):
            out[row['resourceType']] = {'requests': number(row.get('requestCount')), 'transfer_bytes': number(row.get('transferSize'))}
    return out


def document_latency(audits):
    found = checklist(details_of(audits.get('document-latency-insight')), DOCUMENT_LATENCY_NAMES)
    if not found:  # Lighthouse 12
        for audit_id, name in (('redirects', 'no_redirects'), ('server-response-time', 'server_responds_quickly'),
                               ('uses-text-compression', 'uses_compression')):
            score = (audits.get(audit_id) or {}).get('score')
            if score is not None:
                found[name] = score >= 0.9
    return found


def savings(audit):
    """(savings_ms, savings_bytes, metric_savings) for one audit, whichever Lighthouse version wrote it."""
    details = details_of(audit)
    metric_savings = {k: v for k, v in (audit.get('metricSavings') or {}).items() if number(v)}
    savings_ms = number(details.get('overallSavingsMs')) or max([v for k, v in metric_savings.items() if k in ('LCP', 'FCP')] or [0])
    savings_bytes = number(details.get('overallSavingsBytes'))
    if AUDIT_TOPICS.get(audit.get('id')) in DIAGNOSTIC_TOPICS:
        return round(savings_ms or 0), savings_bytes, metric_savings
    if savings_bytes is None and audit.get('numericUnit') == 'byte':
        savings_bytes = number(audit.get('numericValue'))
    if savings_bytes is None:
        wasted = [number(row.get('wastedBytes')) for row in details.get('items') or [] if isinstance(row, dict)]
        savings_bytes = sum(w for w in wasted if w) or None
    if not savings_ms and audit.get('numericUnit') == 'millisecond' and AUDIT_TOPICS.get(audit.get('id')) == 'render_blocking':
        savings_ms = number(audit.get('numericValue')) or 0
    return round(savings_ms or 0), savings_bytes, metric_savings


def opportunity_items(audit):
    items = []
    for row in walk_items(details_of(audit)):
        item = {k: row[k] for k in ITEM_KEYS if k in row}
        node = node_record(row.get('node'))
        if node:
            item['selector'], item['snippet'] = node['selector'], node['snippet']
        if item:
            items.append(item)
        if len(items) >= TOP_ROWS:
            break
    return items


def failing_audits(audits):
    """Every audit with a known topic that scored below 0.9 (Lighthouse's 'passed' line)."""
    rows = []
    for audit_id, audit in audits.items():
        topic = AUDIT_TOPICS.get(audit_id)
        score = (audit or {}).get('score') if isinstance(audit, dict) else None
        if not topic or score is None or score >= 0.9 or audit.get('scoreDisplayMode') in NOT_SCORED_MODES:
            continue
        savings_ms, savings_bytes, metric_savings = savings({**audit, 'id': audit_id})
        rows.append({'id': audit_id, 'topic': topic, 'title': audit.get('title'), 'savings_ms': savings_ms,
                     'savings_bytes': savings_bytes, 'metric_savings': metric_savings or None, 'items': opportunity_items(audit)})
    rows.sort(key=lambda o: (-(o['savings_ms'] or 0), -(o['savings_bytes'] or 0)))
    return rows


def failed_seo_audits(report, audits):
    refs = {ref.get('id') for ref in ((report.get('categories') or {}).get('seo') or {}).get('auditRefs', [])}
    return sorted(audit_id for audit_id, audit in audits.items() if audit_id in refs and (audit or {}).get('score') == 0)


SRC_ATTRIBUTE = re.compile(r'\bsrc="([^"]+)"')


def lcp_resource(audits, element):
    """{url, transfer_bytes, priority} of the LCP image request (matched by the element's src), or None."""
    match = SRC_ATTRIBUTE.search(str((element or {}).get('snippet') or ''))
    if not match:
        return None
    src = match.group(1).split('#')[0]
    for row in walk_items(details_of(audits.get('network-requests'))):
        url = str(row.get('url') or '')
        if url and (url == src or url.endswith('/' + src.lstrip('./').lstrip('/'))):
            return {'url': url, 'transfer_bytes': number(row.get('transferSize')), 'priority': row.get('priority')}
    return None


def simulated_network(settings):
    """Lighthouse's simulated network for this run ({throughput_kbps, rtt_ms}); None when the run was not simulated."""
    throttling = settings.get('throttling') or {}
    if settings.get('throttlingMethod') != 'simulate' or not number(throttling.get('throughputKbps')):
        return None
    return {'throughput_kbps': throttling['throughputKbps'], 'rtt_ms': number(throttling.get('rttMs')),
            'cpu_slowdown': number(throttling.get('cpuSlowdownMultiplier'))}


def lighthouse_major_version(report):
    try:
        return int(str(report.get('lighthouseVersion') or '').split('.')[0])
    except ValueError:
        return None


def parse_report(report):
    """The compact record described in the module docstring (missing parts are simply absent or empty)."""
    report = report if isinstance(report, dict) else {}
    audits = report.get('audits') if isinstance(report.get('audits'), dict) else {}
    element, breakdown = lcp_element_and_breakdown(audits)
    settings = report.get('configSettings') or {}
    main_thread = {row.get('group'): round(number(row.get('duration')) or 0, 1)
                   for row in walk_items(details_of(audits.get('mainthread-work-breakdown'))) if row.get('group')}
    return {
        'metrics': lab_metrics(audits),
        'scores': {name: (category or {}).get('score') for name, category in (report.get('categories') or {}).items()},
        'lcp_element': element,
        'lcp_resource': lcp_resource(audits, element),
        'lcp_breakdown': breakdown or None,
        'lcp_discovery': lcp_discovery(audits) or None,
        'layout_shift_culprits': layout_shift_culprits(audits),
        'long_tasks': table_rows(audits, 'long-tasks', {'url': 'url', 'duration_ms': 'duration', 'start_ms': 'startTime'}),
        'javascript_execution': table_rows(audits, 'bootup-time', {'url': 'url', 'total_ms': 'total', 'scripting_ms': 'scripting',
                                                                    'parse_compile_ms': 'scriptParseCompile'}),
        'main_thread_breakdown': main_thread or None,
        'third_parties': third_parties(audits),
        'resource_summary': resource_summary(audits) or None,
        'total_byte_weight': number((audits.get('total-byte-weight') or {}).get('numericValue')),
        'dom_size': number((audits.get('dom-size-insight') or audits.get('dom-size') or {}).get('numericValue')),
        'document_latency': document_latency(audits) or None,
        'opportunities': failing_audits(audits)[:20],
        'failed_seo_audits': failed_seo_audits(report, audits),
        'tool': 'lighthouse ' + str(report.get('lighthouseVersion') or ''),
        'lighthouse_major': lighthouse_major_version(report),
        'form_factor': settings.get('formFactor'),
        'throttling': settings.get('throttlingMethod'),
        'simulated_network': simulated_network(settings),
    }
