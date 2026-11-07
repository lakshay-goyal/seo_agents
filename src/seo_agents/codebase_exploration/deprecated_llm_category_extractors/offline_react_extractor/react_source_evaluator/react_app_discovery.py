"""discover_app(): find the React mount entry and the statically resolvable URLs and route patterns of the app.

app_entry() follows Vite's module script; is_react_entry() refuses non-React mounts (Vue, Svelte, Solid, ...).
Part of the DEPRECATED opt-in path (offline mode='static' of deprecated_llm_category_extractors/).
"""

import json
import re
from pathlib import Path

from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.evaluated_values import UNKNOWN, EvaluatedJsFunction
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.react_source_evaluation_engine import ReactSourceEvaluationEngine
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.tree_sitter_node_access import child_node_by_field_name, node_source_text, walk


def app_entry(repo):
    """Follow Vite's module script instead of mistaking the mount shell for a page."""
    index = repo / 'index.html'
    if index.is_file():
        content = index.read_text(errors='replace')
        script = re.search(r'<script\b[^>]*\bsrc=["\']([^"\']+\.(?:jsx?|tsx?))["\']', content)
        if script:
            path = (repo / script[1].lstrip('/')).resolve()
            if path.is_file() and path.is_relative_to(repo):
                return path
    for name in ('src/App.tsx', 'src/App.jsx', 'App.tsx', 'App.jsx'):
        if (repo / name).is_file():
            return repo / name
    return None


NON_REACT_MOUNT = re.compile(r'''\bcreateApp\s*\(|from\s+['"](?:vue|svelte|solid-js(?:/web)?|preact|lit|@angular/[\w-]+)['"]|new\s+\w+\s*\(\s*\{\s*target\s*:''')
REACT_MOUNT = re.compile(r'''\bcreateRoot\s*\(|\bhydrateRoot\s*\(|\bReactDOM\.(?:render|hydrate)\s*\(|from\s+['"]react-dom(?:/client)?['"]''')


def is_react_entry(repo, entry):
    """Only React mounts are composed statically; anything else returns no discovery instead of raising."""
    try:
        source = entry.read_text(errors='replace')
    except OSError:
        return False
    if NON_REACT_MOUNT.search(source) and not re.search(r'''from\s+['"]react-dom''', source):
        return False
    if REACT_MOUNT.search(source) or entry.suffix in {'.jsx', '.tsx'}:
        return True
    package = repo / 'package.json'
    try:
        manifest = json.loads(package.read_text()) if package.is_file() else {}
    except ValueError:
        manifest = {}
    deps = {**(manifest.get('dependencies') or {}), **(manifest.get('devDependencies') or {})} if isinstance(manifest, dict) else {}
    return 'react-dom' in deps and bool(re.search(r'\bApp\b|\brender\s*\(', source))


def discover_app(repo):
    """(entry file, sorted static URLs, sorted route-prefix patterns) of a React app; None when there is no React mount.

    Steps: find and load the mount entry -> names that hold window.location.pathname -> one pass over every
    loaded module (<Route path>, pathname comparisons, startsWith prefixes, local JSON fetches) -> a second pass
    over the fetches once prefixes are known."""
    repo = Path(repo).resolve()
    entry = app_entry(repo)
    if not entry:
        return None
    if not is_react_entry(repo, entry):
        # Static sites (<script src="js/app.js">) and Vue/Svelte/Solid Vite apps are not React mounts:
        # nothing to compose here, the framework adapters and rendered lenses cover them.
        return None
    engine = ReactSourceEvaluationEngine(repo)
    try:
        main = engine.module(entry)
    except Exception:  # noqa: BLE001 - an unparseable entry is a coverage gap, not a crash
        return None
    if main is None or not isinstance(getattr(main, 'default', None), EvaluatedJsFunction):
        if not (repo / 'index.html').is_file():
            return None
        raise ValueError('Unresolved React mount entry: ' + str(entry.relative_to(repo)) + '; refusing an HTML-shell-only report.')
    urls, patterns = {'/'}, set()
    dispatch_names = pathname_dispatch_names(engine)
    for module in list(engine.modules.values()):
        if module is None:
            continue
        for node in walk(module.root):
            _collect_route_element_path(engine, module, node, urls)
            _collect_pathname_comparison(engine, module, node, dispatch_names, urls)
            if node.type == 'call_expression':
                _collect_call_discoveries(repo, engine, module, node, dispatch_names, urls, patterns)
    # Pattern discovery may follow fetch discovery in syntax order; resolve again.
    if patterns:
        _collect_fetched_links_matching_patterns(repo, engine, urls, patterns)
    return entry, sorted(urls), sorted(patterns)


def pathname_dispatch_names(engine):
    """`window.location.pathname` plus every variable declared from it (`const path = window.location.pathname`)."""
    dispatch_names = {'window.location.pathname'}
    for module in engine.modules.values():
        if module:
            for declaration in walk(module.root):
                if declaration.type == 'variable_declarator' and 'window.location.pathname' in node_source_text(child_node_by_field_name(declaration, 'value')):
                    dispatch_names.add(node_source_text(child_node_by_field_name(declaration, 'name')))
    return dispatch_names


def _collect_route_element_path(engine, module, node, urls):
    """<Route path="/x">: a static path is a URL; anything else is an unresolved_dynamic_router_path gap."""
    if node.type in {'jsx_opening_element', 'jsx_self_closing_element'} and node_source_text(child_node_by_field_name(node, 'name')) == 'Route':
        for attr in node.named_children:
            if attr.type == 'jsx_attribute' and node_source_text(attr.named_children[0]) == 'path' and len(attr.named_children) > 1:
                value = engine.evaluate(attr.named_children[1], module.env, module)
                if isinstance(value, str) and value.startswith('/') and not any(c in value for c in ':*'):
                    urls.add(value)
                else:
                    engine.gap(module.path, attr, 'unresolved_dynamic_router_path')


def _collect_pathname_comparison(engine, module, node, dispatch_names, urls):
    """`pathname === '/about'`: the compared path is a URL."""
    if node.type == 'binary_expression' and node_source_text(child_node_by_field_name(node, 'operator')) in {'===', '=='}:
        left, right = child_node_by_field_name(node, 'left'), child_node_by_field_name(node, 'right')
        if node_source_text(left) in dispatch_names and right.type == 'string':
            value = engine.evaluate(right, module.env, module)
            if isinstance(value, str) and value.startswith('/'):
                urls.add(value)


def _collect_call_discoveries(repo, engine, module, node, dispatch_names, urls, patterns):
    """`pathname.startsWith('/blog/')` adds a pattern; fetch('/data.json') adds its links that match a known pattern."""
    fn = child_node_by_field_name(node, 'function')
    args = child_node_by_field_name(node, 'arguments')
    if fn and fn.type == 'member_expression' and node_source_text(child_node_by_field_name(fn, 'object')) in dispatch_names and node_source_text(child_node_by_field_name(fn, 'property')) == 'startsWith' and args.named_children:
        prefix = engine.evaluate(args.named_children[0], module.env, module)
        if isinstance(prefix, str):
            patterns.add(prefix)
    if node_source_text(fn) == 'fetch' and args and args.named_children:
        value = engine.evaluate(args.named_children[0], module.env, module)
        path = _public_json_file(repo, value)
        if path is not None:
            for link in json_link_values(json.loads(path.read_text())):
                if any(link.startswith(prefix) for prefix in patterns):
                    urls.add(link)


def _collect_fetched_links_matching_patterns(repo, engine, urls, patterns):
    """Second pass: links in every fetched public JSON file that start with a discovered pattern."""
    for module in list(engine.modules.values()):
        if module:
            for node in walk(module.root):
                if node.type == 'call_expression' and node_source_text(child_node_by_field_name(node, 'function')) == 'fetch':
                    args = child_node_by_field_name(node, 'arguments')
                    value = engine.evaluate(args.named_children[0], module.env, module) if args.named_children else UNKNOWN
                    path = _public_json_file(repo, value)
                    if path is not None:
                        for link in re.findall(r'"(?:link|href|url)"\s*:\s*"([^\"]+)"', path.read_text()):
                            if any(link.startswith(prefix) for prefix in patterns):
                                urls.add(link)


def _public_json_file(repo, value):
    """The existing .json file under public/ that a fetched '/path' names, else None."""
    if isinstance(value, str) and value.startswith('/'):
        path = (repo / 'public' / value.lstrip('/')).resolve()
        if path.is_relative_to(repo / 'public') and path.is_file() and path.suffix == '.json':
            return path
    return None


def json_link_values(value):
    """Every string under a `link` / `href` / `url` key of a parsed JSON value, depth-first."""
    if isinstance(value, dict):
        for key, v in value.items():
            if key in {'link', 'href', 'url'} and isinstance(v, str):
                yield v
            yield from json_link_values(v)
    elif isinstance(value, list):
        for v in value:
            yield from json_link_values(v)
