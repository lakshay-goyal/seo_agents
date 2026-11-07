"""metadata.json and structured_data.json: per-route head FACTs, the stack's head recipe, present / missing JSON-LD."""

from __future__ import annotations

import re

from seo_agents.shared.config.framework_head_tag_recipes import framework_head_recipe
from seo_agents.codebase_exploration.exploration_report_writers.report_schema_validation import EXPLORATION_SCHEMA_VERSION

RECIPES = {
    'next': 'App Router: export const metadata / generateMetadata in the route (title.template in app/layout), '
            'alternates.canonical, opengraph-image.tsx, JSON-LD <script> in the page. Pages Router: next/head.',
    'nuxt': 'useSeoMeta / useHead in the page; app.head in nuxt.config for site defaults.',
    'sveltekit': '<svelte:head> in +page.svelte with data from +page.ts load.',
    'remix': 'export const meta in the route module.',
    'astro': 'Pass title/description props to the layout <head>; canonical from Astro.url.',
    'gatsby': 'export const Head in the page (Gatsby Head API).',
    'angular': 'Title and Meta services in the routed component (plus prerender for crawlers).',
    'react-spa': 'Pre-render routes (vite-ssg/Vike/react-snap), then react-helmet-async per route. index.html head is shared by every route.',
    'vue-spa': 'Pre-render routes (vite-ssg), then @unhead/vue useHead per route. index.html head is shared by every route.',
    'svelte-spa': 'Pre-render routes, then <svelte:head> per route. index.html head is shared by every route.',
    'static-html': 'Edit each HTML file\'s own <head>.',
    'hugo': 'Front matter (title/description) + layouts/partials head partial.',
    'jekyll': 'Front matter + jekyll-seo-tag / _includes/head.html.',
    'eleventy': 'Front matter + base layout <head>.',
    'shopify-theme': 'Shopify admin SEO fields; layout/theme.liquid <head> renders page_title/page_description.',
    'wordpress-theme': 'SEO plugin fields per post/page, or wp_head hook / header.php for theme-wide tags.',
    'wordpress-block-theme': 'SEO plugin fields per post/page, or wp_head hook.',
    'django': '{% block title %} / {% block meta %} in the route template.',
    'laravel': "@section('title') / @push('meta') in the Blade view.",
    'rails': 'content_for :title / provide(:title) in the view; layout reads yield(:title).',
}


class HeadMetadataShardsMixin:
    """ExplorationShardBuilder shards for metadata.json and structured_data.json."""

    def recipe(self):
        """Stack head recipe: the curated RECIPES line, else the shared framework recipe's mechanism."""
        if self.framework in RECIPES:
            return RECIPES[self.framework]
        shared = framework_head_recipe(self.site.get('framework') or {})
        if shared['recipe'] != 'unknown':
            return shared['mechanism']
        return 'Add per-route tags in the page template <head>.'

    def metadata(self):
        routes = {}
        for page in self.pages:
            head = page['head']
            routes[self.rid[page['id']]] = {
                **{key: self.fact(head.get(key)) for key in ('title', 'description', 'canonical', 'robots', 'lang', 'viewport', 'keywords')},
                'og': {k: self.fact(v) for k, v in (head.get('og') or {}).items()},
                'twitter': {k: self.fact(v) for k, v in (head.get('twitter') or {}).items()},
                'hreflang': [{'hreflang': e.get('hreflang'), 'href': e.get('href'), 'edit': self.edit(e.get('edit'))} for e in head.get('hreflang') or []],
                'head_scope': page.get('head_scope'), 'add_target': self.edit(head.get('add_target')), 'recipe': self.recipe()}
        return {'schema': EXPLORATION_SCHEMA_VERSION, 'framework': self.framework, 'routes': routes}

    def structured_data(self):
        routes = {}
        for page in self.pages:
            present = [{'types': item.get('types'), 'valid': item.get('valid'), 'templated': item.get('templated'),
                        'edit': self.edit(item.get('edit'))} for item in page['head'].get('json_ld') or []]
            types = {t for item in present for t in item.get('types') or []}
            recommended = []
            if page['url'] == '/':
                recommended += ['WebSite'] + ([] if types & {'Person', 'Organization', 'LocalBusiness'} else ['Person|Organization'])
            if page['url'].count('/') >= 2:
                recommended.append('BreadcrumbList')
            if re.search(r'/(?:blog|posts?|articles?|news)/[^/]+$', page['url']):
                recommended.append('BlogPosting|Article')
            routes[self.rid[page['id']]] = {'present': present, 'absent_recommended': [t for t in recommended if not set(t.split('|')) & types],
                                            'insert': self.edit(page['head'].get('add_target')), 'head_scope': page.get('head_scope')}
        return {'schema': EXPLORATION_SCHEMA_VERSION, 'routes': routes,
                'rule': 'JSON-LD must mirror visible content; on a shared-shell head it applies to every route.'}
