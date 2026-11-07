"""ResearchLoopNode ('research_loop'): outer graph step 4, run the compiled page loop for every page in parallel.

Each page starts with a pool of its Search Console + competitor keywords and its up-front evidence, then runs
generate -> expand -> enrich -> judge until should_continue() says finish. SEO_KEYWORD_CONCURRENCY pages run at a
time. A page whose loop raises is recorded as status 'failed' with the error; it never stops the other pages.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import traceback

from seo_agents.keyword_research.keyword_research_nodes.page_candidate_pool import admit
from seo_agents.keyword_research.keyword_research_state import PAGE_LOOP_NODES
from seo_agents.keyword_research.page_brief_selector import seed_queries
from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.workflow_support.step_logger import done, log, start


class ResearchLoopNode:
    """Node: run the compiled page loop for every page (SEO_KEYWORD_CONCURRENCY pages at a time)."""

    name = 'research_loop'

    def __init__(self, workflow):
        """workflow: compiles the page loop (build_page_loop()) and gives the concurrency setting."""
        self.workflow = workflow

    def run_page(self, page, state, loop):
        competitors = (state.get('competitors') or {}).get(page.page_id) or {}
        targets = state['targets']
        seen = set()
        pool = admit(list(competitors.get('gsc') or []) + list(competitors.get('keywords') or []), page.page_id, seen)
        initial = {'page': page, 'business': state['business'], 'market': state['market'], 'targets': targets,
                   'seeds': competitors.get('seeds') or seed_queries(page), 'competitor_keywords': pool, 'iteration': 0,
                   'site_pages': [{'page_id': p.page_id, 'url': p.url, 'title': p.title} for p in state['pages'].values()],
                   'pool': pool, 'seen': seen, 'evidence': dict(competitors.get('evidence') or {}), 'records': [],
                   'fresh_accepts': [], 'batch': [],
                   'errors': list(competitors.get('errors') or [])}
        try:
            final = loop.invoke(initial, {'recursion_limit': targets.max_iterations * (len(PAGE_LOOP_NODES) + 1) + 10})
        except Exception as error:  # noqa: BLE001 - one page must not stop the stage
            log(f'keyword {page.page_id}: page loop failed: {describe_error(error)}')
            return page.page_id, {'records': [], 'iterations': 0, 'stop_reason': 'error', 'status': 'failed',
                                  'competitor_urls': competitors.get('urls') or [],
                                  'error': describe_error(error, 300) + '\n' + traceback.format_exc(limit=3)[-600:]}
        log(f"keyword {page.page_id}: stopped after {final.get('iteration', 0)} iterations ({final.get('stop_reason')})")
        return page.page_id, {'records': final.get('records') or [], 'iterations': final.get('iteration', 0),
                              'stop_reason': final.get('stop_reason'), 'status': 'done',
                              'competitor_urls': competitors.get('urls') or [], 'errors': final.get('errors') or []}

    def __call__(self, state):
        begun = start('keyword research: research loop')
        loop = self.workflow.build_page_loop()
        with ThreadPoolExecutor(max_workers=self.workflow.concurrency) as pool:
            results = dict(pool.map(lambda page: self.run_page(page, state, loop), list(state['pages'].values())))
        done('keyword research: research loop', begun)
        return {'page_results': results}
