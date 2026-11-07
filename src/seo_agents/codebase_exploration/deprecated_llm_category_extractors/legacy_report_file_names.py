"""File name of each legacy on-page category report (seo_reports/onpage/<file>), keyed by category.

REPORT_FILES is also the list of valid legacy categories: the LLM category extractors, the offline React extractor,
the report contracts and the pull-request publisher (which writes these files) all read it.
"""

REPORT_FILES = {
    "content": "content.json",
    "page_structure": "page_structure.json",
    "internal_links": "internal_links.json",
    "metadata": "metadata.json",
    "media": "media.json",
    "urls": "urls.json",
    "eeat": "eeat.json",
}
