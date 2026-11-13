"""Builds the compact, JSON-only working context for one page (the `ctx` dict every check function reads).

build_page_context assembles one dict from the readers next to it: page_field_accessors (page record fields),
exploration_report_lookups (whole-report lookups), canonical_origin, brand_and_site_type_detection,
page_link_records, site_page_status_map, heading_and_section_records, keyword_plan_normalizer, head_tag_recipes and
hosting_platform_detection.

What every page of a run shares (site URLs, brand candidates, site type, the other pages' titles, the head recipe, the
hosting platform, every page's status) is read once per run into SiteContextFacts; PageContextBuilder keeps the last
one and reuses it while it builds the pages of the same reports with the same origin options.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from seo_agents.exploration_report_reader import exploration_report_lookups
from seo_agents.exploration_report_reader import head_tag_recipes
from seo_agents.exploration_report_reader.hosting_platform_detection import detect_hosting_platform
from seo_agents.exploration_report_reader import page_field_accessors
from seo_agents.exploration_report_reader.brand_and_site_type_detection import brand_candidates, profile_urls, site_type_guess
from seo_agents.exploration_report_reader.canonical_origin import canonical_origin, is_nonproduction_origin, is_preview_origin
from seo_agents.exploration_report_reader.heading_and_section_records import heading_records, sections_with_flags
from seo_agents.exploration_report_reader.keyword_plan_normalizer import keyword_research_meta, normalize_keyword_plan
from seo_agents.exploration_report_reader.page_link_records import external_link_rows, page_link_graph_fields, link_records
from seo_agents.exploration_report_reader.site_page_status_map import site_pages
from seo_agents.shared.exploration_contract.exploration_signals import SiteSignalSummary
from seo_agents.shared.exploration_contract.page_field_record import head_field_value


def _meta_row(row):
    """Raw <meta> row; `http_equiv` (exploration key) is also exposed as `http-equiv` (the attribute name)."""
    if row.get('http_equiv') is not None and row.get('http-equiv') is None:
        return {**row, 'http-equiv': row['http_equiv']}
    if row.get('http-equiv') is not None and row.get('http_equiv') is None:
        return {**row, 'http_equiv': row['http-equiv']}
    return row


def _dict_rows(rows):
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


# Site-level exploration facts copied into ctx['site'] (only the keys exploration recorded).
SITE_FACT_KEYS = ('served', 'soft_404', 'robots', 'sitemap', 'canonical_host', 'hosting', 'redirects', 'trailing_slash',
                  'url_manifest', 'hreflang', 'duplicates', 'orphan_candidates', 'click_depth', 'crawl_errors',
                  'redirected_links', 'blocked_links', 'i18n', 'link_health')
# Site-level Web Vitals facts a check may need (the full cross-run history stays in performance_history.json).
WEB_VITALS_SITE_KEYS = ('field_origin', 'field_origin_chosen_by', 'field_history', 'budgets_source', 'previous_run_at')


def framework_fingerprint(reports, site):
    """The detected framework record: from the exploration site facts, else from the repo index."""
    return site.get('framework') if isinstance(site.get('framework'), dict) else \
        ((reports.index.get('repo') or {}).get('framework') or {})


def repository_file_paths(reports):
    """Every repository file path exploration listed (repo context file inventory + site-model manifest)."""
    files = [e.get('path') for e in reports.repo_context.get('file_inventory') or [] if isinstance(e, dict) and e.get('path')]
    files += [f for f in (((reports.exploration or {}).get('manifest') or {}).get('files') or []) if isinstance(f, str)]
    return files


def page_titles_by_id(reports):
    """[(page id, whitespace-collapsed title)] of the index rows that have a title, in index order (a title of only
    whitespace collapses to None and is kept)."""
    return [(row['id'], page_field_accessors.whitespace_collapsed_text_or_none(row.get('title')))
            for row in reports.page_rows() if row.get('title')]


def page_descriptions_by_id(reports):
    """[(page id, description)] of the page records that have one, in record order."""
    return [(pid, d) for pid, p in reports.pages.items() if isinstance(p, dict)
            for d in [page_field_accessors.page_description(p)] if d]


@dataclass(frozen=True)
class SiteContextFacts:
    """What every page context of one run shares, read from the reports once.

    site            exploration site facts merged with the exploration shards
    fingerprint     the detected framework record
    origin          the canonical (production) origin for this run's origin options
    site_urls       internal URLs that exist [{url, title, in_model}]
    brands          brand candidates
    site_type       the exploration site type guess
    site_strings    site URL titles + brand candidates (part of every page's corpus)
    titles          [(page id, collapsed title)] of every index row with a title
    descriptions    [(page id, description)] of every page record with one
    recipe          the framework head recipe
    framework       the framework name
    hosting         the hosting platform (None when unknown)
    site_pages      {path: status row} of every page record
    signal_summary  the SEO signal collectors' summary in the site facts (SiteSignalSummary)
    """

    site: dict
    fingerprint: dict
    origin: object
    site_urls: list
    brands: list
    site_type: str
    site_strings: list
    titles: list
    descriptions: list
    recipe: dict
    framework: object
    hosting: object
    site_pages: dict
    signal_summary: SiteSignalSummary

    @classmethod
    def read(cls, reports, *, origin=None, site_url=None):
        site = exploration_report_lookups.exploration_site(reports)
        fingerprint = framework_fingerprint(reports, site)
        urls = exploration_report_lookups.site_urls(reports)
        brands = brand_candidates(reports)
        return cls(site=site, fingerprint=fingerprint, origin=canonical_origin(reports, site, origin, site_url),
                   site_urls=urls, brands=brands, site_type=site_type_guess(reports, brands[0] if brands else None),
                   site_strings=[u['title'] for u in urls if u.get('title')] + brands,
                   titles=page_titles_by_id(reports), descriptions=page_descriptions_by_id(reports),
                   recipe=head_tag_recipes.head_recipe_with_local_fallback(fingerprint),
                   framework=(fingerprint or {}).get('primary') or (fingerprint or {}).get('name'),
                   hosting=detect_hosting_platform(site, repository_file_paths(reports)), site_pages=site_pages(reports),
                   signal_summary=SiteSignalSummary.from_site(site))

    def other_page_titles(self, page_id):
        """Titles of every other page (pages without a title are skipped)."""
        return [title for pid, title in self.titles if pid != page_id]

    def other_page_descriptions(self, page_id):
        """Descriptions of every other page (pages without one are skipped)."""
        return [d for pid, d in self.descriptions if pid != page_id]


def build_page_context(reports, page_id, *, origin=None, run_date=None, site_url=None, site_facts=None):
    """Everything the on-page checks need for one page: head, links, origin, brand, keyword plan, site facts.
    `site_facts` (SiteContextFacts of the same reports and origin options) is read here when not given."""
    shared = site_facts or SiteContextFacts.read(reports, origin=origin, site_url=site_url)
    page = reports.pages[page_id]
    run_date = run_date or date.today().isoformat()
    url = page.get('url') or page.get('route') or '/'
    head = page.get('head') or {}
    site = shared.site
    route = exploration_report_lookups.route_record(reports, page)
    page_for_scope = {**page, **({'head_scope': route['head_scope']} if route.get('head_scope') else {})}
    fingerprint = shared.fingerprint
    links = link_records(page)
    urls = shared.site_urls
    origin = shared.origin
    brands = shared.brands
    visible = page_field_accessors.visible_strings(page)
    site_strings = shared.site_strings
    other_titles = shared.other_page_titles(page_id)
    other_descriptions = shared.other_page_descriptions(page_id)
    external = external_link_rows(links, origin)
    discovered = page.get('discovered_by') or route.get('discovered_by') or []
    context_pages = [p for p in reports.repo_context.get('pages') or [] if isinstance(p, dict) and p.get('route') == url]
    recipe = shared.recipe
    framework = shared.framework
    host = shared.hosting
    scope = head_tag_recipes.measured_page_head_scope(fingerprint, page_for_scope, site)
    return {
        'page_id': page_id,
        'url': url,
        'origin': origin,
        'absolute_url': (origin + url) if origin else None,
        'template': page.get('template'),
        'run_date': run_date,
        'lang': page_field_accessors.whitespace_collapsed_text_or_none(head_field_value(page, 'lang')) or 'en',
        'is_home': url == '/',
        'framework': framework,
        'fingerprint': {k: (fingerprint or {}).get(k) for k in ('primary', 'family', 'version', 'router', 'renderer')},
        'recipe': recipe,
        'head_scope': scope,
        'framework_hint': f"{framework or 'unknown stack'} ({scope}): {recipe.get('mechanism', '')}"[:300],
        'hosting': host,
        'brand_candidates': brands,
        'site_type': shared.site_type,
        'title': page_field_accessors.page_title(page),
        'description': page_field_accessors.page_description(page),
        'headings': page_field_accessors.heading_texts(page),
        'heading_records': heading_records(page),
        'sections': sections_with_flags(page),
        'copy': page_field_accessors.copy_text(page),
        'main_words': (page.get('content') or {}).get('main_words'),
        'images': page_field_accessors.images(page),
        'assets': exploration_report_lookups.site_assets(reports, page),
        'links': links,
        'external_links': external,
        'profiles': profile_urls(links),
        'site_urls': urls,
        'other_titles': other_titles,
        'other_descriptions': other_descriptions,
        'link_graph': page_link_graph_fields(page),
        'discovered_by': [d for d in discovered if isinstance(d, str)] if isinstance(discovered, list) else [],
        # True for local dev hosts AND platform preview hosts (*.vercel.app, ...): not the production origin, so checks
        # must not write it into canonicals/sitemaps nor judge production headers from it.
        'origin_is_local': is_nonproduction_origin(origin),
        'origin_is_preview': is_preview_origin(origin),
        'site_pages': shared.site_pages,
        'meta_tags': [_meta_row(r) for r in _dict_rows(head.get('meta_tags'))],
        'head_links': _dict_rows(head.get('head_links')),
        'head': head,
        'add_target': head.get('add_target'),
        'json_ld': head.get('json_ld') or [],
        'structured_data': page.get('structured_data') or [],
        'eeat_observed': page.get('eeat') or [],
        'eeat_assessment': page.get('eeat_assessment'),
        'exploration_keywords': {**(page.get('keywords') or {}),
                                 'site_candidates': (reports.repo_context.get('summary') or {}).get('primary_keyword_candidates') or []},
        'rendering': {**(page.get('rendering') or {}), **({'mode': route['render']} if route.get('render') else {})},
        'raw_source': context_pages[0] if context_pages else {},
        'http': page.get('http') or {},
        'mobile_parity': page.get('mobile_parity'),
        'performance': page.get('performance'),
        'runtime_performance': page.get('runtime_performance'),
        'web_vitals_site': {k: v for k, v in (site.get('web_vitals') or {}).items() if k in WEB_VITALS_SITE_KEYS},
        'site': {k: site.get(k) for k in SITE_FACT_KEYS if site.get(k) is not None},
        'site_served': site.get('served') or {},
        'site_gaps': shared.signal_summary.gap_codes_by_collector(),
        'broken_links': site.get('broken_links') or [],
        'corpus': ' \n '.join(visible + site_strings),
        # Researched keywords (keyword_research stage) for this page, or None (on-page then uses model hypotheses).
        'keyword_plan': normalize_keyword_plan(exploration_report_lookups.keyword_plan(reports, page_id, page)),
        'keyword_research': keyword_research_meta(reports),
    }


class PageContextBuilder:
    """Tool: one page context (facts, copy, links, images, brand, site/page type) built from the exploration JSON only.

    The SiteContextFacts of the last reports built are kept and reused for every page of the same reports object and
    origin options, so a run reads the site-wide facts once instead of once per page."""

    def __init__(self):
        self.last_site_facts = None   # (reports, origin, site_url, SiteContextFacts)

    def site_facts(self, reports, *, origin=None, site_url=None):
        """SiteContextFacts of `reports` for these origin options (reused while they stay the same)."""
        last = self.last_site_facts
        if last is None or last[0] is not reports or last[1:3] != (origin, site_url):
            last = (reports, origin, site_url, SiteContextFacts.read(reports, origin=origin, site_url=site_url))
            self.last_site_facts = last
        return last[3]

    def build(self, reports, page_id, *, origin=None, run_date=None, site_url=None):
        return build_page_context(reports, page_id, origin=origin, run_date=run_date, site_url=site_url,
                                  site_facts=self.site_facts(reports, origin=origin, site_url=site_url))
