"""KeywordToPageMappingNode ('map'): outer graph step 5, the site-wide keyword-to-page map (KeywordToPageAssigner).

The assigner uses the judge's same_intent() to guard against cannibalization, keeps one primary per page and builds
one PageKeywordPlan per page. See keyword_page_assignment/.
"""

from __future__ import annotations

from seo_agents.shared.workflow_support.step_logger import done, start


class KeywordToPageMappingNode:
    """Node: site-wide mapping (KeywordToPageAssigner)."""

    name = 'map'

    def __init__(self, workflow):
        """workflow: gives the (lazily built) judge and its component_factory, which builds the assigner."""
        self.workflow = workflow

    def __call__(self, state):
        begun = start('keyword research: map keywords to pages')
        assigner = self.workflow.component_factory.create_keyword_to_page_assigner(self.workflow.judge)
        mapping = assigner.map(state['pages'], state.get('page_results') or {}, business=state.get('business'),
                               targets=state['targets'])
        done('keyword research: map keywords to pages', begun)
        return {'mapping': mapping}
