"""SourceLens tool: what each page declares in source, resolved per value, with an edit location per value.

Framework-agnostic: it works from the element index (any template language), the
composition graph (layouts, includes, sections, components) and a few metadata
APIs (Next `metadata`, Nuxt `useSeoMeta/useHead`, Remix `meta`, Angular Title/Meta,
front matter, template blocks). Value resolution order for an element's text or
attribute:

1. literal text/attribute                          -> edit.kind = literal
2. template block override (Django/Jinja/Twig/Blade/Hugo/Nunjucks child blocks)
3. component prop passed literally by a parent      -> edit.kind = prop
4. i18n key looked up in the default catalog / gettext literal msgid -> i18n
5. page front matter / site config variable         -> markdown / yaml / toml
6. known CMS/runtime expression (Shopify, WordPress) -> cms (value null)
7. anything else                                    -> computed (value null)

When a rendered lens exists, the `value_attribution` package uses these candidates to explain the
rendered value; without one, these values are the page model (source-only mode).
"""

from __future__ import annotations

from collections import defaultdict

from seo_agents.codebase_exploration.site_model.source_lens.page_value_extraction import extract_page
from seo_agents.codebase_exploration.site_model.source_lens.source_lens_context import SourceLensContext


def extract_source_lens(snapshot, index, fingerprint, pages):
    """Build the shared context, then the source-only model of every page -> ({page id: page model}, context)."""
    ctx = SourceLensContext(snapshot, index, fingerprint)
    ctx.page_templates = {page['template'] for page in pages if page.get('template')}
    ctx.entry_components = defaultdict(set)
    route_entry = {}
    for page in pages:
        if page.get('template') and page.get('entry_component'):
            ctx.entry_components[page['template']].add(page['entry_component'])
            route_entry[(page['template'], page.get('route') or page['url'])] = page['entry_component']
    # Concrete instances (/blog/post-1) inherit the entry component of their route pattern (/blog/:slug).
    pages = [page if page.get('entry_component') or (page.get('template'), page.get('route')) not in route_entry
             else {**page, 'entry_component': route_entry[(page['template'], page['route'])]} for page in pages]
    file_pages = defaultdict(list)
    for page in pages:
        if page.get('template'):
            composition, _ = ctx.composition(page)
            for file in composition:
                file_pages[file].append(page.get('url'))
    ctx.file_pages = dict(file_pages)
    return {page['id']: extract_page(ctx, page) for page in pages}, ctx


class SourceLens:
    """Tool: per-page values and exact edit locations read from source (props, blocks, i18n, front matter, head APIs)."""

    name = 'source_lens'

    def extract(self, snapshot, index, fingerprint, pages):
        return extract_source_lens(snapshot, index, fingerprint, pages)
