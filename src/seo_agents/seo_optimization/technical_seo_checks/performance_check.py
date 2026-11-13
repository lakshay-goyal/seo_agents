"""Check 19 (deterministic): Core Web Vitals and page speed, judged per device with the data kind always stated.

Evidence, strongest first (never blended into one score):
    field-url      CrUX p75 of real users on THIS URL (28 days)          -> the Core Web Vitals assessment
    field-origin   CrUX p75 of the whole origin (page had too little data) -> labelled origin-wide
    lab            Lighthouse median of N runs on an emulated device       -> diagnostics, budgets, regressions
    browser probe  one headless load + synthetic disclosure clicks         -> which element shifted / which script blocked
INP is only ever reported from field data: a lab run has no real interactions. TBT (lab) and synthetic interaction
latency are diagnostics that point at the same causes, and are labelled as such.

Findings (all advice: speed fixes are code/config judgement calls), topics:
    performance.lcp / .cls / .inp / .fcp / .ttfb / .tbt   metric over its "good" line, with root causes (web_vitals_diagnosis.py)
    performance.<topic>                                 failing Lighthouse audit by topic (render_blocking, unused_javascript, ...)
    performance.main_thread / .interaction_latency      long tasks and slow synthetic interactions (INP diagnostics)
    performance.budget / .regression                    budgets exceeded, confirmed regressions against the previous run
    performance.field_data                              no real-user data (site-wide, once)
    performance.compression (site change), .cache_control, .static_cache, .server_response, .font-display, .js_dependency
`media_technical` owns image changes (dimensions, lazy-loading, fetchpriority) and image weight; this check names the
LCP element and the cause but does not repeat those changes.
"""

from __future__ import annotations

from seo_agents.seo_optimization.change_proposals import change_operations
from seo_agents.exploration_report_reader.hosting_config_locations import response_header_config_location
from seo_agents.seo_optimization.change_proposals.change_operations import platform_change
from seo_agents.seo_optimization.seo_check_framework.base_seo_check import BaseSeoCheck, check_result
from seo_agents.seo_optimization.seo_check_framework.page_context import PageContext
from seo_agents.seo_optimization.technical_seo_checks.web_vitals_diagnosis import (diagnose_cls, diagnose_interaction, diagnose_lcp,
                                                                                    framework_hint, main_thread_blockers,
                                                                                    slowest_interaction)
from seo_agents.shared.config.web_vitals_thresholds import (CORE_WEB_VITAL, LAB_DIAGNOSTIC, POOR, WEB_VITAL_METRICS,
                                                            classify_metric_value, core_web_vitals_assessment, format_metric_value)
from seo_agents.shared.exploration_contract import exploration_signals

PERFORMANCE_CHECK_NAME = 'performance'
DEVICES = ('mobile', 'desktop')
REPORTED_METRICS = ('lcp_ms', 'cls', 'inp_ms', 'fcp_ms', 'ttfb_ms', 'tbt_ms')
METRIC_FIX = {'lcp_ms': 'serve the LCP element in the initial HTML, prioritise it, make it smaller and cut render-blocking CSS/JS',
              'cls': 'reserve space for images/embeds/ads (width/height or aspect-ratio) and avoid injecting content above existing content',
              'inp_ms': 'break up long tasks, defer non-critical JS and keep event handlers light',
              'tbt_ms': 'split and defer JavaScript; remove unused libraries and heavy third-party scripts',
              'ttfb_ms': 'cache HTML at the CDN edge (static generation), reduce server work, avoid redirects',
              'fcp_ms': 'inline critical CSS, defer the rest, and reduce render-blocking resources'}
# Failing Lighthouse audits by topic (lighthouse_report_parsing.AUDIT_TOPICS). Topics handled elsewhere are absent.
TOPIC_ADVICE = {
    'render_blocking': 'Inline critical CSS and defer/async non-critical CSS and scripts in <head>',
    'unused_javascript': 'Code-split by route and drop unused JS (dynamic import(), tree-shaking)',
    'unused_css': 'Remove unused CSS (purge utility classes, split CSS per route)',
    'unminified_javascript': 'Minify JavaScript in the production build',
    'unminified_css': 'Minify CSS in the production build',
    'redirects': 'Avoid multiple page redirects; link straight to the final URL',
    'legacy_javascript': 'Stop shipping legacy polyfills/transpiled code to modern browsers (modern browserslist / module build)',
    'duplicated_javascript': 'Deduplicate JavaScript modules bundled more than once',
    'network_dependency_chain': 'Shorten critical request chains: preconnect to critical third-party origins and avoid '
                                'CSS/JS that loads further critical files',
    'third_parties': 'Load third-party scripts after the page is interactive (or on interaction) and drop unused ones',
    'dom_size': 'Reduce the number of DOM nodes (paginate or virtualise long lists, avoid deeply nested wrappers)',
    'forced_reflow': 'Avoid reading layout (offsetHeight, getBoundingClientRect) right after writing styles in the same task',
    'non_composited_animations': 'Animate transform/opacity only; other animated properties trigger layout and can shift content',
    'modern_http': 'Serve assets over HTTP/2 or HTTP/3',
    'viewport': 'Use <meta name="viewport" content="width=device-width, initial-scale=1"> so taps are not delayed',
}
# Covered by other findings here or by media_technical; never repeated as a generic audit finding.
TOPICS_HANDLED_ELSEWHERE = {'image_delivery', 'lcp_discovery', 'unsized_images', 'layout_shift_culprits', 'text_compression',
                            'document_latency', 'server_response', 'cache_lifetimes', 'font_display', 'javascript_execution',
                            'main_thread_work', 'total_byte_weight'}
SEO_AUDITS = {'document-title': 'missing <title>', 'meta-description': 'missing meta description', 'link-text': 'non-descriptive link text',
              'crawlable-anchors': 'links without a crawlable href', 'is-crawlable': 'page is blocked from indexing',
              'robots-txt': 'robots.txt is invalid', 'image-alt': 'images without alt text', 'hreflang': 'invalid hreflang',
              'canonical': 'invalid rel=canonical', 'tap-targets': 'tap targets too small/close', 'target-size': 'tap targets too small',
              'font-size': 'text too small to read on mobile', 'http-status-code': 'unsuccessful HTTP status code',
              'structured-data': 'invalid structured data', 'plugins': 'browser plugins (Flash/Java) used'}
IMPACT_RANK = {'low': 0, 'medium': 1, 'high': 2}


def advice(ctx, topic, text, impact, evidence=None):
    return change_operations.advice(ctx, PERFORMANCE_CHECK_NAME, topic, text, impact=impact, evidence=evidence)


def lab_record(perf, device):
    lab = perf.get(device) if isinstance(perf.get(device), dict) else None
    if lab and lab.get('status') in ('success', 'partial') and (lab.get('metrics') or lab.get('opportunities')):
        return lab
    return None


def field_record(perf, device):
    field = perf.get('field_data') if isinstance(perf.get('field_data'), dict) else {}
    record = field.get(device)
    return record if isinstance(record, dict) and record.get('metrics') else None


def metric_observations(perf, device):
    """{metric: {'value', 'category', 'data_kind', 'source'}} for one device: field wins per metric, lab otherwise
    (INP never from lab)."""
    out = {}
    record, lab = field_record(perf, device), lab_record(perf, device)
    for key in REPORTED_METRICS:
        field_metric = ((record or {}).get('metrics') or {}).get(key)
        if field_metric and field_metric.get('p75') is not None:
            kind = 'field-' + (record.get('scope') or 'url')
            period = (record.get('collection_period') or {})
            out[key] = {'value': field_metric['p75'], 'category': classify_metric_value(key, field_metric['p75']),
                        'data_kind': kind, 'source': f"CrUX p75, {record.get('scope')} scope, 28 days to {period.get('last_date')}"}
        elif lab and key != 'inp_ms' and (lab.get('metrics') or {}).get(key) is not None:
            value = lab['metrics'][key]
            out[key] = {'value': value, 'category': classify_metric_value(key, value), 'data_kind': 'lab',
                        'source': f"{lab.get('tool') or 'lab'}, median of {lab.get('runs') or 1} run(s)"}
    return out


def core_web_vitals_summary(perf):
    """{device: {'assessment', 'scope', 'collection_period', 'metrics'}} from field data only."""
    out = {}
    for device in DEVICES:
        record = field_record(perf, device)
        if not record:
            out[device] = {'assessment': 'no-field-data'}
            continue
        p75 = {k: v.get('p75') for k, v in record['metrics'].items()}
        out[device] = {'assessment': core_web_vitals_assessment(p75), 'inp_assessed': p75.get('inp_ms') is not None,
                       'notes': record.get('notes'), 'scope': record.get('scope'),
                       'collection_period': record.get('collection_period'),
                       'metrics': {k: {'p75': v.get('p75'), 'category': v.get('category')} for k, v in record['metrics'].items()}}
    return out


def metric_impact(key, worst_category, data_kind):
    definition = WEB_VITAL_METRICS[key]
    impact = 'high' if worst_category == POOR else 'medium'
    if definition.kind != CORE_WEB_VITAL or data_kind == 'field-origin':
        impact = 'medium' if impact == 'high' else 'low'
    if definition.kind == LAB_DIAGNOSTIC and worst_category != POOR:
        impact = 'low'
    return impact


def metric_findings(ctx, perf, out, data):
    observations = {device: metric_observations(perf, device) for device in DEVICES}
    data['observations'] = observations
    framework = ctx.get('framework')
    for key in REPORTED_METRICS:
        failing = {d: o[key] for d, o in observations.items() if key in o and o[key]['category'] not in (None, 'good')}
        if not failing:
            continue
        worst_device = max(failing, key=lambda d: (failing[d]['category'] == POOR, d == 'mobile'))
        worst = failing[worst_device]
        definition = WEB_VITAL_METRICS[key]
        shown = ', '.join(f'{d} {format_metric_value(key, o["value"])} ({o["data_kind"]})' for d, o in failing.items())
        prefix = 'Origin-wide real-user data (this page has too few visits for its own): ' if worst['data_kind'] == 'field-origin' else ''
        label = definition.label + (' (lab proxy for responsiveness, not INP)' if key == 'tbt_ms' else '')
        evidence = {'metric': key, 'good': definition.good, 'poor': definition.poor, 'metric_kind': definition.kind,
                    'by_device': failing}
        causes = []
        # Causes only from the failing device's own evidence: a mobile trace says nothing about a desktop problem.
        if key == 'lcp_ms':
            causes = diagnose_lcp(lab_record(perf, worst_device), field_record(perf, worst_device),
                                  (ctx.get('runtime_performance') or {}).get(worst_device), ctx.get('rendering'), framework)
        elif key == 'cls':
            causes = diagnose_cls(lab_record(perf, worst_device), (ctx.get('runtime_performance') or {}).get(worst_device))
        if causes:
            evidence['root_causes'] = causes
            fix = '; '.join(dict.fromkeys(c['fix'] for c in causes[:2]))
        elif key in ('lcp_ms', 'cls'):
            evidence['root_causes'] = f'not identified: no {worst_device} lab diagnostics for this page'
            fix = METRIC_FIX[key]
        else:
            fix = METRIC_FIX[key]
        out.append(advice(ctx, f'performance.{key.split("_")[0]}', f'{prefix}{label} needs work - {shown}; good <= '
                          f'{format_metric_value(key, definition.good)}: {fix}.', metric_impact(key, worst['category'], worst['data_kind']),
                          evidence))


def opportunity_findings(ctx, perf, out):
    """One finding per failing Lighthouse topic (mobile first, desktop only when mobile passed it)."""
    seen = set()
    for device in DEVICES:
        lab = lab_record(perf, device) or {}
        for item in lab.get('opportunities') or []:
            topic = item.get('topic') if isinstance(item, dict) else None
            if topic not in TOPIC_ADVICE or topic in seen:
                continue
            seen.add(topic)
            savings_ms, savings_bytes = item.get('savings_ms') or 0, item.get('savings_bytes') or 0
            impact = 'high' if savings_ms >= 1000 else 'medium' if savings_ms >= 300 or savings_bytes >= 100_000 else 'low'
            text = TOPIC_ADVICE[topic]
            hint_topic = {'unused_javascript': 'javascript', 'third_parties': 'third_party', 'legacy_javascript': 'javascript'}.get(topic)
            hint = framework_hint(ctx.get('framework'), hint_topic) if hint_topic else None
            if hint:
                text += f' ({hint})'
            out.append(advice(ctx, 'performance.' + topic, text + '.', impact,
                              {'device': device, 'lighthouse_audit': item.get('id'), 'savings_ms': savings_ms, 'savings_bytes': savings_bytes,
                               'items': [i.get('url') or i.get('selector') for i in item.get('items') or [] if isinstance(i, dict)][:5]}))
        for audit in lab.get('failed_seo_audits') or []:
            if isinstance(audit, str) and ('seo', audit) not in seen:
                seen.add(('seo', audit))
                out.append(advice(ctx, 'performance.seo_audit.' + audit, f'Lighthouse SEO audit failed: {SEO_AUDITS.get(audit, audit)} '
                                  f'(`{audit}`).', 'low', {'audit': audit}))


def responsiveness_findings(ctx, perf, out, data):
    """INP diagnostics: scripts blocking the main thread and the slowest synthetic interaction (never called INP)."""
    runtime = ctx.get('runtime_performance') or {}
    blockers = main_thread_blockers(lab_record(perf, 'mobile') or lab_record(perf, 'desktop'), runtime)
    if blockers:
        hint = framework_hint(ctx.get('framework'), 'javascript')
        out.append(advice(ctx, 'performance.main_thread', 'Scripts block the main thread for long stretches, which delays '
                          'responses to taps and clicks (INP) and the first paint: split these tasks (yield to the main thread), '
                          'defer or remove non-critical scripts' + (f' ({hint})' if hint else '') + '.',
                          'medium' if (blockers[0].get('cpu_ms') or 0) >= 250 else 'low', {'scripts': blockers}))
    device, interaction = slowest_interaction(runtime)
    if interaction:
        data['slowest_synthetic_interaction'] = {'device': device, **interaction}
    if interaction and classify_metric_value('inp_ms', interaction.get('duration_ms')) not in (None, 'good'):
        causes = diagnose_interaction(interaction)
        cpu = ((runtime.get(device) or {}).get('synthetic_interactions') or {}).get('cpu_slowdown') or 1
        out.append(advice(ctx, 'performance.interaction_latency', f'A synthetic click on {((interaction.get("target") or {}).get("selector")) or "a control"} '
                          f'took {interaction.get("duration_ms")} ms to the next paint ({device}, CPU slowdown {cpu}x; one lab interaction, '
                          f'not INP): ' + (causes[0]['fix'] if causes else METRIC_FIX['inp_ms']) + '.',
                          'medium' if classify_metric_value('inp_ms', interaction.get('duration_ms')) == POOR else 'low',
                          {'interaction': interaction, 'root_causes': causes, 'data_kind': 'synthetic-interaction'}))


def budget_and_regression_findings(ctx, perf, out, data):
    budget = perf.get('budget') or {}
    exceeded = {d: [r for r in rows if r.get('status') == 'exceeded'] for d, rows in budget.items()}
    exceeded = {d: rows for d, rows in exceeded.items() if rows}
    noisy = {d: [r['metric'] for r in rows if r.get('status') == 'exceeded-noisy'] for d, rows in budget.items()}
    noisy = {d: m for d, m in noisy.items() if m}
    if budget:
        data['budget'] = budget
    if exceeded:
        listed = '; '.join(f'{d}: ' + ', '.join(f"{r['metric']} {r['value']} > {r['budget']}" for r in rows) for d, rows in exceeded.items())
        out.append(advice(ctx, 'performance.budget', f'Performance budget exceeded in every run ({listed}). Budgets come from '
                          f'{(ctx.get("web_vitals_site") or {}).get("budgets_source") or "the defaults"}; fix or adjust them deliberately.',
                          'medium', {'exceeded': exceeded, 'noisy': noisy or None}))
    comparison = perf.get('comparison')
    if comparison:
        data['comparison'] = comparison
    regressed = {d: [v for v in rows if v['status'] == 'regressed'] for d, rows in ((comparison or {}).get('devices') or {}).items()}
    regressed = {d: rows for d, rows in regressed.items() if rows}
    if regressed:
        listed = '; '.join(f'{d}: ' + ', '.join(f"{v['metric']} {v['previous']} -> {v['current']}" for v in rows) for d, rows in regressed.items())
        out.append(advice(ctx, 'performance.regression', f'Confirmed lab regression since the run of {comparison.get("previous_run_at")} '
                          f'({listed}); every new run was worse than every previous run. Find the change that caused it before '
                          'shipping more.' + (' Other metrics improved: the change traded one metric for another.'
                                              if comparison.get('summary') == 'mixed' else ''),
                          'high', {'comparison': comparison}))


def field_data_finding(ctx, perf, out, data):
    field = perf.get('field_data') if isinstance(perf.get('field_data'), dict) else {}
    data['field_status'] = field.get('status') or 'not-collected'
    if field.get('status') in ('success', 'partial', None) or not ctx.reports_site_wide_items():
        return
    reason = field.get('reason') or field.get('error') or 'unknown'
    out.append(advice(ctx, 'performance.field_data', 'No real-user (field) Core Web Vitals for this site: ' + reason + '. Lab results '
                      'cannot replace them. Options: set CRUX_API_KEY and SEO_WEB_VITALS_FIELD_ORIGIN; or, if you own the site, '
                      'collect your own field data with the `web-vitals` library (attribution build) behind your consent '
                      'banner, sampled, without personal data - this tool never adds analytics itself.', 'low',
                      {'field_status': field.get('status'), 'reason': reason}))


def compression_findings(ctx, perf, advice_rows, site_changes):
    """Compression only from Lighthouse (`uses-text-compression` / document-latency `uses_compression` false): the HTTP
    probe sends no Accept-Encoding, so a missing Content-Encoding there proves nothing."""
    found = None
    for device in DEVICES:
        lab = lab_record(perf, device) or {}
        found = next((o for o in lab.get('opportunities') or [] if isinstance(o, dict) and o.get('topic') == 'text_compression'), None)
        if not found and (lab.get('document_latency') or {}).get('uses_compression') is False:
            found = {'id': 'document-latency-insight'}
        if found:
            break
    if not found:
        return
    evidence = {'lighthouse_audit': found.get('id'), 'savings_ms': found.get('savings_ms'), 'savings_bytes': found.get('savings_bytes'),
                'items': [i.get('url') for i in found.get('items') or [] if isinstance(i, dict)][:5]}
    hosting = ctx.get('hosting')
    if ctx.get('origin_is_local'):
        advice_rows.append(advice(ctx, 'performance.compression', 'Lighthouse found uncompressed text resources on the local '
                                  'server; verify production serves Brotli or gzip.', 'low', evidence))
        return
    site_changes.append(platform_change(
        'platform.compression', evidence, 'Content-Encoding: br (or gzip) for HTML, CSS, JS, SVG, JSON',
        where=f'{hosting or "server/CDN"}: enable Brotli/gzip compression ({response_header_config_location(hosting)})', hosting=hosting,
        change_id='chg_compression', impact='medium',
        rationale='Lighthouse: uncompressed HTML/CSS/JS is typically 3-5x larger and delays first paint'))


def cache_and_server_response_findings(ctx, perf, out):
    """HTML without CDN caching, static assets with short cache lifetimes, slow server response."""
    http = ctx.get('http') or {}
    headers = ctx.response_headers()
    if headers and 'html' in str(headers.get('content-type') or 'text/html').lower():
        cache = str(headers.get('cache-control') or '').lower()
        if not ctx.get('origin_is_local') and (not cache or 'no-store' in cache):
            out.append(advice(ctx, 'performance.cache_control', 'HTML has no Cache-Control (or no-store); allow CDN '
                              'caching, e.g. `public, max-age=0, s-maxage=300, stale-while-revalidate=86400`.', 'low',
                              {'cache-control': headers.get('cache-control')}))
    static = next((o for d in DEVICES for o in (lab_record(perf, d) or {}).get('opportunities') or []
                   if isinstance(o, dict) and o.get('topic') == 'cache_lifetimes'), None)
    if static and ctx.reports_site_wide_items():
        local = ctx.get('origin_is_local')
        out.append(advice(ctx, 'performance.static_cache', ('Static assets are served without long cache lifetimes'
                          + (' by the local server; verify production' if local else '')
                          + ': serve fingerprinted JS/CSS/images/fonts with `Cache-Control: public, max-age=31536000, immutable` '
                            'so repeat visits do not download them again.'), 'low' if local else 'medium',
                          {'items': [i.get('url') for i in static.get('items') or []][:5], 'savings_bytes': static.get('savings_bytes')}))
    ttfb = http.get('request_to_headers_ms')
    redirected = bool(http.get('redirect_chain'))  # the timing then includes redirect hops
    if isinstance(ttfb, (int, float)) and ttfb > 800 and not ctx.get('origin_is_local') and not redirected:
        out.append(advice(ctx, 'performance.server_response', f'The server took {round(ttfb)}ms to send headers '
                          '(good <= 800ms): cache the HTML at the edge or pre-render the route.',
                          'high' if ttfb > 1800 else 'medium', {'request_to_headers_ms': ttfb}))


def font_findings(ctx, perf, out):
    gaps = ctx.exploration_gap_codes(exploration_signals.PERFORMANCE_WEB_VITALS_COLLECTOR)
    font_audit = any(o.get('topic') == 'font_display' for d in DEVICES for o in (lab_record(perf, d) or {}).get('opportunities') or []
                     if isinstance(o, dict))
    if ('no-font-display' in gaps or font_audit) and ctx.reports_site_wide_items():  # site-wide: once
        hint = framework_hint(ctx.get('framework'), 'font')
        out.append(advice(ctx, 'performance.font-display', 'Web fonts block text while loading; add `font-display: swap` (or '
                          '`optional` to also avoid the layout shift when the font arrives) to each @font-face'
                          + (f' ({hint})' if hint else '') + '.', 'low', {'source': 'lighthouse' if font_audit else 'source scan'}))


def js_dependency_finding(ctx, out):
    rendering = ctx.get('rendering') or {}
    rendered, raw = rendering.get('rendered_words') or ctx.get('main_words'), rendering.get('raw_html_words')
    if raw is None and 'CSR' in ((ctx.get('raw_source') or {}).get('rendering_modes') or []):  # same fallback as technical
        raw = (ctx.get('raw_source') or {}).get('word_count')
    prerender_owned = ctx.get('head_scope') == 'shared-shell' or (isinstance(rendered, (int, float)) and isinstance(raw, (int, float))
                                                                 and rendered and raw < 0.5 * rendered)
    if (rendering.get('title_requires_js') or rendering.get('links_only_after_js')) and not prerender_owned:  # else technical.prerender
        what = [w for w, on in (('the <title>', rendering.get('title_requires_js')),
                                ('the internal links', rendering.get('links_only_after_js'))) if on]
        out.append(advice(ctx, 'performance.js_dependency', f'{" and ".join(what).capitalize()} only exist after '
                          'JavaScript runs; crawlers that do not execute JS (most AI crawlers, social previews) miss them and '
                          'Google defers them to the render queue. Put them in the initial HTML (SSR/prerender).',
                          'high', {k: rendering.get(k) for k in ('title_requires_js', 'links_only_after_js')}))


def check_performance(ctx, prior=None, writer=None):
    ctx = PageContext.of(ctx, prior or {})
    out, site_changes = [], []
    perf = ctx.get('performance') if isinstance(ctx.get('performance'), dict) else {}
    measured = any(lab_record(perf, d) or field_record(perf, d) for d in DEVICES)
    data = {'measured': measured, 'core_web_vitals': core_web_vitals_summary(perf) if perf else None,
            'lab_tool': next((lab_record(perf, d).get('tool') for d in DEVICES if lab_record(perf, d)), None)}
    if measured:
        metric_findings(ctx, perf, out, data)
        opportunity_findings(ctx, perf, out)
    else:
        data['reason'] = ((perf.get('reason') or (perf.get('mobile') or {}).get('reason') or (perf.get('mobile') or {}).get('error'))
                          if perf else None) or 'no Lighthouse/CrUX measurement for this page (one representative page per template is measured)'
    if perf or ctx.get('runtime_performance'):
        responsiveness_findings(ctx, perf, out, data)
    if perf:
        budget_and_regression_findings(ctx, perf, out, data)
        field_data_finding(ctx, perf, out, data)
    compression_findings(ctx, perf, out, site_changes)
    cache_and_server_response_findings(ctx, perf, out)
    font_findings(ctx, perf, out)
    js_dependency_finding(ctx, out)
    if not measured and ctx.get('runtime_performance'):
        runtime = ctx['runtime_performance']
        worst_device = max(runtime, key=lambda d: (runtime[d] or {}).get('cls') or 0)
        runtime_cls = (runtime[worst_device] or {}).get('cls') or 0
        cls_causes = diagnose_cls(None, runtime[worst_device])
        data['runtime_cls'] = runtime_cls
        if cls_causes and classify_metric_value('cls', runtime_cls) != 'good':
            out.append(advice(ctx, 'performance.cls', f'Layout shift {runtime_cls:.2f} in a headless {worst_device} load (browser-observed lab, '
                              f'not field data; good <= 0.10): {cls_causes[0]["fix"]}.', 'medium',
                              {'root_causes': cls_causes, 'data_kind': 'browser-observed-lab'}))
    out.sort(key=lambda a: -IMPACT_RANK.get(a.get('impact'), 0))
    return check_result(data=data, advice=out, site_changes=site_changes)


class PerformanceCheck(BaseSeoCheck):
    """Check: Core Web Vitals per device (field > lab, data kind stated), root causes, Lighthouse audits by topic, budgets,
    regressions, INP diagnostics, compression, caching, TTFB, fonts (deterministic)."""

    name = 'performance'
    skill = 'performance'
    seo_category = 'technical'
    uses_model = False
    depends_on = ()

    def run(self, ctx, prior, writer):
        return check_performance(ctx, prior or {}, writer)
