"""Extract one page's source-only model: head, headings, links, images and content blocks, each with an edit location.

Elements come from the page's composition, scoped to the route's entry component for in-file dispatch SPAs;
edits in files rendered on more than this page are flagged `shared`.
"""

from __future__ import annotations

from collections import defaultdict
import re
from pathlib import PurePosixPath

from seo_agents.codebase_exploration.live_site_measurement.html_summarizer import LAYOUT_CHROME_TAGS
from seo_agents.codebase_exploration.source_code_analysis.page_content.href_kind_rules import (ACTION_SCHEME_RULE, FRAGMENT_RULE, HrefKindRule, href_kind,
                                                                                         internal_if_own_host_else_absolute)
from seo_agents.codebase_exploration.site_model.source_lens.edit_insertion_points import body_add_location
from seo_agents.codebase_exploration.site_model.source_lens.element_tree_queries import inside_tag, literal_attr
from seo_agents.codebase_exploration.site_model.source_lens.head_field_extraction import head_fields
from seo_agents.codebase_exploration.site_model.source_lens.page_expression_resolver import PageExpressionResolver, page_front_matter
from seo_agents.codebase_exploration.site_model.source_lens.element_edit_references import edit_of
from seo_agents.shared.exploration_contract.page_field_record import field_record

HEAD_ELEMENT_TAGS = {'title', 'meta', 'link', 'html', 'base'}
LINK_COMPONENT_TAGS = {'a', 'Link', 'NuxtLink', 'nuxt-link', 'RouterLink', 'router-link', 'NavLink', 'A', 'Anchor', 'GatsbyLink',
                       'inertia-link', 'Inertia.Link', 'ion-router-link', 'sveltekit:link'}
IMAGE_TAGS = {'img', 'Image', 'NuxtImg', 'nuxt-img', 'NuxtPicture', 'nuxt-picture', 'StaticImage', 'GatsbyImage', 'Img',
              'v-img', 'ion-img', 'amp-img', 'Picture'}
TEXT_BLOCK_TAGS_WITHOUT_PRE = {'p', 'li', 'blockquote', 'td', 'th', 'dd', 'dt', 'figcaption', 'summary', 'caption', 'button', 'label',
                               'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}


def scope_to_entry(ctx, page, elements):
    """Pathname-switch / in-file dispatch SPAs (PR #8 App.jsx: `path === '/about' ? <AboutPage/> : ...`):
    several routes share one template file, each rendering its own component. Keep only elements of the
    route's entry component (plus the components it renders) and of shared non-entry components (App
    shell, header), so /about does not inherit /'s headings and links."""
    entries = ctx.entry_components.get(page.get('template')) or set()
    mine = page.get('entry_component')
    if not mine or len(entries) < 2:
        return elements
    template = page['template']
    local = [e for e in elements if e['file'] == template]
    fns = {e['component_fn'] for e in local if e.get('component_fn')}
    renders = defaultdict(set)
    for element in local:
        if element.get('component_fn') and element['tag'] in fns:
            renders[element['component_fn']].add(element['tag'])

    def closure(starts, stop=frozenset()):
        seen, todo = set(), list(starts)
        while todo:
            fn = todo.pop()
            if fn in seen or fn in stop:
                continue
            seen.add(fn)
            todo.extend(renders.get(fn, ()))
        return seen

    from_entries = closure(entries)
    roots = fns - from_entries
    allowed = closure({mine}) | closure(roots, stop=frozenset(entries))

    def dispatch_branch(element):
        """Inline JSX in the dispatcher that only renders for other paths (the not-found fallback)."""
        condition = element.get('condition') or ''
        return bool(element.get('conditional') and ROUTE_TEST.search(condition))

    return [e for e in elements if e['file'] != template or (
        (not e.get('component_fn') or e['component_fn'] not in fns or e['component_fn'] in allowed)
        and not (e.get('component_fn') in roots and dispatch_branch(e)))]


ROUTE_TEST = re.compile(r'''(?:pathname|\bpath|\broute|\burl)\b[^'"`]*(?:===?|startsWith\s*\(|match\s*\()\s*['"`]/''')


def extract_page(ctx, page):
    """Source-only page model with edit locations.

    Steps: the page's elements in composition order -> which are inside <head> -> head fields -> per element its
    heading / link / image / text-block records -> limitations -> shared-edit flags -> the page record."""
    composition, page_files = ctx.composition(page)
    front = page_front_matter(ctx.files.get(page['template'], ''))
    resolver = PageExpressionResolver(ctx, page, composition, page_files, front)
    elements = _page_elements_in_composition_order(ctx, page, composition)
    in_head = _head_element_ids(ctx, elements)
    head = head_fields(ctx, page, resolver, elements, in_head, front)
    headings, links, images, blocks = [], [], [], []
    for element in elements:
        if element['id'] in in_head or element['tag'].lower() in {'script', 'style', 'template', 'svg', 'noscript'}:
            continue
        if element.get('heading_level'):
            headings.extend(_heading_records(resolver, element))
        if element['tag'] in LINK_COMPONENT_TAGS and ('href' in element['attrs'] or 'to' in element['attrs']):
            links.extend(_link_records(ctx, resolver, element, composition))
        if element['tag'] in IMAGE_TAGS:
            images.extend(_image_records(ctx, resolver, element))
        if element['tag'] in TEXT_BLOCK_TAGS_WITHOUT_PRE:
            blocks.extend(_text_block_records(resolver, element))
    # Markdown pages: the body is content even without wrapping elements.
    main_words = sum(len(b['text'].split()) for b in blocks if b['section'] not in LAYOUT_CHROME_TAGS)
    limitations = list(resolver.limitations) + _branch_and_loop_limitations(elements)
    mark_scope(ctx, page, composition, page_files, [head, headings, links, images, blocks])
    if any(e['kind'] == 'component' and not e.get('component_ref') and e['tag'][:1].isupper() for e in elements):
        limitations.append('Some components could not be resolved to source (external packages or dynamic imports).')
    return {
        'composition': composition,
        'head': head,
        'headings': headings,
        'content': {'main_words': main_words, 'blocks': blocks[:400],
                    'add_target': body_add_location(ctx, page, composition, page_files, elements, in_head)},
        'links': {'out': links, 'in_count': None, 'click_depth': None},
        'images': images,
        'limitations': limitations,
    }


def _page_elements_in_composition_order(ctx, page, composition):
    """Elements of every composed file, scoped to the route's entry component, sorted by (file order, line, col)."""
    order = {file: index for index, file in enumerate(composition)}
    elements = [e for f in composition for e in ctx.by_file.get(f, [])]
    elements = scope_to_entry(ctx, page, elements)
    elements.sort(key=lambda e: (order[e['file']], e['line'], e['col']))
    return elements


def _head_element_ids(ctx, elements):
    """Ids of head containers (<head>, <svelte:head>, Helmet, ...) and of every element inside one."""
    in_head = set()
    for element in elements:
        parent = ctx.by_id.get(element.get('parent'))
        if element['tag'].lower() in {'head', 'svelte:head', 'helmet', 'head'} or element['tag'] in {'Head', 'Helmet', 'Html', 'MetaTags'} \
                or (parent and parent['id'] in in_head):
            in_head.add(element['id'])
    return in_head


def _heading_records(resolver, element):
    """One heading record per value of the element's text (several for a reused component / looped template)."""
    records = []
    for text in expand_usages(resolver.text_field(element)):
        records.append({'level': element['heading_level'], 'text': text['value'], 'el': element['id'], 'method': text['method'],
                        'edit': text['edit'], 'confidence': text['confidence'], 'section': element['section'],
                        **({'heading_method': element['heading_method']} if element.get('heading_method') != 'tag' else {})})
    return records


def _link_records(ctx, resolver, element, composition):
    """One link record per (href, anchor) instance; the anchor falls back to aria-label / title."""
    href_attr = 'href' if 'href' in element['attrs'] else 'to'
    href = resolver.attr_field(element, href_attr)
    anchor = resolver.text_field(element)
    if anchor['value'] is None and not anchor.get('candidates'):
        label_attr = 'aria-label' if 'aria-label' in element['attrs'] else 'title'
        label = element['attrs'].get(label_attr)
        if label and 'literal' in label:
            anchor = field_record(label['literal'], 'source-literal', edit_of(element, attr=label_attr), 0.8)
    records = []
    for href_i, anchor_i in paired(href, anchor):
        records.append({'href': href_i['value'], 'anchor': anchor_i['value'], 'rel': literal_attr(element, 'rel'),
                        'target': literal_attr(element, 'target'), 'section': element['section'],
                        'in_main': element['section'] not in LAYOUT_CHROME_TAGS,
                        'inside_main_landmark': inside_tag(ctx, element, 'main', composition),
                        'kind': classify_href_with_resources(href_i['value'], ctx.own_hosts),
                        'el': element['id'], 'edit': href_i['edit'], 'anchor_edit': anchor_i['edit'], 'method': href_i['method'],
                        **({'aria_label': literal_attr(element, 'aria-label')} if literal_attr(element, 'aria-label') else {})})
    return records


def _image_records(ctx, resolver, element):
    """One image record per (src, alt) instance, with alt status and the matching repository asset."""
    src = resolver.attr_field(element, 'src') or field_record(None, 'none', edit_of(element, 'add', attr='src'))
    alt = resolver.attr_field(element, 'alt')
    records = []
    for src_i, alt_i in paired(src, alt or field_record(None, 'none', None)):
        asset = asset_for(ctx, src_i['value'], src_i.get('edit'))
        records.append({'src': src_i['value'], 'alt': alt_i['value'] if alt else None,
                        'alt_missing': alt is None, 'alt_status': source_alt_status(alt, alt_i),
                        'width': literal_attr(element, 'width'), 'height': literal_attr(element, 'height'),
                        'loading': literal_attr(element, 'loading'), 'priority': 'priority' in element['attrs'] or literal_attr(element, 'fetchpriority') == 'high',
                        'srcset': literal_attr(element, 'srcset') is not None, 'section': element['section'],
                        'el': element['id'], 'edit': src_i['edit'], 'alt_edit': alt_i['edit'] if alt else edit_of(element, 'add', attr='alt'),
                        'component': element['tag'] if element['kind'] == 'component' else None, **asset})
    return records


def _text_block_records(resolver, element):
    """One content-block record per non-empty value of a text element (p, li, h1-h6, ...)."""
    return [{'el': element['id'], 'tag': element['tag'], 'text': text['value'], 'section': element['section'],
             'edit': text['edit'], 'method': text['method']}
            for text in expand_usages(resolver.text_field(element)) if text['value']]


def _branch_and_loop_limitations(elements):
    """Source-lens limitations for conditionally rendered elements and loops over runtime / CMS data."""
    limitations = []
    if any(e.get('conditional') for e in elements):
        limitations.append('Source lens: conditionally rendered elements (ternary / &&) are listed from every branch; '
                           'their `condition` is recorded on the element. Use a rendered lens to see the live branch.')
    if any(e.get('in_loop') and not e.get('data_source') for e in elements):
        limitations.append('Source lens: some looped templates iterate runtime/CMS data; their per-instance values are unknown.')
    return limitations


def expand_usages(result):
    """A component rendered N times with different literal props, or a looped template over N data rows,
    yields N values. Conditional branches (ternaries) stay one field with candidates."""
    candidates = result.get('candidates') or []
    if result.get('conditional'):
        return [result]
    if result.get('value') is None and candidates and all(c.get('value') is not None for c in candidates):
        return [field_record(c['value'], 'source-literal', {k: v for k, v in c.items() if k != 'value'}, 0.85,
                                   via='loop instance' if c.get('in_loop') and c.get('pointer') else 'component usage')
                for c in candidates]
    return [result]


def paired(first, second):
    """Expand two fields of one element (href + anchor, src + alt) into aligned per-instance pairs."""
    a, b = expand_usages(first), expand_usages(second)
    if len(a) == len(b):
        return list(zip(a, b))
    if len(b) == 1:
        return [(x, b[0]) for x in a]
    if len(a) == 1:
        return [(a[0], y) for y in b]
    return [(first, second)]


def source_alt_status(alt, value):
    """'missing' | 'empty' | 'expression' | 'literal' for an alt attribute read from source."""
    if alt is None:
        return 'missing'
    if value.get('value') == '':
        return 'empty'
    if value.get('value') is None:
        return 'expression'
    return 'literal'


def _edits(obj):
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key in {'edit', 'anchor_edit', 'alt_edit'} and isinstance(value, dict) and value.get('file'):
                yield value
            elif isinstance(value, (dict, list)) and key not in {'add_target'}:
                yield from _edits(value)
    elif isinstance(obj, list):
        for item in obj:
            yield from _edits(item)


def mark_scope(ctx, page, composition, page_files, groups):
    """Flag edits whose file is rendered on more than this page (layouts, shells, shared components)."""
    users = ctx.file_pages
    for edit in _edits(groups):
        file = edit['file']
        pages = users.get(file) or []
        if file in composition and (file not in page_files or len(pages) > 1 or file in ctx.shells):
            edit['shared'] = True
            if len(pages) > 1:
                edit['used_by_pages'] = pages[:10]


# Source href -> kind, first matching rule wins (no match -> 'internal'). Shares the action / fragment rules with
# page_inventory.classify_href_without_hosts (href_kind_rules.py).
SOURCE_HREF_KIND_RULES_IN_PRIORITY_ORDER = (
    HrefKindRule('unresolved', matches=lambda href, own_hosts: href is None),
    ACTION_SCHEME_RULE,
    FRAGMENT_RULE,
    HrefKindRule(None, matches=lambda href, own_hosts: re.match(r'^[a-z][a-z0-9+.-]*://', href, re.I) or href.startswith('//'),
                 kind_for=internal_if_own_host_else_absolute),
    HrefKindRule('resource',
                 matches=lambda href, own_hosts: re.search(r'\.(?:pdf|png|jpe?g|gif|svg|webp|zip|mp4|mp3|css|js)$', href.split('?')[0], re.I)),
)


def classify_href_with_resources(href, own_hosts=()):
    """unresolved | action | fragment | internal | absolute | resource (file extensions) for a source href
    (SOURCE_HREF_KIND_RULES_IN_PRIORITY_ORDER; no match -> internal)."""
    return href_kind(SOURCE_HREF_KIND_RULES_IN_PRIORITY_ORDER, href, own_hosts) or 'internal'


def asset_for(ctx, src, edit):
    if not src:
        return {}
    candidates = []
    clean = src.split('?')[0].lstrip('/')
    if edit and edit.get('via') == 'imported asset':
        candidates.append(edit['file'])
    candidates += [clean, 'public/' + clean, 'static/' + clean, 'assets/' + clean, 'src/assets/' + clean, 'images/' + clean,
                   re.sub(r'^static/', 'static/', clean)]
    for candidate in candidates:
        if candidate in ctx.assets:
            asset = ctx.assets[candidate]
            return {'asset_file': candidate, 'size_bytes': asset.get('size_bytes'),
                    'intrinsic': [asset.get('width'), asset.get('height')] if asset.get('width') else None,
                    'format': PurePosixPath(candidate).suffix.lstrip('.').lower()}
    return {}
