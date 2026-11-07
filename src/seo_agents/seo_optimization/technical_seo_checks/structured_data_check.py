"""Check 9 (deterministic): strict JSON-LD @id graph that mirrors everything visible on the page.

Nodes (each only when the page shows the facts): Person/Organization (+logo, sameAs, email, telephone), WebSite,
the page node (WebPage/ItemPage/AboutPage/ContactPage/CollectionPage/ProfilePage), BreadcrumbList from the real path
hierarchy, primary ImageObject, BlogPosting/Article/TechArticle, Product or SoftwareApplication/WebApplication
(+Offer per visible plan, first-party AggregateRating, featureList), FAQPage, HowTo, ItemList, VideoObject.
The graph is validated against schema.org/Google rules; optional nodes with errors are pruned, never shipped, and
properties only the owner can supply become client inputs.

check_structured_data() = assemble_json_ld_graph() (step 1: the graph) -> prune_invalid_nodes() + validation_summary()
(step 2: the validation block) -> the head.json_ld change. The page's main entity comes from
SCHEMA_PAGE_KIND_RULES_IN_PRIORITY_ORDER (schema_page_kind).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import re

from seo_agents.seo_optimization.change_proposals import change_operations
from seo_agents.seo_optimization.change_proposals import expected_page_preview_renderer
from seo_agents.seo_optimization.content_validation import text_tokenization
from seo_agents.exploration_report_reader.brand_and_site_type_detection import LOGOISH
from seo_agents.seo_optimization.seo_check_framework.check_change_targets import add_target
from seo_agents.seo_optimization.seo_check_framework.prior_check_result_readers import (brand, intent_check_data,
                                                                                        plan_of, site_type)
from seo_agents.seo_optimization.seo_check_framework.page_type_classification import page_type
from seo_agents.seo_optimization.seo_check_framework.check_result_shape import check_result
from seo_agents.seo_optimization.seo_check_framework.base_seo_check import BaseSeoCheck
from seo_agents.seo_optimization.json_ld_structured_data.visible_page_facts import (
    breadcrumb_and_child_page_facts, how_to_and_faq_facts, identity_and_contact_facts, image_and_video_facts,
    offer_and_rating_facts, page_text_facts, publication_date_facts, showcase_facts, software_application_facts)
from seo_agents.seo_optimization.json_ld_structured_data import json_ld_node_builders
from seo_agents.seo_optimization.json_ld_structured_data import json_ld_vocabulary
from seo_agents.seo_optimization.json_ld_structured_data import json_ld_validation_rules
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule

# ====================================================================== 9. structured data (deterministic @id graph)
ENTITY_TYPE_BY_SITE_TYPE = {'personal': 'Person'}
PAGE_NODE = {'home': 'WebPage', 'profile': 'ProfilePage', 'about': 'AboutPage', 'contact': 'ContactPage',
             'collection': 'CollectionPage', 'article': 'WebPage', 'product': 'ItemPage', 'docs': 'WebPage', 'other': 'WebPage'}
PRODUCT_URL = re.compile(r'(?i)/(?:products?|pricing|plans|features|platform|solutions?|apps?|tools?|software|editions?)'
                         r'(?:/[^/]+)?/?$')
DOCS_URL = re.compile(r'(?i)/(?:docs?|documentation|guides?|tutorials?|help|kb|knowledge-base|learn)(?:/|$)')
BLOG_URL = re.compile(r'(?i)/(?:blog|posts?|news|journal|stories)/')


def job_title(ctx, name):
    title = ctx['title'] or ''
    parts = [p.strip() for p in re.split(r'\s+[|—–-]\s+', title) if p.strip()]
    for part in parts:
        if name and text_tokenization.lowercase_ascii_words_without_markup(part) != text_tokenization.lowercase_ascii_words_without_markup(name) and len(part.split()) <= 5 and text_tokenization.lowercase_ascii_words_without_markup(part) in text_tokenization.lowercase_ascii_words_without_markup(ctx['corpus']):
            return part
    return None


@dataclass(frozen=True)
class SchemaPageKindRule:
    """One rule: matches(page type, site type, url, offers) -> truthy when the page's main entity is `schema_kind`."""

    schema_kind: str
    matches: Callable[[str, str, str, object], object]


SCHEMA_PAGE_KIND_RULES_IN_PRIORITY_ORDER = (
    SchemaPageKindRule('article', matches=lambda ptype, kind, url, offers: ptype == 'article' or (ptype == 'other' and BLOG_URL.search(url))),
    SchemaPageKindRule('docs', matches=lambda ptype, kind, url, offers: ptype == 'docs' or (ptype == 'other' and DOCS_URL.search(url))),
    SchemaPageKindRule('product', matches=lambda ptype, kind, url, offers: ptype == 'product' or (
        ptype == 'other' and kind != 'personal' and (PRODUCT_URL.search(url) or offers))),
    SchemaPageKindRule('product', matches=lambda ptype, kind, url, offers: ptype == 'home' and kind in ('business', 'ecommerce', 'other')
                       and offers),
)


def schema_page_kind(ctx, prior, ptype, kind, offers):
    """product | article | docs | collection | <page type>: which main entity this page describes
    (SCHEMA_PAGE_KIND_RULES_IN_PRIORITY_ORDER; no match -> the page type itself)."""
    url = ctx['url'] or '/'
    rule = first_matching_rule(SCHEMA_PAGE_KIND_RULES_IN_PRIORITY_ORDER, ptype, kind, url, offers)
    return rule.schema_kind if rule else ptype


def product_name(ctx, prior, name):
    """The product's visible name: an intent entity shown in the H1/title, else the first title segment."""
    h1, title = page_text_facts.current_h1(ctx) or '', ctx['title'] or ''
    for candidate in list(intent_check_data(prior).get('entities') or []) + [name]:
        if candidate and (text_tokenization.lowercase_ascii_words_without_markup(candidate) in text_tokenization.lowercase_ascii_words_without_markup(h1) or text_tokenization.lowercase_ascii_words_without_markup(candidate) in text_tokenization.lowercase_ascii_words_without_markup(title)):
            return candidate
    if re.search(r'(?i)/(?:pricing|plans)/?$', ctx['url'] or '') and name:
        return name
    head = page_text_facts.title_head(title)
    return head if head and len(head.split()) <= 6 else (h1 if h1 and len(h1.split()) <= 6 else name)


def crumbs_for(ctx, origin, url, last_name):
    rows = [('Home', origin + '/')]
    rows += [(label, origin + path) for path, label in breadcrumb_and_child_page_facts.trail(ctx)]
    return rows + [(last_name, url)]


MERGE_TYPES = {'Organization', 'Person', 'Product', 'SoftwareApplication', 'WebApplication', 'BlogPosting', 'Article',
               'TechArticle', 'WebSite', 'HowTo'}


def existing_nodes(rows):
    """Top-level nodes of the page's current (valid) JSON-LD blocks."""
    out = []
    for row in rows or []:
        value = row.get('value') if isinstance(row, dict) and row.get('valid') is not False else None
        stack = [value]
        while stack:
            item = stack.pop(0)
            if isinstance(item, list):
                stack += item
            elif isinstance(item, dict):
                if isinstance(item.get('@graph'), list):
                    stack += item['@graph']
                elif item.get('@type'):
                    out.append({k: v for k, v in item.items() if k != '@context'})
    return out


def error_rows(graph):
    return json_ld_validation_rules.errors_of(json_ld_validation_rules.json_ld_issues({'@context': json_ld_vocabulary.CONTEXT, '@graph': graph}))


def merge_existing(graph, rows, url):
    """Keep what the owner already marked up: extra properties of a node we regenerate are added to ours (our
    values win), and nodes of types we do not generate (Event, LocalBusiness, Course, Review...) are carried over
    with an @id. Everything still goes through validation, so bad carried-over markup is pruned, never shipped."""
    by_type = {}
    for node in graph:
        for t in json_ld_vocabulary.types_of(node):
            by_type.setdefault(t, node)
    generated = set(by_type)
    carried, kept = [], []
    for n, node in enumerate(existing_nodes(rows), 1):
        kinds = json_ld_vocabulary.types_of(node)
        same = next((by_type[t] for t in kinds & MERGE_TYPES if t in by_type), None)
        for family in (json_ld_vocabulary.ARTICLE_TYPES, json_ld_vocabulary.SCHEMA_ORG_WEB_PAGE_TYPES - {'FAQPage', 'QAPage'}):  # one article, one page node
            if same is None and kinds & family:
                same = next((by_type[t] for t in family if t in by_type), None)
        if same is not None:
            for key, value in node.items():
                if key not in same and not key.startswith('@') and not json_ld_vocabulary.is_ref(value):
                    before = len(error_rows(graph))
                    same[key] = value
                    if len(error_rows(graph)) > before:  # invalid owner value: never let it break our node
                        del same[key]
            continue
        if kinds & generated or not kinds:
            continue
        node = dict(node)
        node['@id'] = node.get('@id') if isinstance(node.get('@id'), str) and '#' in node['@id'] and \
            node['@id'].startswith('http') else f'{url}#existing-{sorted(kinds)[0].lower()}-{n}'
        if node['@id'] in {g.get('@id') for g in graph + carried}:
            continue
        carried.append(node)
        kept += sorted(kinds)
    graph += carried
    return kept


def entity_node(ctx, entity_type, id_of, name, origin, ask, notes):
    """Person / Organization node, plus the logo ImageObject when there is one. Returns (entity, extra_nodes)."""
    contact = identity_and_contact_facts.contact(ctx)
    profiles = identity_and_contact_facts.same_as(ctx['profiles'])
    logo = image_and_video_facts.logo(ctx) if entity_type == 'Organization' else None
    graph_extra = []
    if entity_type == 'Person':
        portrait = next((i for i in ctx.get('images') or [] if i.get('src') and not LOGOISH.search(i['src']) and
                         re.search(r'(?i)(portrait|headshot|profile|avatar|\bme\b|photo)', i['src'] + ' ' + (i.get('alt') or ''))), None)
        if not portrait:
            ask('Portrait photo URL for Person.image (a logo or favicon is not a person image)', site=True)
        entity = json_ld_node_builders.entity('Person', id_of['entity'], name=name, url=origin + '/', same_as=profiles,
                              image=page_text_facts.absolute_percent_encoded_url_or_none(ctx, portrait['src']) if portrait else None,
                              job_title=job_title(ctx, name), email=contact['email'], telephone=contact['telephone'])
    else:
        if logo:
            graph_extra.append(json_ld_node_builders.image_object(id_of['logo'], logo, caption=name))
        else:
            ask('Logo image URL (square, at least 112x112 px, crawlable) for Organization.logo', site=True)
        entity = json_ld_node_builders.entity('Organization', id_of['entity'], name=name, url=origin + '/', same_as=profiles,
                              logo_id=id_of['logo'] if logo else None, email=contact['email'], telephone=contact['telephone'])
        if not profiles and ctx['is_home']:
            notes.append('Organization.sameAs is empty: link the official social/directory profiles on the page')
    return entity, graph_extra


def article_node(ctx, schema_kind, ptype, id_of, *, url, name, plan, title, description, lang, primary, found_dates, ask):
    """BlogPosting / Article / TechArticle main entity; asks for a missing post date or content image."""
    article_type = 'TechArticle' if schema_kind == 'docs' else ('BlogPosting' if BLOG_URL.search(ctx['url'] or '') or
                                                                ptype == 'article' else 'Article')
    author_name = identity_and_contact_facts.author(ctx)
    if author_name and text_tokenization.lowercase_ascii_words_without_markup(author_name) != text_tokenization.lowercase_ascii_words_without_markup(name or ''):
        author = {'@type': 'Person', 'name': author_name}
    else:
        author = json_ld_node_builders.ref(id_of['entity'])
    keywords = [k for k in [(ctx.get('keyword_plan') or {}).get('primary')] + list((ctx.get('keyword_plan') or {}).get('secondary') or [])
                if k][:8]
    node = json_ld_node_builders.article(article_type, id_of['article'], url=url, webpage_id=id_of['webpage'],
                         title=plan.get('h1') or page_text_facts.current_h1(ctx) or title, description=description,
                         author=author, publisher_id=id_of['entity'], lang=lang,
                         image_ids=[id_of['image']] if primary else [], published=found_dates['published'],
                         modified=found_dates['modified'], word_count=ctx.get('main_words'),
                         keywords=', '.join(keywords) or None)
    if article_type == 'BlogPosting' and not found_dates['published']:
        ask('datePublished for this post (no visible date in the page)')
    if not primary:
        ask(f'A content image (>= 1200 px wide, not a logo) for {article_type}.image')
    return node


def product_node(ctx, prior, kind, id_of, *, url, name, description, lang, primary, found_offers, ask, notes):
    """Product / SoftwareApplication / WebApplication main entity; asks for missing price, first-party rating or image."""
    offering = ((ctx.get('keyword_research') or {}).get('business') or {}).get('offering')
    software = kind != 'ecommerce' and (software_application_facts.is_software(ctx, offering) or offer_and_rating_facts.subscription(found_offers))
    product_type = ('WebApplication' if software_application_facts.is_web_app(ctx, offering) else 'SoftwareApplication') if software else 'Product'
    found_rating = offer_and_rating_facts.rating(ctx)
    if found_rating and found_rating['third_party']:
        notes.append('Visible rating is from a third-party review site; not marked up (Google requires ratings '
                     'collected from your own users)')
        found_rating = None
    offers = json_ld_node_builders.offers_of(found_offers, url=url) if found_offers else None
    node = json_ld_node_builders.product(product_type, id_of['product'], name=product_name(ctx, prior, name), url=url,
                         description=description, webpage_id=id_of['webpage'], brand_id=id_of['entity'],
                         image_ids=[id_of['image']] if primary else [], offers=offers, rating=found_rating,
                         features=software_application_facts.features(ctx) if software else None,
                         category=software_application_facts.app_category(ctx, offering) if software else None,
                         operating_systems=software_application_facts.operating_systems(ctx) if software else None,
                         lang=lang)
    if not found_offers:
        ask(f'Visible price for {product_type}.offers (amount + currency per plan, or state "Free")')
    if software and not found_rating:
        ask(f'First-party user rating shown on the page (average out of 5 + number of ratings) for '
            f'{product_type}.aggregateRating - only if real users rated it')
    if not primary:
        ask(f'Product screenshot or photo (>= 1200 px wide) for {product_type}.image')
    return node


def type_list(row):
    """@type values of one existing JSON-LD row (a string or a list in the exploration output)."""
    found = row.get('types') if isinstance(row, dict) else None
    found = [found] if isinstance(found, str) else (found if isinstance(found, list) else [])
    return [t for t in found if isinstance(t, str) and t]


def generated_types(data):
    """Every @type in the generated graph; nested types count too (HowToTool inside HowTo, PostalAddress inside Organization)."""
    generated = set()
    stack = list(data['@graph'])
    while stack:
        item = stack.pop()
        if isinstance(item, list):
            stack += item
        elif isinstance(item, dict):
            generated |= json_ld_vocabulary.types_of(item)
            stack += [v for v in item.values() if isinstance(v, (dict, list))]
    return generated


def unique_inputs(inputs, change_id):
    """Client inputs without repeats (first one wins), each linked to the change it unblocks."""
    seen, unique = set(), []
    for item in inputs:
        if item['id'] not in seen:
            seen.add(item['id'])
            item['change'] = change_id
            unique.append(item)
    return unique


def main_entity_nodes(ctx, prior, schema_kind, ptype, kind, id_of, *, url, origin, name, page_name, plan, title,
                      description, lang, primary, found_dates, found_offers, ask, notes):
    """The page's main entity by schema kind (article/docs, product, collection) plus a visible showcase list.

    Returns (nodes, main_entity reference or None)."""
    main_entity = None
    graph = []
    if schema_kind in ('article', 'docs'):
        graph.append(article_node(ctx, schema_kind, ptype, id_of, url=url, name=name, plan=plan, title=title,
                                  description=description, lang=lang, primary=primary, found_dates=found_dates, ask=ask))
        main_entity = json_ld_node_builders.ref(id_of['article'])
    elif schema_kind == 'product':
        graph.append(product_node(ctx, prior, kind, id_of, url=url, name=name, description=description, lang=lang,
                                  primary=primary, found_offers=found_offers, ask=ask, notes=notes))
        main_entity = json_ld_node_builders.ref(id_of['product'])
    elif schema_kind == 'collection':
        items = [(label, origin + path) for path, label in breadcrumb_and_child_page_facts.children(ctx)]
        if items:
            graph.append(json_ld_node_builders.item_list(id_of['itemlist'], name=page_name, items=items))
            main_entity = json_ld_node_builders.ref(id_of['itemlist'])

    featured = showcase_facts.showcase(ctx) if schema_kind != 'collection' else None
    if featured:
        heading = featured['name'] or page_name
        products = kind in ('business', 'ecommerce') and re.search(r'(?i)\bproducts?\b', heading or '')
        graph.append(json_ld_node_builders.showcase_list(f'{url}#showcase', name=heading, items=featured['items'],
                                         item_type='Product' if products else 'CreativeWork', creator_id=id_of['entity']))
        main_entity = main_entity or json_ld_node_builders.ref(f'{url}#showcase')
    return graph, main_entity


def visible_content_nodes(ctx, plan, id_of, *, url, title, page_name, description, lang, primary, ask):
    """FAQPage, HowTo and VideoObject nodes for content visible on the page (asks for missing video facts)."""
    graph = []
    # ---- FAQ (plan FAQ mirrored verbatim + visible question headings with answers)
    qa = how_to_and_faq_facts.questions(ctx, plan)
    if qa:
        graph.append(json_ld_node_builders.faq_page(id_of['faq'], url=url, questions=qa, website_id=id_of['website'], lang=lang))
    # ---- HowTo (visible ordered steps)
    how = how_to_and_faq_facts.steps(ctx, plan, how_to=bool(re.search(r'(?i)\bhow to\b|step[- ]by[- ]step', f'{title} {page_name}')))
    if how:
        graph.append(json_ld_node_builders.how_to(id_of['howto'], name=how['name'] or page_name, url=url, steps=how['steps'], lang=lang,
                                  image_id=id_of['image'] if primary else None))
    # ---- videos on the page
    for n, row in enumerate(image_and_video_facts.video_objects_on_page(ctx), 1):
        if not row.get('name'):
            row['name'] = f'{page_name} video {n}' if n > 1 else page_name
        graph.append(json_ld_node_builders.video(f'{url}#video-{n}', row, description=description))
        ask(f'Upload date (YYYY-MM-DD) and thumbnail image URL for the video {row.get("embedUrl") or row.get("contentUrl")} '
            '(VideoObject.uploadDate / thumbnailUrl)' if not row.get('thumbnailUrl') else
            f'Upload date (YYYY-MM-DD) for the video {row.get("embedUrl")} (VideoObject.uploadDate)')
    return graph


def existing_markup_on_page(ctx, data, ask):
    """The page's current JSON-LD is replaced, so report what is lost or fixed.

    Returns (current blocks or None, generated types, existing types not regenerated, invalid block errors)."""
    current = [{'types': type_list(j), 'valid': j.get('valid')} for j in ctx['json_ld'] if isinstance(j, dict)] or None
    existing_types = {t for j in ctx['json_ld'] for t in type_list(j)}
    generated = generated_types(data)
    lost = sorted(existing_types - generated - {'ListItem', 'Question', 'Answer', 'ImageObject', 'Offer', 'HowToStep',
                                                'AggregateRating', 'SearchAction', 'EntryPoint', 'Brand', 'PostalAddress'})
    if lost:
        ask(f'The page already marks up {", ".join(lost)} - confirm these facts so they can be merged into the new '
            'graph (otherwise they are dropped when it replaces the old JSON-LD)')
    invalid = [j.get('error') or 'invalid JSON' for j in ctx['json_ld'] if isinstance(j, dict) and j.get('valid') is False]
    return current, generated, lost, invalid


def json_ld_changes(ctx, data, current, invalid, errors):
    """The head.json_ld change (none while the graph still has errors). Returns (graph node types, changes)."""
    types = [n['@type'] for n in data['@graph']]
    target = add_target(ctx, 'head.json_ld')
    rationale = 'JSON-LD @id graph that mirrors visible content: ' + ', '.join(types)
    if invalid:
        rationale += f'; replaces {len(invalid)} invalid JSON-LD block(s)'
    # Strict: a graph that still has errors after pruning (only possible in the always-kept core nodes, e.g. no
    # production domain for absolute @id/url values) is never proposed; the owner inputs unblock it.
    changes = [] if errors else [change_operations.make_change(ctx, 'structured_data', 'head.json_ld', current, data, target=target,
                                                 op='insert_node' if not current else 'set_text', confidence=0.85,
                                                 html=expected_page_preview_renderer.json_ld_script_tag(data), rationale=rationale[:500])]
    return types, changes


@dataclass
class JsonLdGraphAssembly:
    """The page's JSON-LD graph before validation, and what the validation step still needs.

    data         {'@context', '@graph'} with every node the visible facts support
    core_ids     @ids never pruned (WebPage, WebSite, the Person/Organization, BreadcrumbList)
    visible      the page's visible text (FAQ / HowTo markup must mirror it)
    schema_kind  product | article | docs | collection | <page type> (schema_page_kind)
    merged       types carried over from the page's existing JSON-LD (merge_existing)
    inputs       client inputs asked so far; ask() keeps appending to this same list
    notes        warnings the node builders recorded
    ask          ask(needed, site=False): record one client input
    """

    data: dict
    core_ids: set
    visible: str
    schema_kind: str
    merged: list
    inputs: list
    notes: list
    ask: Callable


def page_node_type_for(ctx, ptype, kind, schema_kind):
    """The page node's @type: ProfilePage for a personal home page, else PAGE_NODE by page type (default WebPage);
    a non-home product page that would be a plain WebPage becomes an ItemPage."""
    page_node_type = 'ProfilePage' if ptype == 'home' and kind == 'personal' else PAGE_NODE.get(ptype, 'WebPage')
    if schema_kind == 'product' and page_node_type == 'WebPage' and not ctx['is_home']:
        page_node_type = 'ItemPage'
    return page_node_type


def site_level_nodes(id_of, *, origin, url, name, lang, entity, graph_extra):
    """WebSite, the Person/Organization entity and its extra nodes (logo, primary image ...), in graph order.
    WebSite is on every page so isPartOf always resolves; the home page is the canonical one."""
    website = json_ld_node_builders.website(id_of['website'], origin=origin or url, name=name, publisher_id=id_of['entity'], lang=lang)
    return [website, entity] + list(graph_extra)


def assemble_json_ld_graph(ctx, prior):
    """Step 1 of check_structured_data: build the strict @id graph from the exploration facts and the page plan."""
    name = brand(ctx, prior)
    origin = (ctx['origin'] or '').rstrip('/')
    url = page_text_facts.page_url(ctx) or ctx['url']
    kind = site_type(ctx, prior)
    ptype = page_type(ctx, prior)
    plan = plan_of(prior)
    lang = ctx['lang']
    entity_type = ENTITY_TYPE_BY_SITE_TYPE.get(kind, 'Organization')
    id_of = json_ld_node_builders.ids(origin, url, entity_type)
    visible = page_text_facts.visible_text(ctx, plan)
    found_offers = offer_and_rating_facts.offers(ctx)
    schema_kind = schema_page_kind(ctx, prior, ptype, kind, found_offers)
    title = json_ld_vocabulary.plain_text(plan.get('title') or ctx['title'] or name)
    description = json_ld_vocabulary.plain_text(plan.get('description') or ctx['description']) or None
    page_name = plan.get('h1') or page_text_facts.current_h1(ctx) or page_text_facts.title_head(ctx['title']) or name
    inputs, notes = [], []

    def ask(needed, site=False):
        """Client input; `site=True` for facts about the whole site (domain, logo, portrait): one id for every page."""
        item = change_operations.client_input({'page_id': 'site'} if site else ctx, needed, field='head.json_ld')
        inputs.append({**item, 'scope': 'site'} if site else item)

    if not origin:
        ask('Production domain (https://...) so JSON-LD @id and url values are absolute', site=True)

    entity, graph_extra = entity_node(ctx, entity_type, id_of, name, origin, ask, notes)

    # ---- primary image
    images = image_and_video_facts.page_images(ctx)
    primary = images[0] if images else None
    if primary:
        graph_extra.append(json_ld_node_builders.image_object(id_of['image'], primary))

    # ---- page node
    page_node_type = page_node_type_for(ctx, ptype, kind, schema_kind)
    found_dates = publication_date_facts.dates(ctx)
    graph, main_entity = main_entity_nodes(ctx, prior, schema_kind, ptype, kind, id_of, url=url, origin=origin, name=name,
                                           page_name=page_name, plan=plan, title=title, description=description,
                                           lang=lang, primary=primary, found_dates=found_dates,
                                           found_offers=found_offers, ask=ask, notes=notes)

    page_node = json_ld_node_builders.web_page(page_node_type, id_of['webpage'], url=url, name=title, description=description,
                               website_id=id_of['website'], lang=lang,
                               breadcrumb_id=None if ctx['is_home'] else id_of['breadcrumb'],
                               image_id=id_of['image'] if primary else None, about_id=id_of['entity'],
                               main_entity=main_entity, published=found_dates['published'], modified=found_dates['modified'])
    graph = [page_node] + graph

    graph += site_level_nodes(id_of, origin=origin, url=url, name=name, lang=lang, entity=entity, graph_extra=graph_extra)

    if not ctx['is_home']:
        graph.append(json_ld_node_builders.breadcrumbs(id_of['breadcrumb'], crumbs_for(ctx, origin, url, page_name)))

    graph += visible_content_nodes(ctx, plan, id_of, url=url, title=title, page_name=page_name, description=description,
                                   lang=lang, primary=primary, ask=ask)

    merged = merge_existing(graph, ctx['json_ld'], url)
    data = {'@context': json_ld_vocabulary.CONTEXT, '@graph': graph}
    core = {id_of['webpage'], id_of['website'], id_of['entity'], id_of['breadcrumb']}
    return JsonLdGraphAssembly(data=data, core_ids=core, visible=visible, schema_kind=schema_kind, merged=merged,
                               inputs=inputs, notes=notes, ask=ask)


def validation_summary(issues, errors, notes, dropped, invalid, lost, merged, generated):
    """Step 2 output: the `validation` block of the check data (errors, needs_input, warnings, pruned nodes and what
    happened to the page's existing JSON-LD)."""
    needs = [f'{"/".join(i["type"])}.{i["prop"]}: {i["message"]}' for i in issues if i['level'] == 'needs_input']
    warnings = [f'{"/".join(i["type"])}.{i["prop"]}: {i["message"]}' for i in issues if i['level'] == 'warning']
    return {'errors': [f'{"/".join(i["type"])}.{i["prop"]}: {i["message"]}' for i in errors],
            'needs_input': needs, 'warnings': warnings + notes, 'pruned': dropped,
            'existing_invalid': invalid, 'existing_types_not_regenerated': lost,
            'existing_carried_over': [t for t in merged if t in generated]}


def check_structured_data(ctx, prior, writer=None):
    """assemble_json_ld_graph() -> validate and prune -> compare with the page's existing JSON-LD -> the change."""
    graph = assemble_json_ld_graph(ctx, prior)
    data, issues, dropped = json_ld_validation_rules.prune_invalid_nodes(graph.data, visible=graph.visible, keep=graph.core_ids)
    errors = json_ld_validation_rules.errors_of(issues)
    current, generated, lost, invalid = existing_markup_on_page(ctx, data, graph.ask)
    types, changes = json_ld_changes(ctx, data, current, invalid, errors)
    unique = unique_inputs(graph.inputs, changes[0]['id'] if changes else None)
    return check_result(data={'json_ld': data, 'types': types, 'schema_kind': graph.schema_kind,
                              'validation': validation_summary(issues, errors, graph.notes, dropped, invalid, lost,
                                                               graph.merged, generated)},
                        changes=changes, client_inputs=unique)


class StructuredDataCheck(BaseSeoCheck):
    """Check: strict JSON-LD @id graph from the exploration facts and the page plan (deterministic)."""

    name = 'structured_data'
    skill = 'structured-data'
    seo_category = 'technical'
    uses_model = False
    depends_on = ()

    def run(self, ctx, prior, writer):
        return check_structured_data(ctx, prior, writer)
