"""Source-backed page inventory for the offline React extractor. Never executes untrusted application code.

Literal JSX is inspectable; runtime expressions are recorded as coverage gaps.
This is deliberately not a claim about the rendered DOM or crawlability.
pages() composes each route's files (layouts, _app, the page and its components: parse_file) into
JsxPageInventoryParser results; inventory() turns them into one category report through
CATEGORY_INVENTORY_RULES_IN_PRIORITY_ORDER (category_inventory_fields.py; an unknown category raises).
Helpers, one module each: static_route_discovery.py (routes), jsx_import_resolution.py (imports),
jsx_page_inventory_parser.py (JsxPageInventoryParser), media_item_details.py, media_asset_manifest.py.
"""

import re
from urllib.parse import urljoin, urlsplit

from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.category_inventory_fields import CATEGORY_INVENTORY_RULES_IN_PRIORITY_ORDER
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.jsx_import_resolution import import_map
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.jsx_literal_markup_builder import JsxLiteralMarkupBuilder
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.jsx_page_inventory_parser import JsxPageInventoryParser
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.media_asset_manifest import asset_manifest
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.static_route_discovery import routes
from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.repository_path_resolution import path_relative_to_repo
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule

TAG = re.compile(r"<([A-Za-z][\w.-]*)\b")


def parse_file(repo, path, seen=None):
    seen = set() if seen is None else seen
    if path in seen:
        return [], [{'file': path_relative_to_repo(repo, path), 'reason': 'component_cycle'}]
    seen = seen | {path}
    text = path.read_text(errors='replace')
    # Resolve only literal constants and asset imports; never evaluate JS.
    literals = {m[1]: m[2] for m in re.finditer(r'''\bconst\s+(\w+)\s*=\s*("[^"\n]*"|'[^'\n]*')''', text)}
    for name, target in import_map(repo, path, text).items():
        if target.suffix.lower() in {'.png', '.jpg', '.jpeg', '.gif', '.svg', '.webp', '.avif', '.mp4', '.webm'}:
            literals[name] = repr('/' + path_relative_to_repo(repo, target))
    for name, value in literals.items():
        text = re.sub(r'\{\s*' + re.escape(name) + r'\s*\}', lambda match: '{' + value + '}', text)
    markup, gaps = JsxLiteralMarkupBuilder(text).build()

    parser = JsxPageInventoryParser(path_relative_to_repo(repo, path))
    parser.feed(markup)
    parser.close()
    parsers = [parser]
    unknown = [{'file': path_relative_to_repo(repo, path), **gap} for gap in gaps]
    imports = import_map(repo, path, text)
    for name in dict.fromkeys(TAG.findall(markup)):
        if not name[0].isupper() or name in {'Image', 'Link', 'Head'}:
            continue
        target = imports.get(name)
        if target and target.suffix in {'.tsx', '.jsx', '.ts', '.js'}:
            children, missing = parse_file(repo, target, seen)
            parsers.extend(children)
            unknown.extend(missing)
        else:
            unknown.append({'file': path_relative_to_repo(repo, path), 'component': name, 'reason': 'unresolved_component'})
    # Keep exact metadata literals; never infer metadata from unrelated title fields.
    if re.search(r'export\s+(?:const\s+metadata|(?:async\s+)?function\s+generateMetadata)', text):
        for key in ('title', 'description'):
            match = re.search(r'\b' + key + r'''\s*:\s*(["'])(.*?)\1''', text, re.S)
            if match:
                parser.metadata.append({'file': path_relative_to_repo(repo, path), 'line': text[:match.start()].count('\n') + 1, key: match[2], 'source': 'metadata-export-literal'})
        unknown.append({'file': path_relative_to_repo(repo, path), 'reason': 'metadata_export_requires_runtime_resolution_for_nonliteral_fields'})
    return parsers, unknown


def pages(repo):
    from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.application_pages import application_pages
    composed = application_pages(repo)
    if composed is not None:
        return composed
    result = []
    for route in routes(repo):
        path = repo / route['template']
        roots = []
        # Ancestor App Router layouts and Pages Router shared app wrapper.
        if 'app' in path.relative_to(repo).parts:
            for parent in reversed(path.parents):
                if parent.is_relative_to(repo) and 'app' in parent.relative_to(repo).parts:
                    for ext in ('.tsx', '.jsx', '.ts', '.js'):
                        layout = parent / ('layout' + ext)
                        if layout.is_file():
                            roots.append(layout)
        elif 'pages' in path.relative_to(repo).parts:
            parent = path
            while parent.name != 'pages':
                parent = parent.parent
            roots.extend(p for p in parent.glob('_app.*') if p.suffix in {'.tsx', '.jsx', '.ts', '.js'})
        roots.append(path)
        parsers, gaps = [], []
        for root in roots:
            p, g = parse_file(repo, root)
            parsers.extend(p)
            gaps.extend(g)
        if route['is_dynamic']:
            gaps.append({'file': route['template'], 'reason': 'dynamic_route_instances_not_enumerated'})
        result.append({**route, 'parsers': parsers, 'coverage': {'mode': 'static-source', 'complete': False, 'limitations': gaps, 'note': 'Runtime data, conditions, component props, CSS visibility and rendered order require browser verification.'}})
    return result


def page_identity(page):
    return {key: page[key] for key in ('url', 'template', 'is_dynamic', 'coverage')}


def normalize_link(href, page_url):
    if not href or href.startswith(('mailto:', 'tel:', 'javascript:', 'data:')):
        return {'target_url': href, 'kind': 'action'}
    if href.startswith(('http://', 'https://', '//')):
        return {'target_url': href, 'kind': 'absolute-unclassified'}
    target = urljoin(page_url, href)
    resource = bool(re.search(r'\.(?:pdf|png|jpe?g|gif|svg|webp|avif|mp4|webm|json|md|zip)$', urlsplit(target).path, re.I))
    return {'target_url': target, 'kind': 'resource' if resource else 'internal'}


def inventory(repo, category, *, page_inventory=None):
    """Category-specific JSON contract; observations only, with explicit coverage."""
    output = []
    for page in page_inventory if page_inventory is not None else pages(repo):
        parsers = page['parsers']
        row = page_identity(page)
        blocks = [b for p in parsers for b in p.blocks]
        links = [{**link, **normalize_link(link['href'], page['url'])} for p in parsers for link in p.links]
        rule = first_matching_rule(CATEGORY_INVENTORY_RULES_IN_PRIORITY_ORDER, category)
        if not rule:
            raise ValueError('Unknown report category: ' + category)
        rule.apply(row, repo, page, parsers, blocks, links)
        output.append(row)
    from seo_agents.codebase_exploration.deprecated_llm_category_extractors.report_contracts import validate_report
    report = {'schema_version': '2.0', 'category': category, 'extraction': {'mode': 'static-source', 'route_count': len(output), 'limitations': ['File routes, literal React Router routes and supported pathname dispatch are enumerated; arbitrary routing remains unresolved.', 'No application code is executed; runtime content is unknown.', 'Supported React composition follows source-selected component order; browser layout and visibility are unverified.']}, 'pages': output}
    if category == 'media':
        report['assets'] = asset_manifest(repo, output)
    return validate_report(category, report)
