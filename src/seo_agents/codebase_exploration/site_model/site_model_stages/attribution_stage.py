"""AttributionStage (graph node 'attribute'): source lens + value attribution per page, site checks, LLM gap tasks.

Rebuilds the URL manifest with every crawled path, attributes each served value to its source location, runs
Web Vitals (Lighthouse / CrUX) / link checks / site probes on the served site, and asks the run's LlmGapResolver for
gap tasks. The tools are imported on use, which keeps importing the graph light.
"""

from __future__ import annotations

from seo_agents.codebase_exploration.site_model.site_model_stages.crawl_url_selection import ok_paths
from seo_agents.shared.workflow_support.step_logger import progress


class AttributionStage:
    """Stage E: source lens + attribution per page, Lighthouse / link checks / site probes, gap tasks.

    Tools: UrlManifestBuilder, SourceLens, ServedValueAttributor (one per run: it needs the run's source-lens context)."""

    def __init__(self, gap_resolver):
        """gap_resolver: the run's LlmGapResolver (builds the gap tasks when gap workers are on)."""
        self.gap_resolver = gap_resolver

    def __call__(self, state):
        from seo_agents.codebase_exploration.live_site_measurement.live_site_probes import probe_site
        from seo_agents.codebase_exploration.site_model.site_model_assembly.attribution_gap_collection import collect_gaps
        from seo_agents.codebase_exploration.site_model.site_model_assembly.lighthouse_and_link_checks import (resolve_field_origin, run_lighthouse,
                                                                                                         run_link_checks, site_field_history)
        from seo_agents.codebase_exploration.site_model.site_model_assembly.link_graph import annotate_inbound_links_and_orphans
        from seo_agents.codebase_exploration.site_model.site_model_assembly.page_assembly import assemble_page, empty_page, merge_measured
        from seo_agents.codebase_exploration.site_model.source_lens.source_lens import SourceLens
        from seo_agents.codebase_exploration.site_model.url_manifest import UrlManifestBuilder
        from seo_agents.codebase_exploration.site_model.value_attribution.served_value_attributor import ServedValueAttributor
        config = state['config']
        pages = state['pages']
        measured = state.get('measured', {})
        if measured:
            crawl = [(path, 'crawl') for path in sorted(ok_paths(measured))]
            pages, notes = UrlManifestBuilder().build(state['snapshot'], state['fingerprint'], routes=state.get('routes'),
                                                      site_url=state.get('base_url'), extra_urls=state.get('extra_urls', []) + crawl,
                                                      learned_rows=state.get('learned', []), own_hosts=set(state.get('own_hosts', [])))
            state = {**state, 'manifest_notes': notes}
        with progress('site graph: source lens + attribution'):
            source_pages, ctx = SourceLens().extract(state['snapshot'], state['index'], state['fingerprint'], [p for p in pages if p['template']])
            attributor = ServedValueAttributor(ctx)
            model_pages = []
            for page in pages:
                source = source_pages.get(page['id']) or empty_page()
                result = measured.get(page['url'])
                values, lens = (merge_measured(page, source, result, attributor.attribute) if result else (source, None))
                model_pages.append(assemble_page(page, values, result, lens, state.get('depth', {}).get(page['url'])))
        base = state.get('base_url')
        performance, link_health, probes, web_vitals_site = {}, {}, {}, {}
        if base and config['lighthouse']:
            field_origin, chosen_by = resolve_field_origin(base, state.get('own_hosts') or ())
            performance = run_lighthouse(base, model_pages, field_origin)
            web_vitals_site = {'field_origin': field_origin, 'field_origin_chosen_by': chosen_by,
                               'field_history': site_field_history(field_origin)}
        if base and config['check_links']:
            link_health = run_link_checks(base, model_pages, measured)
        if base:
            samples = [p['url'] for p in sorted(pages, key=lambda p: (len(p['url']), p['url']))
                       if p['instance_status'] in {'static', 'concrete'} and p['url'] != '/']
            probes = probe_site(base, samples)
        annotate_inbound_links_and_orphans(model_pages)
        gaps = attributor.gaps + collect_gaps(model_pages, state['snapshot']['files'], attributor.gaps)
        tasks = []
        if config['gap_workers']:
            tasks = self.gap_resolver.build_tasks(gaps, model_pages, ctx, state['fingerprint'])
        return {'pages': pages, 'manifest_notes': state['manifest_notes'], 'model_pages': model_pages, 'gaps': gaps, 'ctx': ctx,
                'performance': performance, 'web_vitals_site': web_vitals_site, 'link_health': link_health, 'probes': probes,
                'tasks': tasks}
