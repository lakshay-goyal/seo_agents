"""PageContext: one page as every SEO check sees it, and the questions the checks ask about it.

A PageContext joins two things:
    facts            the dict PageContextBuilder built from the exploration JSON (exploration_report_reader/);
                     read like a dict: page['url'], page.get('site_pages'). Read-only.
    earlier_results  the results of the checks that already ran on this page ({check name: check result})

and answers the questions several checks ask, so no check digs through raw dicts for them:

    earlier results   earlier_result(name), earlier_result_data(name), intent(), page_plan(), page_plan_finished(),
                      keyword_placement_measurements() (the 'keyword_plan' CHECK result), fields_changed_by(name),
                      errors_of_failed_checks()
    keywords          keyword_research_plan() (the researched plan from keywords/keyword_map.json, a FACT),
                      researched_plan_with_primary_keyword(), target_keywords(), primary_keyword_intent_first(),
                      primary_keyword_research_first(), researched_primary_and_secondary_keywords()
    identity          brand_name(), brand_and_entity_names(), site_type(), page_type()
    head fields       head_field(name), head_field_value(name), social_tag_fields(group), head_field_change_target(name)
                      (exploration FIELD RECORDS, read through shared/exploration_contract/page_field_record.py)
    exploration signals
                      exploration_gap_codes(collector name) (shared/exploration_contract/exploration_signals.py)
    page facts        response_headers(), reports_site_wide_items(), known_site_paths(),
                      numbers_allowed_without_source(), heading_outline(), own_heading_outline(),
                      skipped_heading_levels_in_own_outline(), primary_h1(),
                      is_internal_link(link), has_internal_nofollow(link), images_with_missing_or_generic_alt()
    where a change goes
                      first_page_specific_edit(heading=False), head_insertion_target(field)

Every check's module-level function starts with `ctx = PageContext.of(ctx, prior)`, so it accepts the plain dict a
test hands it as well as a PageContext.

Two "keyword plans" exist and are kept apart by name: keyword_research_plan() is the researched plan (a fact from step
4); keyword_placement_measurements() is the data of the KeywordPlacementCheck, whose check name is 'keyword_plan'.
The primary keyword is read two ways on purpose (both kept from the checks that use them): head_hygiene asks the
intent check first, the article planner asks the researched plan first.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import re
from urllib.parse import urlsplit

from seo_agents.exploration_report_reader.head_tag_recipes import matches_shell_file_pattern
from seo_agents.exploration_report_reader.page_field_accessors import whitespace_collapsed_text_or_none
from seo_agents.seo_optimization.change_proposals import change_operations
from seo_agents.seo_optimization.content_validation import answer_shape_checks
from seo_agents.seo_optimization.content_validation.content_policy import CONTENT_PAGE_TYPES, CONTENT_SITE_TYPES
from seo_agents.shared.exploration_contract import exploration_signals, page_field_record
from seo_agents.shared.exploration_contract.page_field_record import DATA_OR_TRANSLATION_EDIT_KINDS, EDIT_KIND_TOML
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule
from seo_agents.shared.workflow_support.url_host_names import host_without_www

# Content blocks whose text lives in a data file or catalog, so they are not page-specific (a toml or cms block is).
BLOCK_EDIT_KINDS_OWNED_BY_DATA = DATA_OR_TRANSLATION_EDIT_KINDS - {EDIT_KIND_TOML}

# Where the page's queries came from (`query_source` of the intent check, `source` of target_keywords()).
RESEARCHED = 'keyword-research'
HYPOTHESIS = 'model-hypothesis'


# ---------------------------------------------------------------- page type rules
@dataclass(frozen=True)
class PageTypeRule:
    """One URL rule: matches(page, lowercased url) -> truthy when the page is `page_type`."""

    page_type: str
    matches: Callable[[object, str], object]


PAGE_TYPE_RULES_IN_PRIORITY_ORDER = (
    PageTypeRule('home', matches=lambda page, url: page['is_home']),
    PageTypeRule('article', matches=lambda page, url: re.search(r'/(?:blog|posts?|articles?|news)/[^/]+', url)),
    PageTypeRule('about', matches=lambda page, url: re.search(r'/about', url)),
    PageTypeRule('contact', matches=lambda page, url: re.search(r'/contact', url)),
    PageTypeRule('collection', matches=lambda page, url: re.search(r'/(?:blog|posts|projects|work|bookshelf|shop|products)/?$', url)),
)


# ---------------------------------------------------------------- image alt text quality
@dataclass(frozen=True)
class AltQualityRule:
    """One rule: matches(image record) -> truthy when the image's alt text has `status`."""

    status: str
    matches: Callable[[dict], object]


# Each rule may assume the earlier ones did not match (e.g. 'empty' runs only when the alt exists).
ALT_QUALITY_RULES_IN_PRIORITY_ORDER = (
    AltQualityRule('missing', matches=lambda image: image.get('alt_missing') or image.get('alt') is None),
    AltQualityRule('empty', matches=lambda image: not whitespace_collapsed_text_or_none(image.get('alt'))),
    AltQualityRule('generic', matches=lambda image: (answer_shape_checks.WEAK_ALT.match(whitespace_collapsed_text_or_none(image.get('alt')))
                                                     or len(whitespace_collapsed_text_or_none(image.get('alt'))) < 5)),
    AltQualityRule('composed', matches=lambda image: ((image.get('alt_edit') or {}).get('composed_from')
                                                      or (image.get('alt_edit') or {}).get('kind') == 'computed')),
)


def image_alt_quality_status(image):
    """'missing' | 'empty' | 'generic' | 'composed' | 'literal' for an image record's alt text: the first matching
    ALT_QUALITY_RULES_IN_PRIORITY_ORDER rule; no match -> 'literal'."""
    rule = first_matching_rule(ALT_QUALITY_RULES_IN_PRIORITY_ORDER, image)
    return rule.status if rule else 'literal'


# ---------------------------------------------------------------- headings and links (pure helpers)
def heading_text(record):
    """A heading record's text with whitespace collapsed ('' when it has none)."""
    text = record.get('text')
    return re.sub(r'\s+', ' ', text).strip() if isinstance(text, str) else ''


def skipped_levels(records):
    """[(from, to)] where the outline jumps more than one level down (H2 -> H4)."""
    jumps, previous = [], None
    for record in records:
        level = record['level']
        if previous is not None and level > previous + 1:
            jumps.append((previous, level))
        previous = level
    return jumps


def own_outline(records):
    """Headings that belong to the route's own outline: in main content (in_main None counts as main) and not data-driven."""
    return [h for h in records if h.get('in_main') is not False and not h.get('data_driven')]


def pick_primary_h1(h1s):
    """The H1 to keep: the first visible, non-empty, non-data-driven one inside main content, else the first non-empty,
    else the first."""
    for test in (lambda h: heading_text(h) and h.get('in_main') and h.get('visible') is not False and not h.get('data_driven'),
                 lambda h: heading_text(h), lambda h: True):
        found = next((h for h in h1s if test(h)), None)
        if found is not None:
            return found
    return None


def urlsplit_never_raising(url):
    """urlsplit that never raises: malformed hrefs ('https://[object Object]/x') parse as an empty URL."""
    try:
        return urlsplit(url or '')
    except ValueError:
        return urlsplit('')


def link_rel_tokens(link):
    """The lowercased rel tokens of a link record (rel as a string or a list)."""
    rel = (link or {}).get('rel')
    if isinstance(rel, (list, tuple)):
        rel = ' '.join(str(r) for r in rel if r)
    return [t for t in str(rel or '').lower().split() if t]


# ---------------------------------------------------------------- the page context
class PageContext(Mapping):
    """One page's facts (read like a dict) plus the results of the checks that already ran on it."""

    def __init__(self, facts, earlier_results=None):
        self.facts = facts
        self.earlier_results = earlier_results if earlier_results is not None else {}

    @classmethod
    def of(cls, ctx, prior=None):
        """`ctx` as a PageContext: a PageContext is reused (with `prior` as its earlier results when given), a plain
        facts dict is wrapped."""
        if isinstance(ctx, PageContext):
            if prior is None or prior is ctx.earlier_results:
                return ctx
            return cls(ctx.facts, prior)
        return cls(ctx, prior)

    # ---- read-only mapping over the facts
    def __getitem__(self, key):
        return self.facts[key]

    def __iter__(self):
        return iter(self.facts)

    def __len__(self):
        return len(self.facts)

    def __contains__(self, key):
        return key in self.facts

    def get(self, key, default=None):
        return self.facts.get(key, default)

    def __repr__(self):
        return f'PageContext({self.facts.get("page_id")!r}, earlier checks: {sorted(self.earlier_results)})'

    # ---------------------------------------------------------------- earlier check results
    def earlier_result(self, check_name):
        """The result of an earlier check on this page ({} when it has not run)."""
        return self.earlier_results.get(check_name) or {}

    def earlier_result_data(self, check_name):
        """The `data` of an earlier check's result ({} when missing)."""
        return self.earlier_result(check_name).get('data') or {}

    def intent(self):
        """The search intent check's data: queries, intent, brand, site/page type, entities ({} when missing)."""
        return self.earlier_result_data('intent')

    def page_plan(self):
        """The page plan check's data: planned title, description, H1, outline, sections, FAQ ({} when missing)."""
        return self.earlier_result_data('page_plan')

    def page_plan_finished(self):
        return self.earlier_result('page_plan').get('status') == 'done'

    def keyword_placement_measurements(self):
        """The KeywordPlacementCheck's data (check name 'keyword_plan'): where the keywords appear today, questions
        answered today, stuffing ({} when missing). Not the researched plan: see keyword_research_plan()."""
        return self.earlier_result_data('keyword_plan')

    def fields_changed_by(self, check_name):
        """The `field` of every change an earlier check proposed."""
        return {c.get('field') for c in self.earlier_result(check_name).get('changes') or [] if isinstance(c, dict)}

    def errors_of_failed_checks(self):
        """{check name: errors} for every earlier check that failed on this page."""
        return {name: result.get('errors') for name, result in self.earlier_results.items()
                if (result or {}).get('status') == 'failed'}

    # ---------------------------------------------------------------- keywords
    def keyword_research_plan(self):
        """The researched keyword plan of this page (keyword research, step 4) as PageContextBuilder normalised it;
        {} without keyword research. May lack a primary keyword."""
        return self.facts.get('keyword_plan') or {}

    def researched_plan_with_primary_keyword(self):
        """The researched keyword plan when it has a primary keyword, else None (then model hypotheses are used)."""
        plan = self.facts.get('keyword_plan')
        return plan if plan and plan.get('primary') else None

    def target_keywords(self):
        """Keyword roles the page targets, as the intent check decided them (researched or hypothesis):
        {primary, secondary, questions, conversational, short_tail, content_gaps, source}."""
        intent = self.intent()
        return {'primary': intent.get('primary_query'), 'secondary': list(intent.get('secondary_queries') or []),
                'questions': list(intent.get('user_questions') or []), 'conversational': list(intent.get('conversational') or []),
                'short_tail': list(intent.get('short_tail') or []), 'content_gaps': list(intent.get('content_gaps') or []),
                'source': intent.get('query_source')}

    def primary_keyword_intent_first(self):
        """The intent check's primary query, else the researched plan's primary keyword (head hygiene)."""
        return self.target_keywords().get('primary') or (self.researched_plan_with_primary_keyword() or {}).get('primary')

    def primary_keyword_research_first(self):
        """The researched plan's primary keyword, else the intent check's primary query (article planning)."""
        return self.keyword_research_plan().get('primary') or self.intent().get('primary_query')

    def researched_primary_and_secondary_keywords(self, limit=8):
        """The researched primary + secondary keywords only (never model hypotheses), at most `limit`."""
        plan = self.keyword_research_plan()
        return [k for k in [plan.get('primary')] + list(plan.get('secondary') or []) if k][:limit]

    # ---------------------------------------------------------------- identity
    def brand_name(self):
        """The brand name: the intent check's answer, else the first brand candidate exploration found."""
        return self.intent().get('brand_name') or (self.facts['brand_candidates'] or [None])[0]

    def brand_and_entity_names(self):
        """Brand + entity names: shared words that must not on their own make a heading 'cover' a question."""
        return [self.brand_name() or ''] + list(self.intent().get('entities') or [])

    def site_type(self):
        """personal | business | ecommerce | publisher | docs | other: exploration's guess, refined by the intent check
        when exploration had no answer ('other' / None)."""
        found = self.intent().get('site_type')
        guess = self.facts['site_type']
        return found if found in CONTENT_SITE_TYPES and guess in ('other', None) else (guess or found or 'other')

    def page_type(self):
        """home | article | about | contact | collection | other, or the intent check's own answer when it is one of
        CONTENT_PAGE_TYPES. The URL rules are PAGE_TYPE_RULES_IN_PRIORITY_ORDER; no match -> 'other'."""
        found = self.intent().get('page_type')
        if found in CONTENT_PAGE_TYPES:
            return found
        rule = first_matching_rule(PAGE_TYPE_RULES_IN_PRIORITY_ORDER, self, self.facts['url'].lower())
        return rule.page_type if rule else 'other'

    # ---------------------------------------------------------------- head fields (exploration FIELD RECORDS)
    def head_field(self, name):
        """The FIELD RECORD {value, method, edit, confidence} of one <head> value (title, description, canonical,
        robots, lang, viewport, keywords, og, twitter), or None when exploration recorded none."""
        return page_field_record.head_field(self.facts, name)

    def head_field_value(self, name):
        """The current value of one <head> field, or None."""
        return page_field_record.head_field_value(self.facts, name)

    def social_tag_fields(self, group):
        """{property: FIELD RECORD} of the page's 'og' or 'twitter' tags ({} when there are none)."""
        return page_field_record.social_tag_fields(self.facts, group)

    def head_field_change_target(self, name, *, attr=None):
        """Change target of an existing <head> value: where exploration says it is edited (change_operations.target_of
        of its field record), or None when it has no edit location."""
        return change_operations.target_of(self.head_field(name), attr=attr)

    # ---------------------------------------------------------------- exploration signals
    def exploration_gap_codes(self, collector_name):
        """The gap codes one SEO signal collector reported for the site (ctx['site_gaps']; collector names are the
        *_COLLECTOR constants of shared/exploration_contract/exploration_signals.py), [] when none."""
        return exploration_signals.gap_codes(self.facts.get('site_gaps'), collector_name)

    # ---------------------------------------------------------------- page facts
    def response_headers(self):
        """This page's response headers with lowercased names ({} when the fetch recorded none)."""
        headers = (self.facts.get('http') or {}).get('headers')
        return {str(key).lower(): value for key, value in headers.items()} if isinstance(headers, dict) else {}

    def reports_site_wide_items(self):
        """Does this page report the site-wide items (once per run)? The page LoadReportsNode marked
        `site_items_owner` (the home page when selected, else the first selected page). Without that mark: the home
        page, or the first model URL when '/' is not in the model."""
        if 'site_items_owner' in self.facts:
            return bool(self.facts.get('site_items_owner'))
        if self.facts.get('is_home'):
            return True
        pages = self.facts.get('site_pages') if isinstance(self.facts.get('site_pages'), dict) else {}
        if '/' in pages or not pages:
            return False
        urls = sorted(u for u in pages if isinstance(u, str))
        return bool(urls) and self.facts.get('url') == urls[0]

    def known_site_paths(self):
        """Every known site path: the site URLs plus this page's working (< 400) root-relative link targets."""
        resources = {l['href'] for l in self.facts['links'] if isinstance(l.get('href'), str) and l['href'].startswith('/')
                     and (l.get('status') is None or l['status'] < 400)}
        return {u['url'] for u in self.facts['site_urls']} | resources

    def numbers_allowed_without_source(self):
        """Numbers a generated text may contain without a source: the run year."""
        return {self.facts['run_date'][:4]}

    def heading_outline(self):
        """Heading records in document order with an integer level 1-6."""
        return [h for h in self.facts.get('heading_records') or [] if isinstance(h, dict) and isinstance(h.get('level'), int)
                and 1 <= h['level'] <= 6]

    def own_heading_outline(self):
        """The route's own outline: heading_outline() without chrome and data-driven headings."""
        return own_outline(self.heading_outline())

    def skipped_heading_levels_in_own_outline(self):
        """[(from, to)] level jumps of more than one in the route's own outline (H2 -> H4)."""
        return skipped_levels(self.own_heading_outline())

    def primary_h1(self):
        """The page's primary H1 record (heading_structure keeps it, page_plan rewrites it), or None."""
        return pick_primary_h1([h for h in self.heading_outline() if h['level'] == 1])

    def is_internal_link(self, link):
        """kind internal, or an absolute URL on the site's host (www / non-www and http / https count as the same site)."""
        if not isinstance(link, dict):
            return False
        if link.get('kind') == 'internal':
            return True
        href = link.get('href')
        if link.get('kind') == 'absolute' and isinstance(href, str):
            _, host = self.origin_scheme_and_host()
            try:
                link_host = urlsplit_never_raising(href).hostname if href.startswith(('http://', 'https://', '//')) else None
            except ValueError:  # e.g. 'https://[object Object]/x'
                return False
            return bool(host and link_host and host_without_www(link_host) == host_without_www(host))
        return False

    def has_internal_nofollow(self, link):
        """An internal link with rel=nofollow (it withholds link equity from the site's own page)."""
        return self.is_internal_link(link) and 'nofollow' in link_rel_tokens(link)

    def origin_scheme_and_host(self):
        """(lowercase scheme, lowercase host) of the site origin, (None, None) without one."""
        origin = self.facts.get('origin') if isinstance(self.facts.get('origin'), str) else ''
        parts = urlsplit_never_raising(origin) if origin else None
        return (parts.scheme.lower(), (parts.hostname or '').lower()) if parts and parts.hostname else (None, None)

    def images_with_missing_or_generic_alt(self):
        """Image records with a src whose alt text is missing or generic (image_alt_quality_status)."""
        return [i for i in self.facts['images'] if i.get('src') and image_alt_quality_status(i) in ('missing', 'generic')]

    # ---------------------------------------------------------------- where a change goes
    def first_page_specific_edit(self, *, heading=False):
        """Edit of the first page-specific (non-chrome, non-data-template) heading (heading=True) or content block."""
        if heading:
            for h in self.facts['heading_records']:
                if h['edit'] and h['in_main'] and not h['data_driven']:
                    return h['edit']
        for s in self.facts['sections']:
            for b in s['blocks']:
                if b.get('edit') and (b['edit'].get('kind') not in BLOCK_EDIT_KINDS_OWNED_BY_DATA):
                    return b['edit']
        return None

    def head_insertion_target(self, field):
        """Change target for a new <head> tag: exploration's head insertion point (`add_target`), placed before
        </head>; never a bare `line: 1` placeholder. None when exploration recorded no insertion point."""
        target = change_operations.target_of(self.facts.get('add_target'), kind='add', placement='before </head>')
        if target is not None and target.get('scope') == 'unknown' and target.get('file'):
            target['scope'] = 'shell' if matches_shell_file_pattern(target['file']) else 'page'
        return target
