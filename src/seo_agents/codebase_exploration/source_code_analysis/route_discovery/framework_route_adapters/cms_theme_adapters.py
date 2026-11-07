"""Route adapters for CMS themes: Shopify (JSON + Liquid templates), WordPress classic and block themes (template
hierarchy), and Ghost (Handlebars theme templates).

    shopify_routes()    templates/<name>[.<variant>].json|liquid -> Shopify URLs (JSON wins over Liquid)
    WORDPRESS_TEMPLATE_RULES_IN_PRIORITY_ORDER  template file stem -> URL row (exact and prefix stems, in the
                        template-hierarchy priority order; the first matching rule wins, no rule = no row)
    wordpress_routes()  theme roots -> home / blog rows, one row per template stem, index.php fallbacks
    ghost_routes()      top-level *.hbs theme templates -> Ghost URLs
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import posixpath
import re
from pathlib import PurePosixPath

from seo_agents.codebase_exploration.source_code_analysis.route_discovery.framework_route_adapters.route_rows_and_file_routing import route_row_record
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule


SHOPIFY_URLS = {
    'index': '/', 'product': '/products/:handle', 'collection': '/collections/:handle', 'list-collections': '/collections',
    'page': '/pages/:handle', 'blog': '/blogs/:blog', 'article': '/blogs/:blog/:article', 'cart': '/cart',
    'search': '/search', '404': '/404', 'password': '/password',
}


def shopify_routes(files):
    rows = []
    for path in sorted(files):
        match = re.match(r'^(?:(.*)/)?templates/([\w\-]+)(?:\.([\w\-]+))?\.(json|liquid)$', path)
        if not match:
            continue
        name, variant = match.group(2), match.group(3)
        if name not in SHOPIFY_URLS:
            continue
        url = SHOPIFY_URLS[name]
        kind = 'not-found' if name == '404' else 'utility' if name in {'cart', 'password'} else 'page'
        if variant:
            url += '?view=' + variant
            kind = 'alternate-template'
        # JSON template wins over a same-named Liquid template (Shopify's precedence).
        if path.endswith('.liquid') and path[:-7] + '.json' in files:
            continue
        rows.append(route_row_record(url, path, 'shopify-theme', kind=kind))
    return rows


def _one_category_or_tag_row(stem, path):
    kind, _, slug = stem.partition('-')
    return route_row_record(f'/{kind}/{slug}', path, 'wordpress-template-hierarchy', kind='archive')


@dataclass(frozen=True)
class WordPressTemplateRule:
    """One WordPress template-hierarchy case: which template file stems it covers and the URL row it yields.

    matches(stem) -> truthy when the stem is this kind of template; result(stem, path) -> one URL row."""

    name: str
    matches: Callable[[str], object]
    result: Callable[[str, str], dict]


WORDPRESS_TEMPLATE_RULES_IN_PRIORITY_ORDER = (
    WordPressTemplateRule(
        'single post (single / singular)',
        matches=lambda stem: stem in {'single', 'singular'},
        result=lambda stem, path: route_row_record('/:post', path, 'wordpress-template-hierarchy')),
    WordPressTemplateRule(
        'page',
        matches=lambda stem: stem == 'page',
        result=lambda stem, path: route_row_record('/:page', path, 'wordpress-template-hierarchy')),
    WordPressTemplateRule(
        'page-<slug> (not page-templates)',
        matches=lambda stem: stem.startswith('page-') and not stem.startswith('page-templates'),
        result=lambda stem, path: route_row_record('/' + stem[5:], path, 'wordpress-template-hierarchy')),
    WordPressTemplateRule(
        'single-<post type>',
        matches=lambda stem: stem.startswith('single-'),
        result=lambda stem, path: route_row_record('/' + stem[7:] + '/:slug', path, 'wordpress-template-hierarchy')),
    WordPressTemplateRule(
        'archive-<post type>',
        matches=lambda stem: stem.startswith('archive-'),
        result=lambda stem, path: route_row_record('/' + stem[8:], path, 'wordpress-template-hierarchy', kind='archive')),
    WordPressTemplateRule(
        'taxonomy archive (category / tag / author)',
        matches=lambda stem: stem in {'category', 'tag', 'author'},
        result=lambda stem, path: route_row_record(f'/{stem}/:{stem}', path, 'wordpress-template-hierarchy', kind='archive')),
    WordPressTemplateRule(
        'one category or tag (category-<slug> / tag-<slug>)',
        matches=lambda stem: stem.startswith(('category-', 'tag-')),
        result=_one_category_or_tag_row),
    WordPressTemplateRule(
        'archive',
        matches=lambda stem: stem == 'archive',
        result=lambda stem, path: route_row_record('/:archive', path, 'wordpress-template-hierarchy', kind='archive')),
    WordPressTemplateRule(
        'search',
        matches=lambda stem: stem == 'search',
        result=lambda stem, path: route_row_record('/search/:query', path, 'wordpress-template-hierarchy', kind='utility')),
    WordPressTemplateRule(
        'not found (404)',
        matches=lambda stem: stem == '404',
        result=lambda stem, path: route_row_record('/404', path, 'wordpress-template-hierarchy', kind='not-found')),
)


def wordpress_routes(files):
    rows = []
    theme_roots = sorted({posixpath.dirname(p) for p in files if re.search(r'(?:^|/)style\.css$', p)
                          and re.search(r'(?i)Theme Name\s*:', files[p])}) or sorted(
        {posixpath.dirname(p) for p in files if re.search(r'(?:^|/)(?:index\.php|theme\.json)$', p)})
    for theme in theme_roots or ['']:
        prefix = theme + '/' if theme else ''
        names = {PurePosixPath(p).stem: p for p in files if p.startswith(prefix) and posixpath.dirname(p) == theme and p.endswith('.php')}
        names.update({PurePosixPath(p).stem: p for p in files if p.startswith(prefix + 'templates/') and p.endswith('.html')})
        home = names.get('front-page') or names.get('home') or names.get('index')
        if home:
            rows.append(route_row_record('/', home, 'wordpress-template-hierarchy'))
        if names.get('front-page') and names.get('home'):
            rows.append(route_row_record('/blog', names['home'], 'wordpress-template-hierarchy'))
        for stem, path in sorted(names.items()):
            rule = first_matching_rule(WORDPRESS_TEMPLATE_RULES_IN_PRIORITY_ORDER, stem)
            if rule:
                rows.append(rule.result(stem, path))
        if not names.get('single') and not names.get('singular') and names.get('index'):
            rows.append(route_row_record('/:post', names['index'], 'wordpress-template-hierarchy', fallback=True))
        if not names.get('page') and not names.get('singular') and names.get('index'):
            rows.append(route_row_record('/:page', names['index'], 'wordpress-template-hierarchy', fallback=True))
    return rows


def ghost_routes(files):
    mapping = {'index': '/', 'home': '/', 'post': '/:slug', 'page': '/:page', 'tag': '/tag/:slug', 'author': '/author/:slug'}
    rows = []
    for path in sorted(files):
        stem = PurePosixPath(path).stem
        if path.endswith('.hbs') and posixpath.dirname(path) in {'', '.'} and stem in mapping:
            if stem == 'index' and 'home.hbs' in files:
                continue
            rows.append(route_row_record(mapping[stem], path, 'ghost-theme'))
    return rows
