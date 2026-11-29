"""Validate the versioned artifact contract before publishing or analyzing JSON."""

from seo_agents.codebase_exploration.deprecated_llm_category_extractors.legacy_report_file_names import REPORT_FILES

PAGE_FIELDS = {
    'content': {'blocks', 'word_count', 'link_refs', 'media_refs'},
    'page_structure': {'headings', 'landmarks'},
    'internal_links': {'links'},
    'metadata': {'declarations', 'inheritance_note'},
    'media': {'items'},
    'urls': {'depth', 'query_links'},
    'eeat': {'signals', 'trust_links', 'citations', 'interpretation'},
}
PAGE_CONTEXT_FIELDS = {'route_family', 'instance_status', 'locale', 'content_sources'}


def validate_report(category, report):
    if category not in REPORT_FILES:
        raise ValueError('Unknown inventory category: ' + category)
    if not isinstance(report, dict) or report.get('schema_version') != '2.0' or report.get('category') != category:
        raise ValueError('Expected schema 2.0 inventory for ' + category)
    top = {'schema_version', 'category', 'extraction', 'pages'}
    optional_top = {'assets'} if category == 'media' else set()
    if not top <= set(report) or set(report) - top - optional_top:
        raise ValueError('Unexpected top-level fields in ' + category)
    if category == 'media' and 'assets' in report and not isinstance(report['assets'], list):
        raise ValueError('Expected media asset list')
    if not isinstance(report['pages'], list) or not isinstance(report['extraction'], dict):
        raise ValueError('Invalid pages or extraction in ' + category)
    required = {'url', 'template', 'is_dynamic', 'coverage'} | PAGE_FIELDS[category]
    for page in report['pages']:
        optional = PAGE_CONTEXT_FIELDS | ({'sections'} if category == 'content' else set())
        if not isinstance(page, dict) or not required <= set(page) or set(page) - required - optional:
            raise ValueError('Unexpected page fields in ' + category)
        if not isinstance(page['url'], str) or not page['url'].startswith('/'):
            raise ValueError('Expected route URL in ' + category)
        if not isinstance(page['coverage'], dict) or page['coverage'].get('mode') != 'static-source':
            raise ValueError('Expected static-source coverage in ' + category)
        if category == 'content' and 'sections' in page and not isinstance(page['sections'], list):
            raise ValueError('Expected content section list')
        for field in ('route_family', 'locale'):
            if field in page and page[field] is not None and not isinstance(page[field], str):
                raise ValueError('Expected string or null for ' + field)
        if 'instance_status' in page and page['instance_status'] not in {'template', 'concrete', 'unresolved'}:
            raise ValueError('Invalid URL instance status')
        if 'content_sources' in page and not isinstance(page['content_sources'], list):
            raise ValueError('Expected content source relationship list')
        for field in PAGE_FIELDS[category] - {'word_count', 'depth', 'interpretation', 'inheritance_note'}:
            if not isinstance(page[field], list):
                raise ValueError('Expected list for ' + category + '.' + field)
    return report
