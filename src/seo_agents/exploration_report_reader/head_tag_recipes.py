"""Where a per-route head/body change goes on each stack, and whether a page owns its <head>.

Prefers the shared framework table in `shared/config/framework_head_tag_recipes.py`; the local table is the fallback so the on-page
stage works on any exploration output (audit §10 "Will it improve SEO on any framework?", §15).
The hosting platform lives in hosting_platform_detection.py, the per-host config locations in hosting_config_locations.py.

    recipe_key(fingerprint)                         LOCAL_RECIPES key (RECIPE_KEY_RULES_IN_PRIORITY_ORDER)
    head_recipe_with_local_fallback(fingerprint)    {stack, mechanism, where, per_route, precondition?, ...}
    matches_shell_file_pattern(path)                is this a shared shell / layout file
    measured_page_head_scope(fingerprint, page, site)   'per-route' | 'layout' | 'shared-shell'
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import re

from seo_agents.shared.config import framework_head_tag_recipes
from seo_agents.shared.exploration_contract.page_field_record import field_edit, head_field
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule

# family/primary -> recipe. `per_route` = the stack can give each route its own head without extra tooling.
LOCAL_RECIPES = {
    'next-app': {'mechanism': 'export const metadata / generateMetadata in app/**/page.tsx; title.template + metadataBase in app/layout.tsx; '
                              'alternates.canonical; opengraph-image.tsx; JSON-LD <script type="application/ld+json"> in the page',
                 'where': 'route page file (app/<route>/page.tsx)', 'per_route': True},
    'next-pages': {'mechanism': 'next/head <Head> in pages/<route>.tsx', 'where': 'route page file', 'per_route': True},
    'nuxt': {'mechanism': 'useSeoMeta()/useHead() in pages/<route>.vue; app.head in nuxt.config for defaults',
             'where': 'route page file', 'per_route': True},
    'sveltekit': {'mechanism': '<svelte:head> in src/routes/<route>/+page.svelte', 'where': 'route +page.svelte', 'per_route': True},
    'remix': {'mechanism': 'export const meta (and links for canonical) in app/routes/<route>.tsx', 'where': 'route module', 'per_route': True},
    'astro': {'mechanism': 'layout <head> props (title/description/canonical from Astro.url) passed by each page',
              'where': 'src/pages/<route>.astro frontmatter -> layout props', 'per_route': True},
    'gatsby': {'mechanism': 'export const Head = () => (...) in the page/template component', 'where': 'page or template component', 'per_route': True},
    'angular': {'mechanism': 'Title and Meta services per route (route data) + Angular SSR/prerender for crawlers',
                'where': 'route component / route config', 'per_route': False},
    'spa': {'mechanism': 'prerender each route (vite-ssg, vite-plugin-prerender, Vike, react-snap) and set the head per route with '
                         'react-helmet-async / @unhead/vue / svelte-head; runtime-only document.title works for Googlebot but not '
                         'for social previews or most AI crawlers',
            'where': 'route page component (after prerendering is enabled)', 'per_route': False},
    'hugo': {'mechanism': 'front matter (title, description) + layouts/partials/head.html reading .Title/.Description/.Permalink',
             'where': 'content/<page>.md front matter', 'per_route': True},
    'jekyll': {'mechanism': 'front matter + jekyll-seo-tag ({% seo %}) in _layouts/default.html', 'where': '<page>.md front matter', 'per_route': True},
    'eleventy': {'mechanism': 'front matter/data cascade + layout <head>', 'where': 'page front matter', 'per_route': True},
    'shopify-theme': {'mechanism': 'page_title / page_description / canonical_url in layout/theme.liquid (meta-tags snippet); '
                                   'per-resource SEO fields in Shopify admin', 'where': 'Shopify admin SEO fields or snippets/meta-tags.liquid',
                      'per_route': True},
    'wordpress-theme': {'mechanism': 'wp_head() + an SEO plugin (Yoast/Rank Math) or add_theme_support("title-tag"); per-post fields in admin',
                        'where': 'WordPress admin (post SEO fields) or header.php', 'per_route': True},
    'django': {'mechanism': '{% block title %}/{% block meta %} in base.html overridden per template', 'where': 'route template', 'per_route': True},
    'flask': {'mechanism': 'Jinja {% block head %} overridden per template', 'where': 'route template', 'per_route': True},
    'laravel': {'mechanism': "@section('title') / @stack('meta') in the Blade view", 'where': 'route Blade view', 'per_route': True},
    'rails': {'mechanism': 'content_for :title / :head in the view, yield in layouts/application', 'where': 'route view', 'per_route': True},
    'express': {'mechanism': 'res.render(view, {title, description}) + layout head', 'where': 'route handler / view', 'per_route': True},
    'static-html': {'mechanism': 'each HTML file owns its <head>', 'where': 'the page HTML file', 'per_route': True},
}
SPA_PRIMARIES = re.compile(r'(?i)(?:react|vue|svelte|preact|solid|lit|vite|cra|create-react-app|angular|ember|qwik)[-_ ]?spa|^spa$|^vite|^cra$')
SHELL_FILES = re.compile(r'(?i)(?:^|/)(?:public/)?index\.html?$|(?:^|/)src/app\.html$|(?:^|/)_document\.[jt]sx?$|(?:^|/)app/layout\.[jt]sx?$|'
                         r'(?:^|/)layouts?/(?:default|base|baseof|app|application|main|theme)\b|(?:^|/)_layouts/|(?:^|/)layout/theme\.liquid$|'
                         r'(?:^|/)header\.php$|(?:^|/)templates/base\.html$|(?:^|/)app\.vue$|(?:^|/)\+layout\.svelte$|(?:^|/)root\.[jt]sx$')


@dataclass(frozen=True)
class StackSignals:
    """The fingerprint fields recipe_key() reads, lowercased once."""

    fingerprint: dict
    primary: str
    family: str
    router: str

    @classmethod
    def read(cls, fingerprint):
        fp = fingerprint or {}
        return cls(fp, str(fp.get('primary') or fp.get('name') or '').lower(), str(fp.get('family') or '').lower(),
                   str(fp.get('router') or '').lower())


def local_recipe_key_for_primary(primary):
    """The first LOCAL_RECIPES key (except 'spa') that `primary` equals or starts with; None when there is none."""
    return next((key for key in LOCAL_RECIPES if key != 'spa' and (primary == key or primary.startswith(key))), None)


@dataclass(frozen=True)
class RecipeKeyRule:
    """One rule: matches(signals) -> truthy when it applies; recipe_key(signals) -> the LOCAL_RECIPES key it names."""

    name: str
    matches: Callable[[StackSignals], object]
    recipe_key: Callable[[StackSignals], str]


RECIPE_KEY_RULES_IN_PRIORITY_ORDER = (
    RecipeKeyRule('next', matches=lambda s: s.primary.startswith('next'),
                  recipe_key=lambda s: 'next-pages' if 'pages' in s.primary or s.router == 'pages' else 'next-app'),
    RecipeKeyRule('local recipe name', matches=lambda s: local_recipe_key_for_primary(s.primary) is not None,
                  recipe_key=lambda s: local_recipe_key_for_primary(s.primary)),
    RecipeKeyRule('wordpress', matches=lambda s: s.primary.startswith('wordpress'), recipe_key=lambda s: 'wordpress-theme'),
    RecipeKeyRule('eleventy', matches=lambda s: s.primary.startswith(('11ty', 'eleventy')), recipe_key=lambda s: 'eleventy'),
    RecipeKeyRule('client-rendered spa', matches=lambda s: SPA_PRIMARIES.search(s.primary) or s.fingerprint.get('renderer') == 'csr',
                  recipe_key=lambda s: 'angular' if 'angular' in s.primary else 'spa'),
    RecipeKeyRule('static html', matches=lambda s: s.family in ('html',) or s.primary in ('static', 'html'),
                  recipe_key=lambda s: 'static-html'),
)


def recipe_key(fingerprint):
    """The LOCAL_RECIPES key for a framework fingerprint: the first matching RECIPE_KEY_RULES_IN_PRIORITY_ORDER rule;
    no match -> the lowercased primary itself, or 'unknown'."""
    signals = StackSignals.read(fingerprint)
    rule = first_matching_rule(RECIPE_KEY_RULES_IN_PRIORITY_ORDER, signals)
    return rule.recipe_key(signals) if rule else signals.primary or 'unknown'


STACK_ALIASES = {'vite-spa': 'spa', 'wordpress': 'wordpress-theme', 'server-template': 'django'}


def head_recipe_with_local_fallback(fingerprint):
    """{stack, mechanism, where, per_route, precondition, title/description/canonical/robots/og/json_ld?}."""
    try:  # shared framework recipes win when they know the stack
        found = framework_head_tag_recipes.framework_head_recipe(fingerprint)
        if isinstance(found, dict) and found.get('recipe') not in (None, 'unknown'):
            recipe = dict(found)
            recipe['stack'] = STACK_ALIASES.get(found['recipe'], found['recipe'])
            recipe.setdefault('where', ', '.join(found.get('files') or []) or 'route template')
            recipe['per_route'] = found.get('scope') != 'shared-shell'
            return recipe
    except Exception:  # noqa: BLE001 - any mismatch falls back to the local table
        pass
    key = recipe_key(fingerprint)
    recipe = dict(LOCAL_RECIPES.get(key) or {'mechanism': 'set the value in the route\'s own template/head', 'where': 'route template',
                                             'per_route': True})
    recipe['stack'] = key
    if key in ('spa', 'angular'):
        recipe['precondition'] = 'prerender each route (vite-ssg / Vike / react-snap / Angular SSR prerender)'
    return recipe


def matches_shell_file_pattern(path):
    """True when the path looks like a shared shell / layout file (SHELL_FILES)."""
    return bool(path and SHELL_FILES.search(str(path)))


def measured_page_head_scope(fingerprint, page=None, site=None):
    """'per-route' | 'layout' | 'shared-shell'. shared-shell = every route is served the same static head (CSR SPA)."""
    page, site = page or {}, site or {}
    explicit = page.get('head_scope') or (site.get('head_scope') if isinstance(site.get('head_scope'), str) else None)
    if explicit:
        return explicit
    rendering = page.get('rendering') or {}
    raw, rendered = rendering.get('raw_html_words'), rendering.get('rendered_words')
    prerendered = raw is not None and bool(rendered) and raw >= 0.5 * rendered
    try:
        found = framework_head_tag_recipes.framework_head_scope(fingerprint)
        if found == 'shared-shell' and prerendered:
            return 'per-route'  # measured: the served HTML already carries the route content
        if found == 'shared-shell':
            return found
    except Exception:  # noqa: BLE001
        pass
    edit = field_edit(head_field(page, 'title'))
    file = (edit or {}).get('file')
    key = recipe_key(fingerprint)
    shared_by = (edit or {}).get('shared_by') or []
    if key in ('spa', 'angular'):
        if not prerendered and (not file or re.search(r'(?i)(?:^|/)index\.html?$', file)):
            return 'shared-shell'
    if len(shared_by) > 1 or (file and matches_shell_file_pattern(file) and key not in ('static-html',)):
        return 'layout'
    return 'per-route'
