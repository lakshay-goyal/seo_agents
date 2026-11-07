"""AssembleStage (graph node 'assemble'): apply gap answers, finish every page record, compute site facts, write the model.

Helpers in run order: apply_gap_resolutions(), attach_measurements(), crawl_errors(). The gap feedback loop
(expand_suggested_instances) lives in gap_suggested_instances.py.
"""

from __future__ import annotations

from collections import Counter
import os
from pathlib import Path

from seo_agents.codebase_exploration.site_model.site_model_stages.crawl_url_selection import ok_paths
from seo_agents.codebase_exploration.site_model.site_model_stages.gap_suggested_instances import expand_suggested_instances


class AssembleStage:
    """Stage G: apply gap answers, dedup, link health, validation, scope, site facts; write the model."""

    name = 'assemble'

    def __init__(self, gap_resolver, exploration_writer=None):
        """gap_resolver applies the gap answers; exploration_writer writes seo_reports/exploration/ (default:
        ExplorationWriter, imported and created on each use, which keeps the graph import light)."""
        self.gap_resolver = gap_resolver
        self._exploration_writer = exploration_writer

    @property
    def exploration_writer(self):
        """The injected exploration writer, else a new ExplorationWriter."""
        if self._exploration_writer is not None:
            return self._exploration_writer
        from seo_agents.codebase_exploration.exploration_report_writers.exploration_writer import ExplorationWriter
        return ExplorationWriter()

    def __call__(self, state):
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
        counts, unresolved = apply_gap_resolutions(state, by_id, tasks, self.gap_resolver)
        resolutions = state.get('resolutions', [])
        suggested = expand_suggested_instances(model_pages, state.get('pages') or [], config)
        if suggested:
            model_pages = model_pages + suggested
            counts['instances_added'] = len(suggested)
        gap_report = {'total': len(tasks), 'attribution_gaps': len(state.get('gaps', [])),
                      'resolved': sum(r['status'] == 'resolved' for _, r in resolutions), 'applied': counts['applied'],
                      'by_outcome': dict(counts), 'escalated_to_mid': sum(r['tier'] == 'mid' for _, r in resolutions),
                      'status': 'completed' if tasks else ('not-run' if not config['gap_workers'] else 'no-tasks'),
                      'unresolved': unresolved[:50]}
        for page in model_pages:
            page['_simhash'] = simhash(' '.join(b['text'] for b in page['content']['blocks'] if b.get('section') not in LAYOUT_CHROME_TAGS))
        duplicates = near_duplicates(model_pages)
        link_health = state.get('link_health') or {}
        attach_measurements(model_pages, state.get('performance') or {}, link_health)
        validation = validate_model(model_pages, state['snapshot']['files'])
        annotate_scope(model_pages, state['fingerprint'])
        site = site_facts(state['snapshot'], state['fingerprint'], state['index'], state['manifest_notes'], state.get('served'),
                          state.get('probes') or {}, config.get('deterministic'), model_pages, duplicates, link_health,
                          gap_report, validation, state.get('limitations', []), config['begun'])
        site['crawl_errors'] = crawl_errors(state.get('measured', {}), state.get('found', []))
        exploration_dir = (os.getenv('SEO_EXPLORATION_DIR') or Path(config['output_dir']).parent / 'exploration') if config.get('output_dir') else None
        site['web_vitals'] = attach_web_vitals_analysis(model_pages, state.get('web_vitals_site') or {}, site, exploration_dir)
        index_view = planning_index(state['snapshot'], state['fingerprint'], model_pages, site)
        site['timings'] = dict(config.get('_timings') or {})
        model = {'index': index_view, 'site': site, 'pages': {page['id']: page for page in model_pages}}
        if config.get('output_dir'):
            write_model(model, config['output_dir'])
            self.exploration_writer.write(model, exploration_dir, root=config.get('root'), files=state['snapshot']['files'],
                                          deterministic=config.get('deterministic'))
        model['_element_index'] = state['index']  # in memory only: lets codebase_exploration_workflow.py reuse it instead of rebuilding
        return {'model': model}


def apply_gap_resolutions(state, by_id, tasks, gap_resolver):
    """Apply resolved gap answers to their pages in task order; (outcome counts, unresolved tasks)."""
    counts = Counter()
    unresolved = []
    for position, result in sorted(state.get('resolutions', []), key=lambda r: r[0]):
        task = tasks[position]
        counts[task['task'] + ':' + result['status']] += 1
        if result['status'] == 'resolved' and task.get('page_id') in by_id and gap_resolver.apply(task, result, by_id[task['page_id']], state['ctx']):
            counts['applied'] += 1
        elif result['status'] != 'resolved':
            unresolved.append({'task': task['task'], 'page_id': task.get('page_id'), 'field': task.get('field'), 'errors': result['errors'][-2:]})
    return counts, unresolved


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
