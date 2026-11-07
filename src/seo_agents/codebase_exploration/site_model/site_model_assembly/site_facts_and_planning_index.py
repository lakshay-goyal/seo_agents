"""Site-level views of the site model: site.json facts (site_facts) and the index.json planning rows (planning_index).

    site_facts()        site.json: serve mode, hosting, hreflang, duplicates, link health, validation, coverage, model usage
    planning_index()    index.json: one planning row per page plus coverage, for a planner that reads only this file
Called by AssembleStage (site_model_stages/assemble_stage.py).
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone

from seo_agents.codebase_exploration.site_model.site_model_assembly.hosting_detection import detect_hosting
from seo_agents.codebase_exploration.site_model.site_model_assembly.hreflang_matrix import hreflang_matrix
from seo_agents.codebase_exploration.site_model.site_model_assembly.lighthouse_and_link_checks import link_state

SITE_MODEL_SCHEMA_VERSION = 'seo-site-model/1.0'


DETERMINISTIC_KEYS = ('robots_files', 'sitemap_files', 'redirects', 'redirect_rules', 'project_modes', 'route_modes',
                      'deployment_config', 'hosting', 'csr_only', 'initial_html_contains_content', 'large_assets', 'same_as_urls',
                      'social_profiles', 'interpretation')


def site_facts(snapshot, fingerprint, index, manifest_notes, served, probes, deterministic, pages, duplicates, link_health,
               gap_report, validation, limitations, begun):
    from seo_agents.external_service_clients.openrouter_llm.token_usage_tracking import usage_summary
    deterministic = deterministic or {}
    summary = {}
    for name in ('sitemap_robots', 'canonicals_redirects', 'https_security_headers', 'structured_data', 'hreflang_i18n',
                 'performance_web_vitals', 'brand_entity_signals', 'local_business_presence', 'ai_search_readiness', 'mobile_parity',
                 'rendering_strategy', 'code_exploration'):
        result = deterministic.get(name)
        if isinstance(result, dict):
            summary[name] = {'found_signals': result.get('found_signals'), 'gaps': [g.get('id') for g in result.get('gaps', [])],
                             **{k: result[k] for k in DETERMINISTIC_KEYS if k in result}}
            if 'redirect_rules' in result and 'redirects' not in result:
                summary[name]['redirects'] = result['redirect_rules']  # one name for consumers; the agent emits redirect_rules
    depth = [p['links']['click_depth'] for p in pages if p['links']['click_depth'] is not None]
    return {
        'schema': SITE_MODEL_SCHEMA_VERSION, 'framework': fingerprint, 'snapshot_sha256': snapshot['sha256'],
        'generated_at': begun.isoformat(), 'duration_seconds': round((datetime.now(timezone.utc) - begun).total_seconds(), 2),
        'serve': served.describe() if served else {'mode': 'source-only', 'limitations': ['Measurement disabled (pass site_url, render=True or build=True).']},
        'url_manifest': manifest_notes,
        'i18n': {'catalog_keys': len(index['i18n']), 'default_locale': next(iter(sorted({e.get('locale') for v in index['i18n'].values() for e in v if e.get('locale')})), None)},
        'served': probes,
        'canonical_host': (probes.get('canonical_host') or {}).get('value') if probes else None,
        'hosting': detect_hosting(snapshot['files'], probes, deterministic),
        'deterministic_signals': summary,
        'hreflang': hreflang_matrix(pages),
        'duplicates': duplicates,
        'link_health': link_health.get('coverage') if link_health else None,
        'broken_links': sorted({url for url, r in (link_health or {}).get('results', {}).items() if link_state(r) == 'broken'})[:200],
        'blocked_links': sorted({url for url, r in (link_health or {}).get('results', {}).items() if link_state(r) == 'blocked'})[:200],
        'redirected_links': sorted({url for url, r in (link_health or {}).get('results', {}).items()
                                    if link_state(r) == 'ok' and r.get('redirects')})[:200],
        'click_depth': {'max': max(depth) if depth else None, 'pages_deeper_than_3': sum(d > 3 for d in depth)},
        'orphan_candidates': [p['url'] for p in pages if p['links'].get('orphan_candidate')][:200],
        'gap_workers': gap_report,
        'validation': {k: validation[k] for k in ('issue_count', 'issues', 'checks', 'edit_verification') if k in validation},
        'coverage': {'urls_total': len(pages), 'templates_only': sum(p['instance_status'] == 'template' for p in pages),
                     'measured': sum(p['rendering']['method'] == 'measured' for p in pages),
                     'source_only': sum(p['rendering']['method'] != 'measured' for p in pages),
                     'ledger': validation['coverage_ledger'],
                     'element_index': {'elements': len(index['elements']), 'data_strings': len(index['data']),
                                       'files': Counter(v['status'] for v in index['files'].values())}},
        'model_usage': usage_summary(),
        'limitations': sorted(set(limitations)) + index['limitations'],
    }


def planning_index(snapshot, fingerprint, pages, site):
    rows = []
    for page in pages:
        head = page['head']
        issues = sum([head['title']['value'] is None, head['description']['value'] is None,
                      sum(h['level'] == 1 for h in page['headings']) != 1,
                      any(i.get('alt') is None for i in page['images'])])
        rows.append({'id': page['id'], 'url': page['url'], 'file': 'pages/' + page['id'] + '.json', 'template': page['template'],
                     'status': (page.get('http') or {}).get('http_status'), 'title': head['title']['value'],
                     'title_edit': (head['title'].get('edit') or {}).get('kind'),
                     'lcp_ms': (((page.get('performance') or {}).get('mobile') or {}).get('metrics') or {}).get('lcp_ms'),
                     'instance_status': page['instance_status'], 'issues_hint': issues})
    return {'schema': SITE_MODEL_SCHEMA_VERSION, 'repo': {'snapshot_sha256': snapshot['sha256'],
            'framework': {'name': fingerprint['primary'], 'version': fingerprint['version'], 'router': fingerprint['router']}},
            'coverage': {k: site['coverage'][k] for k in ('urls_total', 'templates_only', 'measured', 'source_only')} |
                        {'gaps_open': site['gap_workers']['total'] - site['gap_workers'].get('resolved', 0),
                         'validation_issues': site['validation']['issue_count']},
            'how_to_use': ('Plan from this file; load site.json for site-wide facts and pages/<id>.json for one URL. '
                           'Every value has {value, method, edit, confidence}; edit.kind tells how to change it '
                           '(literal|json|yaml|markdown|i18n|prop|computed|cms|add) and edit.file/line where.'),
            'pages': rows}
