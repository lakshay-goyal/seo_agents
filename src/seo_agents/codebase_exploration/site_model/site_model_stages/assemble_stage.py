"""AssembleStage (graph node 'assemble'): apply gap answers, finish every page record, compute site facts, write the model.

Helpers in run order: attach_measurements(), crawl_errors(). The gap answers are applied by the run's LlmGapResolver;
the gap feedback loop (expand_suggested_instances) lives in gap_suggested_instances.py.
"""

from __future__ import annotations

from pathlib import Path

from seo_agents.codebase_exploration.site_model.site_model_stages.crawl_url_selection import ok_paths
from seo_agents.codebase_exploration.site_model.site_model_stages.gap_suggested_instances import expand_suggested_instances
from seo_agents.shared.exploration_contract.exploration_signals import ExplorationSignals
from seo_agents.utils.config import setting_text


class AssembleStage:
    """Stage G: apply gap answers, dedup, link health, validation, scope, site facts; write the model.

    Writes seo_reports/site_model/ (site_model_writer) and seo_reports/exploration/ (ExplorationWriter, imported on use)."""

    def __init__(self, gap_resolver, timings):
        """gap_resolver: the run's LlmGapResolver (applies the gap answers, reports on them).
        timings: the run's {node name: seconds}, written to site.json as 'timings'."""
        self.gap_resolver = gap_resolver
        self.timings = timings

    def __call__(self, state):
        from seo_agents.codebase_exploration.exploration_report_writers.exploration_writer import ExplorationWriter
        from seo_agents.codebase_exploration.live_site_measurement.html_summarizer import LAYOUT_CHROME_TAGS
        from seo_agents.codebase_exploration.exploration_report_writers.site_model_writer import write_model
        from seo_agents.codebase_exploration.site_model.site_model_assembly.site_facts_and_planning_index import planning_index, site_facts
        from seo_agents.codebase_exploration.site_model.site_model_assembly.edit_scope_annotation import annotate_scope
        from seo_agents.codebase_exploration.site_model.site_model_assembly.near_duplicate_detection import near_duplicates, simhash
        from seo_agents.codebase_exploration.site_model.site_model_assembly.site_model_validation import validate_model
        from seo_agents.codebase_exploration.site_model.site_model_assembly.web_vitals_site_summary import attach_web_vitals_analysis
        config = state['config']
        model_pages = state['model_pages']
        by_id = {page['id']: page for page in model_pages}
        tasks = state.get('tasks') or []
        resolutions = state.get('resolutions', [])
        gap_outcome = self.gap_resolver.apply_resolutions(tasks, resolutions, by_id, state['ctx'])
        suggested = expand_suggested_instances(model_pages, state.get('pages') or [], config)
        if suggested:
            model_pages = model_pages + suggested
            gap_outcome.counts['instances_added'] = len(suggested)
        gap_report = self.gap_resolver.report(tasks, resolutions, gap_outcome, attribution_gaps=len(state.get('gaps', [])),
                                              enabled=config['gap_workers'])
        for page in model_pages:
            page['_simhash'] = simhash(' '.join(b['text'] for b in page['content']['blocks'] if b.get('section') not in LAYOUT_CHROME_TAGS))
        duplicates = near_duplicates(model_pages)
        link_health = state.get('link_health') or {}
        attach_measurements(model_pages, state.get('performance') or {}, link_health)
        validation = validate_model(model_pages, state['snapshot']['files'])
        signals = ExplorationSignals(config.get('exploration_signals'))
        annotate_scope(model_pages, state['fingerprint'])
        site = site_facts(state['snapshot'], state['fingerprint'], state['index'], state['manifest_notes'], state.get('served'),
                          state.get('probes') or {}, signals, model_pages, duplicates, link_health,
                          gap_report, validation, state.get('limitations', []), config['begun'])
        site['crawl_errors'] = crawl_errors(state.get('measured', {}), state.get('found', []))
        exploration_dir = (setting_text('SEO_EXPLORATION_DIR') or Path(config['output_dir']).parent / 'exploration') if config.get('output_dir') else None
        site['web_vitals'] = attach_web_vitals_analysis(model_pages, state.get('web_vitals_site') or {}, site, exploration_dir)
        index_view = planning_index(state['snapshot'], state['fingerprint'], model_pages, site)
        site['timings'] = dict(self.timings)
        model = {'index': index_view, 'site': site, 'pages': {page['id']: page for page in model_pages}}
        if config.get('output_dir'):
            write_model(model, config['output_dir'])
            ExplorationWriter().write(model, exploration_dir, root=config.get('root'), files=state['snapshot']['files'],
                                      exploration_signals=signals)
        return {'model': model}


def attach_measurements(model_pages, performance, link_health):
    """Drop the temporary simhash; merge Lighthouse results and link health into each page."""
    from seo_agents.codebase_exploration.site_model.site_model_assembly.lighthouse_and_link_checks import link_state
    for page in model_pages:
        page.pop('_simhash', None)
        if page['id'] in performance:
            page['performance'] = performance[page['id']]
        for link in page['links']['out']:
            health = link_health.get('results', {}).get(link.get('resolved') or '')
            if health:
                link['status'] = health.get('status')
                link['state'] = link_state(health)
                if link['state'] == 'ok' and health.get('redirects'):
                    link['redirect_chain'] = health['redirect_chain']


def crawl_errors(measured, found):
    """Crawled URLs that did not answer successfully, with the pages that link to them."""
    good = set(ok_paths(measured))
    return [{'url': path, 'status': ((result.get('lenses') or {}).get('raw') or {}).get('status'),
             'http_status': ((result.get('lenses') or {}).get('raw') or {}).get('http_status'),
             'linked_from': sorted({origin for target, origin, _ in found if target == path})[:10]}
            for path, result in sorted(measured.items()) if path not in good][:300]
