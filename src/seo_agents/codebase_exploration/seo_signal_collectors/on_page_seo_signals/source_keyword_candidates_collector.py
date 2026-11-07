"""Keyword candidates (n-grams with file:line sources) from the page inventory and routes."""

from seo_agents.codebase_exploration.seo_signal_collectors.base_seo_signal_collector import BaseSeoSignalCollector
from seo_agents.codebase_exploration.source_code_analysis.page_content.keyword_extraction import KeywordExtractionTool


class SourceKeywordCandidatesCollector(BaseSeoSignalCollector):
    """Collector: Keyword candidates (n-grams with file:line sources) from the page inventory and routes."""

    name = 'keywords'
    seo_category = 'on_page'
    description = 'Keyword candidates (n-grams with file:line sources) from the page inventory and routes.'
    signal_profile = 'keywords'
    requires = ('page_inventory', 'routes')

    def __init__(self, keyword_extraction_tool=None):
        self.keyword_extraction_tool = keyword_extraction_tool or KeywordExtractionTool()

    def run(self, index, results):
        return self.keyword_extraction_tool.extract(results['page_inventory'], results['routes'])
