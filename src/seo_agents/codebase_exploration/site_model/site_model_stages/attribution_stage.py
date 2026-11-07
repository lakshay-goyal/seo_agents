"""AttributionStage (graph node 'attribute'): source lens + value attribution per page, site checks, LLM gap tasks.

Rebuilds the URL manifest with every crawled path, attributes each served value to its source location, runs
Web Vitals (Lighthouse / CrUX) / link checks / site probes, closes the served site, and asks the shared LlmGapResolver for gap tasks.
"""

from __future__ import annotations

from seo_agents.codebase_exploration.site_model.site_model_stages.crawl_url_selection import ok_paths
from seo_agents.shared.workflow_support.step_logger import progress


class AttributionStage:
    """Stage E: source lens + attribution per page, Lighthouse / link checks / site probes, gap tasks."""

    name = 'attribute'

    def __init__(self, gap_resolver, url_manifest_builder=None, source_lens=None, value_attributor_class=None):
        """gap_resolver builds the LLM gap tasks. url_manifest_builder (default UrlManifestBuilder) and source_lens
        (default SourceLens) are created on each use; value_attributor_class (default ServedValueAttributor) is
        instantiated once per run with that run's source-lens context. Defaults are imported on use (light graph import)."""
        self.gap_resolver = gap_resolver
        self._url_manifest_builder = url_manifest_builder
        self._source_lens = source_lens
        self._value_attributor_class = value_attributor_class

    @property
    def url_manifest_builder(self):
        """The injected URL-manifest builder, else a new UrlManifestBuilder (imported on use: keeps the graph import light)."""
        if self._url_manifest_builder is not None:
            return self._url_manifest_builder
        from seo_agents.codebase_exploration.site_model.url_manifest import UrlManifestBuilder
        return UrlManifestBuilder()

    @property
    def source_lens(self):
        """The injected source lens, else a new SourceLens."""
        if self._source_lens is not None:
            return self._source_lens
        from seo_agents.codebase_exploration.site_model.source_lens.source_lens import SourceLens
        return SourceLens()

    @property
    def value_attributor_class(self):
        """The injected attributor class, else ServedValueAttributor (built per run: it needs the run's context)."""
        if self._value_attributor_class is not None:
            return self._value_attributor_class
        from seo_agents.codebase_exploration.site_model.value_attribution.served_value_attributor import ServedValueAttributor
        return ServedValueAttributor

    def __call__(self, state):
        value_attributor_class = self.value_attributor_class
        from seo_agents.codebase_exploration.live_site_measurement.live_site_probes import probe_site
        from seo_agents.codebase_exploration.site_model.site_model_assembly.attribution_gap_collection import collect_gaps
        from seo_agents.codebase_exploration.site_model.site_model_assembly.lighthouse_and_link_checks import (resolve_field_origin, run_lighthouse,
                                                                                                         run_link_checks, site_field_history)
        from seo_agents.codebase_exploration.site_model.site_model_assembly.link_graph import annotate_inbound_links_and_orphans
        from seo_agents.codebase_exploration.site_model.site_model_assembly.page_assembly import assemble_page, empty_page, merge_measured
        config = state['config']
        pages = state['pages']
        measured = state.get('measured', {})
        if measured:
            crawl = [(path, 'crawl') for path in sorted(ok_paths(measured))]
            pages, notes = self.url_manifest_builder.build(state['snapshot'], state['fingerprint'], routes=state.get('routes'),
                                                           site_url=state.get('base_url'), extra_urls=state.get('extra_urls', []) + crawl,
                                                           learned_rows=state.get('learned', []), own_hosts=set(state.get('own_hosts', [])))
            state = {**state, 'manifest_notes': notes}
        with progress('site graph: source lens + attribution'):
            source_pages, ctx = self.source_lens.extract(state['snapshot'], state['index'], state['fingerprint'], [p for p in pages if p['template']])
            attributor = value_attributor_class(ctx)
            model_pages = []
            for page in pages:
                source = source_pages.get(page['id']) or empty_page()
                result = measured.get(page['url'])
                values, lens = (merge_measured(page, source, result, attributor.attribute) if result else (source, None))
                model_pages.append(assemble_page(page, values, result, lens, state.get('depth', {}).get(page['url'])))
        base = state.get('base_url')
        performance, link_health, probes, web_vitals_site = {}, {}, {}, {}
        try:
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
        finally:
            if state.get('served') is not None:
                state['served'].close()
        annotate_inbound_links_and_orphans(model_pages)
        gaps = attributor.gaps + collect_gaps(model_pages, state['snapshot']['files'], attributor.gaps)
        tasks = []
        if config['gap_workers']:
            tasks = self.gap_resolver.build_tasks(gaps, model_pages, ctx, state['fingerprint'])
        return {'pages': pages, 'manifest_notes': state['manifest_notes'], 'model_pages': model_pages, 'gaps': gaps, 'ctx': ctx,
                'performance': performance, 'web_vitals_site': web_vitals_site, 'link_health': link_health, 'probes': probes,
                'tasks': tasks}
