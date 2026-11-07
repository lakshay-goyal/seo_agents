"""Per-file tag inventory: title/meta, headings, visible text, links, images and media."""

from seo_agents.codebase_exploration.seo_signal_collectors.base_seo_signal_collector import BaseSeoSignalCollector
from seo_agents.codebase_exploration.source_code_analysis.page_content.page_inventory import PageInventoryTool


class PageInventoryCollector(BaseSeoSignalCollector):
    """Collector: Per-file tag inventory: title/meta, headings, visible text, links, images and media."""

    name = 'page_inventory'
    seo_category = 'on_page'
    description = 'Per-file tag inventory: title/meta, headings, visible text, links, images and media.'
    signal_profile = 'content'
    requires = ()

    def __init__(self, page_inventory_tool=None):
        self.page_inventory_tool = page_inventory_tool or PageInventoryTool()

    def run(self, index, results):
        return self.page_inventory_tool.analyze(index)
