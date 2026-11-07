"""Exploration JSON (seo_reports/) -> one keyword_domain_models.PageBrief per selectable page, plus the site packet the business
profiler reads. Reuses the shared loader and PageContextBuilder from exploration_report_reader/ so both stages see the same page."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import re

from seo_agents.keyword_research.keyword_domain_models import PageBrief
from seo_agents.keyword_research.keyword_text_normalization import host_without_www_or_none
from seo_agents.exploration_report_reader.brand_and_site_type_detection import TITLE_SPLIT
from seo_agents.exploration_report_reader.page_context_builder import PageContextBuilder
from seo_agents.exploration_report_reader.page_brief_and_facts import page_brief
from seo_agents.exploration_report_reader.exploration_reports_loader import ExplorationReportsLoader
from seo_agents.exploration_report_reader.page_field_accessors import whitespace_collapsed_text_or_none
from seo_agents.exploration_report_reader.page_selection import select_page_ids
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule


@dataclass(frozen=True)
class SitePageTypeRule:
    """One URL-path rule: matches(first path segment lowercased, every path segment) -> truthy for `page_type`."""

    page_type: str
    matches: Callable[[str, list], object]


SITE_PAGE_TYPE_RULES_IN_PRIORITY_ORDER = (
    SitePageTypeRule('article', matches=lambda first, parts: first in {'blog', 'posts', 'post', 'articles', 'article', 'news', 'guides', 'insights'}
                     and len(parts) > 1),
    SitePageTypeRule('listing', matches=lambda first, parts: first in {'blog', 'posts', 'post', 'articles', 'article', 'news', 'guides', 'insights'}),
    SitePageTypeRule('product', matches=lambda first, parts: first in {'product', 'products', 'p', 'item', 'shop'} and len(parts) > 1),
    SitePageTypeRule('category', matches=lambda first, parts: first in {'category', 'categories', 'collections', 'c', 'shop'}),
    SitePageTypeRule('contact', matches=lambda first, parts: first in {'contact', 'contact-us'}),
    SitePageTypeRule('about', matches=lambda first, parts: first in {'about', 'about-us', 'team'}),
    SitePageTypeRule('docs', matches=lambda first, parts: first in {'docs', 'documentation', 'help', 'kb'}),
)


def site_page_type_from_path(url):
    """home | article | listing | product | category | contact | about | docs | other, from the URL path only
    (SITE_PAGE_TYPE_RULES_IN_PRIORITY_ORDER on the first path segment; the first matching rule wins)."""
    path = (url or '/').split('?')[0].rstrip('/') or '/'
    parts = [p for p in path.split('/') if p]
    if path == '/':
        return 'home'
    first = parts[0].lower()
    rule = first_matching_rule(SITE_PAGE_TYPE_RULES_IN_PRIORITY_ORDER, first, parts)
    return rule.page_type if rule else 'other'


def exploration_terms(ctx, limit=12):
    """Exploration keyword hints (top n-grams of the page, then site-wide candidates), as plain strings."""
    data = ctx.get('exploration_keywords') or {}
    out = []
    for item in list(data.get('top_terms') or []) + list(data.get('site_candidates') or []):
        if isinstance(item, dict):
            item = item.get('keyword') or item.get('term') or item.get('text')
        text = whitespace_collapsed_text_or_none(item) if isinstance(item, str) else None
        if text and text.lower() not in {o.lower() for o in out}:
            out.append(text)
    return out[:limit]


def brief_from_context(ctx, *, page_type=None):
    view = page_brief(ctx)
    return PageBrief(page_id=ctx['page_id'], url=ctx['url'], absolute_url=ctx.get('absolute_url'),
                     page_type=page_type or site_page_type_from_path(ctx['url']), title=view['title'], description=view['description'],
                     headings=[h['text'] for h in view['headings'] if h.get('text')], copy=view['copy'],
                     images=view['images'], lang=ctx.get('lang') or 'en', existing_queries=exploration_terms(ctx))


def seed_queries(brief, limit=6):
    """Seed queries for SERP / competitor discovery: title segments, the H1, exploration terms."""
    seeds = []
    for segment in TITLE_SPLIT.split(brief.title or ''):
        seeds.append(segment)
    seeds += brief.headings[:1] + list(brief.existing_queries)
    out = []
    for seed in seeds:
        text = re.sub(r'\s+', ' ', seed or '').strip().lower()
        if len(text) > 2 and text not in out:
            out.append(text)
    return out[:limit]


def site_packet(reports, contexts, briefs, origin):
    """Compact site description for generator.profile_business (exploration JSON only, no locators)."""
    any_ctx = next(iter(contexts.values()), {})
    entity = (reports.exploration or {}).get('entity') or {}
    return {
        'origin': origin, 'domain': host_without_www_or_none(origin),
        'brand_candidates': any_ctx.get('brand_candidates') or [],
        'site_type_guess': any_ctx.get('site_type'),
        'entity': entity if isinstance(entity, dict) else {},
        'site_keyword_candidates': (reports.repo_context.get('summary') or {}).get('primary_keyword_candidates') or [],
        'pages': [{'page_id': b.page_id, 'url': b.url, 'page_type': b.page_type, 'title': b.title,
                   'description': b.description, 'headings': b.headings[:8], 'copy': b.copy[:6]} for b in briefs.values()],
    }


class PageBriefSelector:
    """Tool: seo_reports/ -> (reports, origin, {page_id: PageBrief}, site packet) for the keyword stage."""

    def __init__(self, reports_loader=None, page_context_builder=None):
        """reports_loader: reads seo_reports/ (ExplorationReportsLoader); page_context_builder: one page's context
        from those reports (PageContextBuilder). Both are injectable and default to the exploration_report_reader ones."""
        self.reports_loader = reports_loader or ExplorationReportsLoader()
        self.page_context_builder = page_context_builder or PageContextBuilder()

    def select(self, reports_dir, *, only=None, limit=25, site_url=None):
        loader = self.reports_loader
        reports = loader.load(reports_dir)
        origin = loader.site_origin(reports, site_url)
        only = set(only or [])
        ids = select_page_ids(reports, only, limit)
        builder = self.page_context_builder
        contexts = {pid: builder.build(reports, pid, origin=origin, site_url=site_url) for pid in ids}
        briefs = {pid: brief_from_context(ctx) for pid, ctx in contexts.items()}
        origin = next((c.get('origin') for c in contexts.values() if c.get('origin')), origin)
        return reports, origin, briefs, site_packet(reports, contexts, briefs, origin)
