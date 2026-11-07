"""CompetitorDiscoveryNode ('competitor_discovery'): outer graph step 3, competitor research for every page.

Per page (pages in parallel, SEO_KEYWORD_CONCURRENCY at a time): seed queries -> toolkit.competitor_urls ->
toolkit.competitor_keywords(url) for the top URLs (REVERSE research) + toolkit.page_queries (Search Console demand).
The most relevant SEO_KEYWORD_COMPETITOR_ENRICH of them are enriched up front so the generator sees their metrics.
The page's Search Console queries are added to PageBrief.existing_queries.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from seo_agents.keyword_research.keyword_domain_models import Source
from seo_agents.keyword_research.keyword_research_nodes.page_candidate_pool import admit, relevance_order
from seo_agents.keyword_research.keyword_text_normalization import host_without_www_or_none, normalize
from seo_agents.keyword_research.page_brief_selector import seed_queries
from seo_agents.shared.errors.error_reporting import attempt
from seo_agents.shared.workflow_support.step_logger import done, log, start


class CompetitorDiscoveryNode:
    """Node: per page, competitor URLs for its seed queries, their ranking keywords (reverse research), GSC queries."""

    name = 'competitor_discovery'

    def __init__(self, workflow):
        """workflow: gives the toolkit and the concurrency / competitor_* settings."""
        self.workflow = workflow

    def discover(self, page, state):
        toolkit, market, own = self.workflow.toolkit, state['market'], state.get('own_domain')
        business = state['business']
        seeds = seed_queries(page) + [s.lower() for s in (business.seed_topics or [])[:2] if s]
        errors, keywords = [], []
        urls = attempt(lambda: [u for u in toolkit.competitor_urls(seeds, market, own_domain=own,
                                                                   limit=self.workflow.competitor_urls)
                                or [] if host_without_www_or_none(u) != own], 'competitor_urls', errors, [])
        for url in urls[:self.workflow.competitor_urls]:
            found = attempt(lambda: toolkit.competitor_keywords(url, market, limit=self.workflow.competitor_keyword_limit)
                            or [], f'competitor_keywords {url}', errors, None)
            if found is None:
                continue
            keywords += [replace(c, page_id=page.page_id, source=Source.COMPETITOR_REVERSE,
                                 competitor_url=c.competitor_url or url) for c in found]
        gsc = attempt(lambda: [replace(c, page_id=page.page_id, source=Source.GSC)
                               for c in toolkit.page_queries(page.absolute_url or page.url, market) or []],
                      'page_queries', errors, [])
        evidence = {}
        ranked = relevance_order(admit(gsc + keywords, page.page_id, set()), page, {})[:self.workflow.competitor_enrich]
        if ranked:
            evidence = attempt(lambda: {normalize(k): v for k, v in (toolkit.enrich([c.keyword for c in ranked], market,
                                                                                    page=page) or {}).items()},
                               'enrich competitor keywords', errors, {})
        return page.page_id, {'urls': urls, 'keywords': keywords, 'gsc': gsc, 'seeds': seeds, 'errors': errors,
                              'evidence': evidence}

    def __call__(self, state):
        begun = start('keyword research: competitor discovery')
        pages = state['pages']
        with ThreadPoolExecutor(max_workers=self.workflow.concurrency) as pool:
            found = dict(pool.map(lambda page: self.discover(page, state), list(pages.values())))
        updated = {}
        for pid, page in pages.items():
            queries = [c.keyword for c in found[pid]['gsc']]
            updated[pid] = replace(page, existing_queries=list(dict.fromkeys(list(page.existing_queries) + queries)))
            log(f"keyword {pid}: {len(found[pid]['urls'])} competitor URLs, {len(found[pid]['keywords'])} reverse keywords, "
                f"{len(queries)} GSC queries" + (f", {len(found[pid]['errors'])} provider errors" if found[pid]['errors'] else ''))
        done('keyword research: competitor discovery', begun)
        return {'competitors': found, 'pages': updated}
