"""ExplorationShardBuilder: one site model in, every seo_reports/exploration/ shard out (exploration_writer.py writes them).

    build_exploration()        the shards, the evidence snippets and the builder, every shard compacted (compact_shard)
    ExplorationShardBuilder    build_all() runs the shard methods in a fixed order; they share the route ids (rid), the
                               measured host and the evidence snippets, and the FACT / EDIT shapes (fact(), edit():
                               the field-record -> shard translation of shared/exploration_contract/page_field_record.py)

Shards, in build order:
    images.json, links.json         deduplicated images and links with used_on[] route ids (also: ids per page)
    routes.json                     one row per route
    metadata.json                   per-route head FACTs + the stack's head recipe (RECIPES)
    structured_data.json            present JSON-LD, recommended-but-absent types, insertion target
    performance.json                Web Vitals per route and site-wide; performance_history.json: the cross-run history
    keywords.json, entity.json      top terms per route; Person/Organization candidates
    site.json                       served facts, redirects, hosting, deployment config
    pages/<route_id>.json           one per route: head FACTs, headings, outline, link_ids, image_ids
    summary.json                    ranked issues within SUMMARY_TOKEN_BUDGET
"""

from __future__ import annotations

from collections import Counter
import re
from urllib.parse import urlsplit

from seo_agents.codebase_exploration.exploration_report_writers.exploration_shards.edit_evidence_snippets import EditEvidenceSnippets
from seo_agents.codebase_exploration.exploration_report_writers.exploration_shards.shard_json_formatting import (
    compact_or_indented_json, drop_empty_values_and_zero_counts, estimated_token_count, route_id, short_content_hash,
    strip_repository_root_paths)
from seo_agents.codebase_exploration.exploration_report_writers.report_schema_validation import EXPLORATION_SCHEMA_VERSION
from seo_agents.codebase_exploration.live_site_measurement.html_summarizer import LAYOUT_CHROME_TAGS
from seo_agents.codebase_exploration.site_model.issue_ranking import build_issues
from seo_agents.codebase_exploration.source_code_analysis.page_content.href_kind_rules import HrefKindRule, href_kind, is_contact_href, is_fragment_href
from seo_agents.shared.config.framework_head_tag_recipes import framework_head_recipe
from seo_agents.shared.exploration_contract.exploration_signals import ExplorationSignals, SiteSignalSummary
from seo_agents.shared.exploration_contract.page_field_record import (EDIT_KIND_COMPUTED, EDIT_KIND_PROP, field_edit, field_value,
                                                                       head_field_value, shard_edit_reference, shard_fact,
                                                                       shard_method, social_tag_fields)

# Top-level lists readers index into: kept (as [] / {}) when compaction would drop them for being empty.
KEYS_KEPT_WHEN_EMPTY = ('issues', 'routes', 'images', 'links')

SUMMARY_TOKEN_BUDGET = 4000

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


# links.json kind of a measured link (href stripped), first matching rule wins; the shared fragment / contact tests
# come from href_kind_rules.py. No match -> own-host check in link_kind().
LINK_KIND_RULES_IN_PRIORITY_ORDER = (
    HrefKindRule('js-only', matches=lambda href, link: href in {'', '#'} or href.startswith('javascript:')),
    HrefKindRule('anchor', matches=lambda href, link: is_fragment_href(href)),
    HrefKindRule('contact', matches=lambda href, link: is_contact_href(href)),
    HrefKindRule('internal', matches=lambda href, link: link.get('kind') == 'internal'),
)


SOCIAL_PROFILE_URL_SHAPE = re.compile(r'^https?://(?:www\.)?(?:linkedin\.com/(?:in|company)/|github\.com/[^/]+/?$|(?:twitter|x)\.com/(?!intent|share)[^/]+/?$|'
                    r'instagram\.com/[^/]+/?$|facebook\.com/(?!sharer)[^/]+/?$|youtube\.com/(?:@|c/|channel/)|medium\.com/@|'
                    r'dev\.to/[^/]+/?$|mastodon\.[^/]+/@|bsky\.app/profile/|threads\.net/@|dribbble\.com/[^/]+/?$|behance\.net/[^/]+/?$)', re.I)


KEYWORD_SHARD_STOPWORDS = set('the and for with your you are from that this our has have was were will can not all but get more about into out '
                              'its it’s i’m i am me my we us they them their there here what when where which who how also just than then so '
                              'les des une pour dans avec sur der die das und mit für von'.split())


def build_exploration(model, *, files=None, exploration_signals=None, roots=()):
    """Return ({relative path: object}, {ev_id: object}, builder) for the sharded layout; every shard and evidence
    record is compacted and scrubbed of the checkout paths in `roots`."""
    builder = ExplorationShardBuilder(model, files=files, exploration_signals=exploration_signals)
    shards = {name: compact_shard(shard, roots) for name, shard in builder.build_all().items()}
    evidence = {ev: drop_empty_values_and_zero_counts(strip_repository_root_paths(record, roots))
                for ev, record in builder.evidence.records.items()}
    return shards, evidence, builder


def compact_shard(shard, roots):
    """The shard with checkout paths stripped and None / '' / [] / {} / zero counts dropped; a KEYS_KEPT_WHEN_EMPTY
    key the shard had is put back, empty, at the end."""
    compacted = drop_empty_values_and_zero_counts(strip_repository_root_paths(shard, roots))
    for key in KEYS_KEPT_WHEN_EMPTY:
        if key in shard and key not in compacted:
            compacted[key] = [] if isinstance(shard[key], list) else {}
    return compacted


class ExplorationShardBuilder:
    """Builds every exploration shard (routes, pages, images, links, metadata, ...) from one site model.

    exploration_signals   the run's ExplorationSignals (sameAs URLs, large assets); site.json's summary of them is
                          read through SiteSignalSummary"""

    def __init__(self, model, files=None, exploration_signals=None):
        self.model = model
        self.site = model['site']
        self.pages = [p for p in model['pages'].values()]
        self.rid = {p['id']: route_id(p) for p in self.pages}
        self.evidence = EditEvidenceSnippets(files)
        self.signals = exploration_signals or ExplorationSignals()
        self.signal_summary = SiteSignalSummary.from_site(self.site)
        canonical = (self.site.get('served') or {}).get('canonical_host') or {}
        self.host = canonical.get('host') or urlsplit((self.site.get('serve') or {}).get('base_url') or '').hostname or 'site'
        fp = self.site.get('framework') or {}
        self.framework = fp.get('primary')

    def edit(self, edit, alternatives=None):
        """An edit reference in the shard form (shard_edit_reference) plus the route ids that share it and the id of
        its evidence snippet; None for an edit without a kind."""
        out = shard_edit_reference(edit)
        if out is None:
            return None
        shared = [self.rid[p] for p in edit.get('shared_by') or [] if p in self.rid]
        if len(shared) > 1:
            out['shared_by'] = sorted(shared)
        ev = self.evidence.add(edit, alternatives)
        if ev:
            out['evidence'] = ev
        return out

    def method(self, method):
        """A field method in the shard form (rendered@<host>, raw@<host>, llm, source, none)."""
        return shard_method(method, self.host)

    def fact(self, field, value_key='value'):
        """A field record as a shard FACT {value, method, conf, edit}, or None when it has no value."""
        return shard_fact(field, self.host, self.edit, value_key)

    def build_all(self):
        """{relative path: shard}: images and links first (the page shards cite their ids), then routes, the site-wide
        shards, pages/<route_id> and summary. The call order also decides which EDITs still get an evidence snippet
        once EditEvidenceSnippets reaches its cap."""
        images, image_ids_by_page = self.images()
        links, link_ids_by_page = self.links()
        shards = {'routes.json': self.routes(), 'images.json': images, 'links.json': links,
                  'metadata.json': self.metadata(),
                  'structured_data.json': self.structured_data(),
                  'performance.json': self.performance(),
                  'performance_history.json': self.performance_history(),
                  'keywords.json': self.keywords(),
                  'entity.json': self.entity(),
                  'site.json': self.site_shard()}
        for page in self.pages:
            shards[f"pages/{self.rid[page['id']]}.json"] = self.page(page, link_ids_by_page[page['id']],
                                                                       image_ids_by_page[page['id']])
        shards['summary.json'] = self.summary(build_issues(self.model, self.rid, hosting=self.site.get('hosting')))
        return shards

    # ------------------------------------------------------------ images.json, links.json
    def images(self):
        by_key = {}
        page_ids = {}
        for page in self.pages:
            ids = []
            for image in page['images']:
                key = image.get('src') or (image.get('edit') or {}).get('file', '') + str((image.get('edit') or {}).get('line'))
                img = 'img_' + short_content_hash(key)
                ids.append(img)
                record = by_key.get(img)
                if record is None:
                    alt = image.get('alt')
                    alt_edit = image.get('alt_edit') or {}
                    alt_status = ('missing' if alt is None else 'empty' if alt == '' else
                                  'expression' if alt_edit.get('kind') in {EDIT_KIND_COMPUTED, EDIT_KIND_PROP} or image.get('alt_expression') else 'literal')
                    natural, rendered = image.get('natural') or [], image.get('rendered') or []
                    overserve = None
                    if natural and rendered and natural[0] and rendered[0]:
                        ratio = natural[0] / max(1, rendered[0])
                        overserve = {'1x': round(ratio, 2), '2x': round(ratio / 2, 2)}
                    record = {'img_id': img, 'src': image.get('src'), 'asset_file': image.get('asset_file'),
                              'bytes': image.get('transfer_bytes') or image.get('size_bytes'), 'natural': natural or image.get('intrinsic'),
                              'rendered': rendered, 'dpr_overserve': overserve, 'format': image.get('format'),
                              'loading': image.get('loading'), 'fetchpriority': image.get('fetchpriority'),
                              'dimensions_set': bool(image.get('width') and image.get('height')), 'srcset': image.get('srcset'),
                              'above_fold': image.get('above_fold'), 'alt': alt, 'alt_status': alt_status,
                              'alt_edit': self.edit(image.get('alt_edit')), 'src_edit': self.edit(image.get('edit')),
                              'section': image.get('section'), 'used_on': []}
                    by_key[img] = record
                if self.rid[page['id']] not in record['used_on']:
                    record['used_on'].append(self.rid[page['id']])
            page_ids[page['id']] = list(dict.fromkeys(ids))
        # LCP candidate: first above-the-fold image of a route (lazy-loading it delays LCP).
        for page in self.pages:
            first = next((i for i in page['images'] if i.get('above_fold')), None)
            record = by_key.get('img_' + short_content_hash(first.get('src') or '')) if first is not None and first.get('src') else None
            if record is not None:
                record.setdefault('lcp_candidate_on', []).append(self.rid[page['id']])
        return {'schema': EXPLORATION_SCHEMA_VERSION, 'images': list(by_key.values())}, page_ids

    def link_kind(self, link):
        """js-only | anchor | contact | internal | external for links.json (LINK_KIND_RULES_IN_PRIORITY_ORDER on the
        stripped href; no match -> internal when the resolved host is the site's own host, else external)."""
        href = str(link.get('href') or '').strip()
        kind = href_kind(LINK_KIND_RULES_IN_PRIORITY_ORDER, href, link)
        if kind is not None:
            return kind
        host = (urlsplit(link.get('resolved') or href).hostname or '').lower()
        own = {self.host, ((self.site.get('served') or {}).get('canonical_host') or {}).get('requested', '').split('://')[-1]}
        if not host or host in own or host.removeprefix('www.') in {o.removeprefix('www.') for o in own if o}:
            return 'internal'
        return 'external'

    def links(self):
        by_key, page_ids = {}, {}
        for page in self.pages:
            ids = []
            for link in page['links']['out']:
                edit = link.get('edit') or {}
                key = f"{link.get('href')}|{link.get('anchor')}|{edit.get('file')}:{edit.get('line')}"
                lid = 'lnk_' + short_content_hash(key)
                ids.append(lid)
                record = by_key.get(lid)
                if record is None:
                    record = {'link_id': lid, 'href': link.get('href'), 'resolved': link.get('resolved') if link.get('resolved') != link.get('href') else None,
                              'anchor': link.get('anchor'), 'kind': self.link_kind(link), 'rel': link.get('rel'), 'target': link.get('target'),
                              'status': link.get('status'), 'state': link.get('state'), 'redirect_chain': link.get('redirect_chain'), 'section': link.get('section'),
                              'in_main': link.get('in_main'), 'in_chrome': link.get('in_chrome'), 'href_edit': self.edit(edit), 'anchor_edit': self.edit(link.get('anchor_edit')),
                              'used_on': []}
                    by_key[lid] = record
                if self.rid[page['id']] not in record['used_on']:
                    record['used_on'].append(self.rid[page['id']])
            page_ids[page['id']] = list(dict.fromkeys(ids))
        return {'schema': EXPLORATION_SCHEMA_VERSION, 'links': list(by_key.values())}, page_ids

    # ------------------------------------------------------------ routes.json, pages/<route_id>.json
    def routes(self):
        modes = self.signal_summary.route_render_modes()
        renderer = (self.site.get('framework') or {}).get('renderer')
        rows = []
        for page in sorted(self.pages, key=lambda p: p['url']):
            rendering = page.get('rendering') or {}
            route_modes = [m.lower() for m in modes.get(page.get('route'), [])]
            render = ('csr' if rendering.get('js_dependent') else next((m for m in ('ssg', 'isr', 'ssr', 'csr') if m in route_modes), None)
                      or {'csr': 'csr', 'ssr': 'ssr', 'ssg': 'ssg', 'static': 'static', 'hybrid': 'hybrid'}.get(renderer or '', 'unknown'))
            rows.append({'route_id': self.rid[page['id']], 'url': page['url'], 'route': page.get('route') if page.get('route') != page['url'] else None,
                         'template': page.get('template'), 'kind': page.get('kind'), 'instance_status': page.get('instance_status'),
                         'discovered_by': page.get('discovered_by'), 'render': render, 'head_scope': page.get('head_scope'),
                         'lens': page.get('lens'), 'http_status': (page.get('http') or {}).get('http_status'),
                         'click_depth': page['links'].get('click_depth'), 'in_count': page['links'].get('in_count'),
                         'orphan': page['links'].get('orphan_candidate') or None, 'file': 'pages/' + self.rid[page['id']] + '.json'})
        return {'schema': EXPLORATION_SCHEMA_VERSION, 'routes': rows}

    def page(self, page, link_ids, image_ids):
        head = page['head']
        facts, absent = {}, []
        for key in ('title', 'description', 'canonical', 'robots', 'lang', 'viewport'):
            fact = self.fact(head.get(key))
            if fact:
                facts[key] = fact
            else:
                absent.append(key)
        outline = []
        for block in (page['content'].get('blocks') or [])[:80]:
            if block.get('tag', '').startswith('h') and block.get('tag')[1:].isdigit():
                continue
            outline.append({'tag': block.get('tag'), 'text': (block.get('text') or '')[:200], 'section': block.get('section'),
                            'edit': self.edit(block.get('edit'))})
        rendering = page.get('rendering') or {}
        return {'schema': EXPLORATION_SCHEMA_VERSION, 'route_id': self.rid[page['id']], 'url': page['url'], 'template': page.get('template'),
                'composition': page.get('composition'), 'head_scope': page.get('head_scope'), 'head': facts, 'absent': absent,
                'h1_count': sum(h.get('level') == 1 for h in page['headings']),
                'word_count': rendering.get('rendered_words') or page['content'].get('main_words'),
                'raw_html_words': rendering.get('raw_html_words'),
                'headings': [{'level': h_['level'], 'text': h_.get('text'), 'method': self.method(h_.get('method')),
                              'edit': self.edit(h_.get('edit'), h_.get('candidates')), 'grounding': h_.get('grounding')}
                             for h_ in page['headings']],
                'outline': outline, 'link_ids': link_ids, 'image_ids': image_ids,
                'rendering': {k: rendering.get(k) for k in ('method', 'js_dependent', 'title_requires_js', 'links_only_after_js')},
                'http': {k: (page.get('http') or {}).get(k) for k in ('http_status', 'final_url')},
                'eeat': {s['signal']: s['status'] for s in page.get('eeat') or []},
                'landmarks': page.get('landmarks'), 'eeat_assessment': page.get('eeat_assessment'), 'mobile_parity': page.get('mobile_parity'),
                'content_source': page.get('content_source'), 'limitations': page.get('limitations')}

    # ------------------------------------------------------------ metadata.json, structured_data.json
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

    # ------------------------------------------------------------ keywords.json, entity.json
    def keywords(self):
        routes = {}
        for page in self.pages:
            parts = [head_field_value(page, 'title') or '', head_field_value(page, 'description') or '']
            parts += [h_.get('text') or '' for h_ in page['headings']]
            parts += [b.get('text') or '' for b in page['content'].get('blocks') or [] if b.get('section') not in LAYOUT_CHROME_TAGS]
            words = [w for w in re.findall(r"[^\W\d_][\w'’-]{2,}", ' '.join(parts).casefold()) if w not in KEYWORD_SHARD_STOPWORDS]
            grams = Counter(words) + Counter(' '.join(pair) for pair in zip(words, words[1:]))
            routes[self.rid[page['id']]] = [{'term': t, 'n': n} for t, n in grams.most_common(20) if n > 1 or len(grams) < 40][:20]
        return {'schema': EXPLORATION_SCHEMA_VERSION, 'routes': routes, 'method': 'lexical uni/bi-grams over title, description, headings and non-chrome copy'}

    def entity(self):
        names, roles, same_as, emails, logos, og_images = Counter(), Counter(), {}, {}, {}, {}
        for page in self.pages:
            head = page['head']
            for item in head.get('json_ld') or []:
                value = item.get('value') if isinstance(item.get('value'), dict) else {}
                if set(item.get('types') or []) & {'Person', 'Organization', 'LocalBusiness'} and value.get('name'):
                    names[value['name']] += 5
                    if value.get('jobTitle'):
                        roles[value['jobTitle']] += 5
                    for url in value.get('sameAs') or []:
                        same_as.setdefault(url, {'url': url, 'source': 'json-ld'})
            title = head_field_value(page, 'title') or ''
            segments = [s.strip() for s in re.split(r'\s+[|\-–—·:]\s+', title) if s.strip()]
            if len(segments) > 1:
                names[segments[0]] += 1
                roles[segments[-1]] += 1
            og = social_tag_fields(page, 'og')
            site_name = field_value(og.get('site_name'))
            if site_name:
                names[site_name] += 3
            image = field_value(og.get('image'))
            if image:
                og_images.setdefault(image, {'src': image, 'source': 'og:image', 'edit': self.edit(field_edit(og.get('image')))})
            for link in page['links']['out']:
                href = str(link.get('href') or '')
                if href.startswith('mailto:'):
                    emails.setdefault(href[7:].split('?')[0], {'email': href[7:].split('?')[0], 'edit': self.edit(link.get('edit'))})
                elif SOCIAL_PROFILE_URL_SHAPE.search(href):
                    same_as.setdefault(href.rstrip('/'), {'url': href.rstrip('/'), 'source': 'link', 'anchor': link.get('anchor'),
                                                          'edit': self.edit(link.get('edit'))})
            for image in page['images']:
                src = str(image.get('src') or '')
                if re.search(r'logo|brand|avatar|portrait|profile|headshot', src, re.I):
                    logos.setdefault(src, {'src': src, 'kind': 'portrait' if re.search(r'avatar|portrait|profile|headshot', src, re.I) else 'logo',
                                           'natural': image.get('natural')})
                natural = image.get('natural') or []
                if natural and natural[0] and natural[0] >= 1200:
                    og_images.setdefault(src, {'src': src, 'source': 'large image', 'natural': natural,
                                               'note': 'og:image should be 1200x630; crop or generate one'})
        for row in self.signals.same_as_urls()[:20]:
            url = row if isinstance(row, str) else (row or {}).get('url')
            if url and SOCIAL_PROFILE_URL_SHAPE.search(url):
                same_as.setdefault(url.rstrip('/'), {'url': url.rstrip('/'), 'source': 'json-ld/sameAs'})
        return {'schema': EXPLORATION_SCHEMA_VERSION, 'name': names.most_common(1)[0][0] if names else None,
                'name_candidates': [n for n, _ in names.most_common(5)], 'role_candidates': [r for r, _ in roles.most_common(3)],
                'same_as': list(same_as.values())[:20], 'email': list(emails.values())[:5], 'logo_candidates': list(logos.values())[:10],
                'og_image_candidates': list(og_images.values())[:10],
                'note': 'Candidates harvested deterministically; confirm identity with the owner before publishing schema.'}

    # ------------------------------------------------------------ performance.json, site.json, summary.json
    def performance(self):
        """Per route: lab (Lighthouse/PSI per device), field (CrUX), budgets, comparison with the previous run and the
        browser probe; site-wide: field origin, CrUX history trend, budgets used, totals, large assets."""
        routes, runtime = {}, {}
        for page in self.pages:
            perf = page.get('performance')
            if perf:
                routes[self.rid[page['id']]] = perf
            probe = page.get('runtime_performance')
            if probe:
                runtime[self.rid[page['id']]] = probe
        large = self.signals.large_assets()[:30]
        ledger = (self.site.get('coverage') or {}).get('ledger') or {}
        states = Counter((row or {}).get('performance') for row in ledger.values())
        web_vitals = {k: v for k, v in (self.site.get('web_vitals') or {}).items() if k != 'history'}
        return {'schema': EXPLORATION_SCHEMA_VERSION, 'routes': routes, 'runtime': runtime, 'site': web_vitals,
                'states': dict(states), 'large_assets': large,
                'method': {'lab': 'Lighthouse CLI median of N runs per device (simulated throttling) or one PageSpeed Insights run',
                           'field': 'CrUX API p75 over 28 days of real Chrome users (url scope, else labelled origin scope)',
                           'runtime': 'browser-observed lab: one headless Chromium load per device on every rendered page '
                                      '(layout-shift sources, long animation frames, synthetic disclosure-widget clicks)',
                           'missing routes': 'not measured (Lighthouse/CrUX run on one representative page per template)'}}

    def performance_history(self):
        """The cross-run history (performance_history.py); always committed so the next run can compare."""
        return (self.site.get('web_vitals') or {}).get('history') or {'schema': 1, 'runs': []}

    def site_shard(self):
        site = self.site
        keep = ('canonical_host', 'hosting', 'served', 'url_manifest', 'i18n', 'hreflang', 'duplicates', 'link_health', 'broken_links',
                'blocked_links', 'redirected_links', 'click_depth', 'orphan_candidates', 'crawl_errors', 'limitations', 'serve')
        out = {k: site.get(k) for k in keep}
        out['redirects'] = self.signal_summary.redirects()
        out['deployment_config'] = self.signal_summary.deployment_config() or (site.get('hosting') or {}).get('deployment_config')
        out['rendering'] = self.signal_summary.rendering_overview()
        served = dict(out.get('served') or {})
        served.pop('home_headers', None)  # kept on the in-memory model; security headers summarised below
        out['served'] = served
        out['schema'] = EXPLORATION_SCHEMA_VERSION
        return out

    def summary(self, issues):
        fp = self.site.get('framework') or {}
        body = {'schema': EXPLORATION_SCHEMA_VERSION, 'site': {'framework': fp.get('primary'), 'canonical_host': self.site.get('canonical_host'),
                                                               'hosting': (self.site.get('hosting') or {}).get('value'), 'routes': len(self.pages)},
                'issues': issues,
                'how_to_use': 'Assign issues by id. Each worker loads only the shard named in issue.facts (1-3k tokens). Apply an EDIT '
                              'only when edit.verify == "grounded"; otherwise open evidence/<edit.evidence>.json or escalate. '
                              'scope "shell"/"layout"/"template" edits change every route in shared_by.'}
        while estimated_token_count(compact_or_indented_json(drop_empty_values_and_zero_counts(body))) > SUMMARY_TOKEN_BUDGET and len(body['issues']) > 5:
            body['issues'] = body['issues'][:-1]
            body['truncated'] = True
        return body
