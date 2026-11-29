"""application_pages(): one composed page inventory per discovered URL, including statically resolved UI states.

Part of the DEPRECATED opt-in path (offline mode='static' of deprecated_llm_category_extractors/).
"""

from pathlib import Path

from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.composed_tree_inventory import project_composed_tree_to_inventory
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.react_source_evaluation_engine import ReactSourceEvaluationEngine
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.react_app_discovery import discover_app


def application_pages(repo):
    repo = Path(repo).resolve()
    discovery = discover_app(repo)
    if not discovery:
        return None
    entry, urls, patterns = discovery
    results = []
    for url in urls:
        engine = ReactSourceEvaluationEngine(repo, url)
        module = engine.module(entry)
        tree = engine.invoke(module.default, [{}], component=True)
        parser = project_composed_tree_to_inventory(tree)
        baseline = {kind: {(x['source_id'], x.get('text'), x.get('src'), x.get('href')) for x in getattr(parser, kind)} for kind in ('blocks', 'headings', 'media', 'links')}
        interactions = list(engine.interactions)
        # Each statically resolved object-valued selection is a separate UI state.
        for index, (component_info, state_name, value) in enumerate(interactions):
            component, props = component_info
            engine.state_overrides = {state_name: value}
            engine.state = f'interaction:{state_name}:{index}'
            variant = project_composed_tree_to_inventory(engine.invoke(component, [props], component=True))
            for kind in baseline:
                for item in getattr(variant, kind):
                    key = (item['source_id'], item.get('text'), item.get('src'), item.get('href'))
                    if key not in baseline[kind]:
                        getattr(parser, kind).append(item)
        # HTML head applies to every SPA route; its empty body is not a page.
        index = repo / 'index.html'
        if index.is_file():
            from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.jsx_page_inventory_parser import JsxPageInventoryParser
            head_parser = JsxPageInventoryParser('index.html')
            head_parser.feed(index.read_text())
            parser.metadata.extend(head_parser.metadata)
        results.append({'url': url, 'template': str(module.default.module.path.relative_to(repo)), 'is_dynamic': False,
                        'parsers': [parser], 'coverage': {'mode': 'static-source', 'complete': False,
                        'limitations': engine.gaps, 'route_patterns': patterns, 'entrypoint': str(entry.relative_to(repo)),
                        'resolved_interaction_states': len(interactions), 'resolved_local_fetches': sorted(set(engine.dependencies)),
                        'note': 'Composed from allowlisted source semantics. CSS visibility, arbitrary runtime/network data and browser behavior remain unverified.'}})
    return results
