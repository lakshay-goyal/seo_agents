"""Structural page inventory over any template language (no framework assumptions).

Templates of every ecosystem still contain tags (`<h1>`, `<a>`, `<img>`, `<meta>`)
or Markdown. Each record keeps the exact markup in `code` so an agent can edit it.
"""

import html
from pathlib import PurePosixPath
import re
import tomllib

from seo_agents.codebase_exploration.source_code_analysis.page_content.href_kind_rules import ACTION_SCHEME_RULE, FRAGMENT_RULE, HrefKindRule, href_kind
from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.repository_snapshot import file_roles
from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.source_index import language_of, strip_quotes
from seo_agents.codebase_exploration.source_code_analysis.signal_profiles.signal_profile_runner import evaluate_gaps, records_of, run_signal_profile

MAX_TEXT_BLOCKS_PER_FILE = 300
LARGE_ASSET_BYTES = 204_800  # 200 KiB, shared with performance_assets
QUOTED_OR_BRACED_ATTRIBUTE = re.compile(r'''([:@\w.-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|\{\s*(`[^`]*`|"[^"]*"|'[^']*'|[^{}]*(?:\{[^{}]*\}[^{}]*)*)\s*\})''', re.S)
TITLE = re.compile(r'<title\b[^>]*>(.*?)</title>', re.S | re.I)
META = re.compile(r'<meta\b[^>]*?/?>', re.S | re.I)
LINK_TAG = re.compile(r'<link\b[^>]*?/?>', re.S | re.I)
HTML_OPENING_TAG = re.compile(r'<html\b[^>]*>', re.I)
HEADING = re.compile(r'<h([1-6])\b[^>]*>(.*?)</h\1\s*>', re.S | re.I)
MD_HEADING = re.compile(r'^(#{1,6})\s+(.+?)\s*#*\s*$', re.M)
TEXT_NODE = re.compile(r'>([^<>]*[^\W\d_][^<>]*)<', re.S)
EXPRESSION = re.compile(r'\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\}|\{[^{}]*\}', re.S)
HEADING_COMPONENT = re.compile(r'<([A-Z][\w.]*)\b([^<>]*?)>(.{0,600}?)</\1\s*>', re.S)
LABEL_TAGS = {'a', 'button', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'label', 'li', 'th', 'option', 'summary', 'title',
              'figcaption', 'legend', 'dt', 'link', 'navlink', 'nuxtlink', 'routerlink', 'router-link', 'button'}
ANCHOR = re.compile(r'<(a|Link|NuxtLink|RouterLink|router-link|NavLink|A)\b([^>]*?)(?:/>|>(.*?)</\1\s*>)', re.S)
MD_LINK = re.compile(r'(?<!!)\[([^\]\n]+)\]\(([^)\s]+)(?:\s+"[^"]*")?\)')
MEDIA_ELEMENT_TAG = re.compile(r'<(img|Image|NuxtImg|NuxtPicture|StaticImage|GatsbyImage|enhanced:img|picture|source|video|audio|iframe)\b([^>]*?)/?>', re.S)
MD_IMAGE = re.compile(r'!\[([^\]\n]*)\]\(([^)\s]+)(?:\s+"[^"]*")?\)')
YAML_OR_TOML_FRONT_MATTER = re.compile(r'\A(?:---|\+\+\+)\s*\n(.*?)\n(?:---|\+\+\+)\s*(?:\n|\Z)', re.S)
DECLARED_FIELD = re.compile(r'''\b(title|description|keywords|siteName|applicationName|canonical)\s*:\s*(['"`])((?:(?!\2).){1,400})\2''', re.S)
CONTENT_LANGUAGES = {'markdown', 'mdx'}
CODE_LIKE_OR_EMPTY_TEXT = re.compile(r'^[\s\W\d]*$|^\s*(?:import|export|const|let|var|function|return)\b|=>|&&|\|\||;\s*$')


def attribute_values_with_dynamic_flag(raw):
    """{name: {'value', 'dynamic'}} for markup attributes; `dynamic` is True for non-literal `{...}` values."""
    found = {}
    for match in QUOTED_OR_BRACED_ATTRIBUTE.finditer(raw):
        value = next(g for g in match.groups()[1:] if g is not None)
        dynamic = match.group(4) is not None and not re.fullmatch(r'''\s*(["'`])[^"'`]*\1\s*''', match.group(4))
        found[match.group(1)] = {'value': html.unescape(strip_quotes(value)), 'dynamic': dynamic}
    for flag in re.findall(r'(?:^|\s)(priority|async|defer|download|hidden)(?=\s|$|/)', raw):
        found.setdefault(flag, {'value': True, 'dynamic': False})
    return found


def literal_text(raw):
    """(literal text, expressions) with framework/template expressions removed; None if code-like."""
    value, expressions = raw, []
    for _ in range(4):
        found = EXPRESSION.findall(value)
        if not found:
            break
        expressions.extend(found)
        value = EXPRESSION.sub(' ', value)
    if '{' in value or '}' in value:
        return None, expressions
    return ' '.join(html.unescape(value).split()), [' '.join(e.split())[:200] for e in expressions[:5]]


def enclosing_tag(text, position):
    start = text.rfind('<', 0, position)
    match = re.match(r'<([A-Za-z][\w:.-]*)', text[start:start + 60]) if start >= 0 else None
    return match.group(1).lower() if match else None


def component_heading_level(name, attrs):
    for key in ('level', 'order'):
        value = str((attrs.get(key) or {}).get('value') or '')
        if re.fullmatch(r'[1-6]', value) and re.search(r'(?i)head|title', name):
            return int(value)
    for key in ('variant', 'as', 'component', 'tag', 'el', 'is'):
        value = str((attrs.get(key) or {}).get('value') or '')
        if re.fullmatch(r'[hH][1-6]', value):
            return int(value[1])
    return None


def markup_fragment_text(fragment):
    """Text of a markup fragment: tags and `{...}` expressions removed, entities unescaped, whitespace collapsed."""
    text = re.sub(r'<[^>]+>', ' ', fragment)
    text = re.sub(r'\{[^{}]*\}', ' ', text)
    return ' '.join(html.unescape(text).split())


def indexed_file_front_matter(index, path):
    """YAML or TOML front matter of an indexed file as a dict, or None when the file has none."""
    match = YAML_OR_TOML_FRONT_MATTER.match(index.files[path])
    if not match:
        return None
    body = match.group(1)
    data = {}
    if index.files[path].startswith('+++'):
        try:
            data = tomllib.loads(body)
        except tomllib.TOMLDecodeError:
            pass
    else:
        key = None
        for line in body.splitlines():
            item = re.match(r'^([\w-]+)\s*:\s*(.*)$', line)
            if item:
                key, value = item.group(1), item.group(2).strip()
                if value.startswith('[') and value.endswith(']'):
                    data[key] = [strip_quotes(v) for v in value[1:-1].split(',') if v.strip()]
                else:
                    data[key] = strip_quotes(value) if value else []
            elif key and re.match(r'^\s+-\s+', line) and isinstance(data.get(key), list):
                data[key].append(strip_quotes(re.sub(r'^\s+-\s+', '', line)))
    return index.evidence('front-matter', path, match.start(), match.end(), fields=data)


def local_asset(index, src):
    if not isinstance(src, str) or re.match(r'^(?:https?:)?//|^data:', src):
        return None
    clean = src.split('?')[0].lstrip('./')
    for candidate in (clean, 'public/' + clean, 'static/' + clean, 'src/' + clean, 'assets/' + clean):
        if candidate in index.assets:
            return {'path': candidate, **index.assets[candidate]}
    name = PurePosixPath(clean).name
    hits = [p for p in index.assets if p.endswith('/' + name) or p == name]
    return {'path': hits[0], 'match': 'by-file-name', **index.assets[hits[0]]} if len(hits) == 1 else None


def _head_tags(index, path, text, out):
    """<title>, <meta>, <link> and <html> tags."""
    for match in TITLE.finditer(text):
        out['title_tags'].append(index.evidence('title-tag', path, match.start(), match.end(), value=markup_fragment_text(match.group(1)),
                                                dynamic=bool(re.search(r'\{|<%|\{\{', match.group(1)))))
    for match in META.finditer(text):
        attrs = attribute_values_with_dynamic_flag(match.group(0))
        name = (attrs.get('name') or attrs.get('property') or attrs.get('http-equiv') or attrs.get('itemprop') or {}).get('value')
        if name or 'charset' in attrs:
            out['meta_tags'].append(index.evidence('meta-tag', path, match.start(), match.end(), name=name or 'charset',
                                                   value=(attrs.get('content') or attrs.get('charset') or {}).get('value'),
                                                   dynamic=(attrs.get('content') or {}).get('dynamic', False)))
    for match in LINK_TAG.finditer(text):
        attrs = attribute_values_with_dynamic_flag(match.group(0))
        rel = (attrs.get('rel') or {}).get('value')
        if rel:
            out['link_tags'].append(index.evidence('link-tag', path, match.start(), match.end(), rel=rel,
                                                   href=(attrs.get('href') or {}).get('value'),
                                                   hreflang=(attrs.get('hreflang') or attrs.get('hrefLang') or {}).get('value')))
    for match in HTML_OPENING_TAG.finditer(text):
        attrs = attribute_values_with_dynamic_flag(match.group(0))
        out['html_tags'].append(index.evidence('html-tag', path, match.start(), match.end(),
                                               lang=(attrs.get('lang') or {}).get('value')))


def _headings(index, path, text, language, out):
    """<h1>-<h6> tags, plus heading components outside Markdown/content files."""
    for match in HEADING.finditer(text):
        out['headings'].append(index.evidence('heading', path, match.start(), match.end(), level=int(match.group(1)),
                                              text=markup_fragment_text(match.group(2)), dynamic=bool(re.search(r'\{', match.group(2)))))
    if language not in CONTENT_LANGUAGES:
        for match in HEADING_COMPONENT.finditer(text):
            level = component_heading_level(match.group(1), attribute_values_with_dynamic_flag(match.group(2)))
            if level:
                out['headings'].append(index.evidence('heading', path, match.start(), match.end(), level=level,
                                                      text=markup_fragment_text(match.group(3)), dynamic=bool(re.search(r'\{', match.group(3))),
                                                      syntax='component', component=match.group(1)))


def _markdown_blocks(index, path, text, out):
    """Front matter, then Markdown headings and text lines outside code fences."""
    fm = indexed_file_front_matter(index, path)
    if fm:
        out['front_matter'].append(fm)
    body_start = YAML_OR_TOML_FRONT_MATTER.match(text).end() if YAML_OR_TOML_FRONT_MATTER.match(text) else 0
    in_fence, offset, count = False, 0, 0
    for line in text.splitlines(keepends=True):
        offset += len(line)
        start = offset - len(line)
        if start < body_start:
            continue
        if line.lstrip().startswith(('```', '~~~')):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        heading = MD_HEADING.match(line)
        if heading:
            out['headings'].append(index.evidence('heading', path, start, start + len(line), level=len(heading.group(1)),
                                                  text=markup_fragment_text(heading.group(2)), dynamic=False, syntax='markdown'))
        elif len(line.split()) >= 3 and not line.lstrip().startswith(('<', 'import ', 'export ', '|', '![')):
            if count < MAX_TEXT_BLOCKS_PER_FILE:
                count += 1
                out['text_blocks'].append(index.evidence('text', path, start, start + len(line),
                                                         text=markup_fragment_text(re.sub(r'[*_`>#-]+', ' ', MD_LINK.sub(r'\1', line))),
                                                         syntax='markdown'))


def _markup_text(index, path, text, out):
    """Visible text nodes in markup templates (one-word labels only inside label tags)."""
    count = 0
    for match in TEXT_NODE.finditer(text):
        if count >= MAX_TEXT_BLOCKS_PER_FILE:
            break
        value, expressions = literal_text(match.group(1))
        if not value or not re.search(r'[^\W\d_]', value) or CODE_LIKE_OR_EMPTY_TEXT.search(value):
            continue
        # One-word labels matter on links, buttons and headings; elsewhere they are mostly code noise.
        if len(value.split()) < 2 and enclosing_tag(text, match.start(1)) not in LABEL_TAGS:
            continue
        count += 1
        extra = {'has_expressions': True, 'expressions': expressions} if expressions else {'has_expressions': False}
        out['text_blocks'].append(index.evidence('text', path, match.start(1), match.end(1), text=value, syntax='markup', **extra))


def _links(index, path, text, out):
    """Anchor/router-link components, then Markdown links."""
    for match in ANCHOR.finditer(text):
        attrs = attribute_values_with_dynamic_flag(match.group(2))
        target = attrs.get('href') or attrs.get('to')
        if not target:
            continue
        href = target['value']
        out['links'].append(index.evidence('link', path, match.start(), match.end(), href=href, dynamic=target['dynamic'],
                                           anchor_text=markup_fragment_text(match.group(3) or ''), component=match.group(1),
                                           rel=(attrs.get('rel') or {}).get('value'), target=(attrs.get('target') or {}).get('value'),
                                           link_type=classify_href_without_hosts(href)))
    for match in MD_LINK.finditer(text):
        out['links'].append(index.evidence('link', path, match.start(), match.end(), href=match.group(2), dynamic=False,
                                           anchor_text=match.group(1), component='markdown', link_type=classify_href_without_hosts(match.group(2))))


def _media(index, path, text, out):
    """Image/video tags and components, then Markdown images, each with its image issues."""
    for match in MEDIA_ELEMENT_TAG.finditer(text):
        attrs = attribute_values_with_dynamic_flag(match.group(2))
        tag = match.group(1)
        src = (attrs.get('src') or attrs.get('srcSet') or attrs.get('srcset') or attrs.get('ngSrc') or {}).get('value')
        record = {'tag': tag, 'src': src, 'alt': (attrs['alt']['value'] if 'alt' in attrs else None),
                  'has_alt': 'alt' in attrs, 'width': (attrs.get('width') or {}).get('value'),
                  'height': (attrs.get('height') or {}).get('value'),
                  'loading': (attrs.get('loading') or {}).get('value'),
                  'priority': 'priority' in attrs or (attrs.get('fetchpriority') or {}).get('value') == 'high',
                  'responsive': any(k in attrs for k in ('srcset', 'srcSet', 'sizes')),
                  'fill': 'fill' in attrs, 'local_asset': local_asset(index, src)}
        if tag in {'img', 'Image', 'NuxtImg', 'StaticImage', 'enhanced:img'}:
            record['issues'] = image_issues(record)
        out['media'].append(index.evidence('media', path, match.start(), match.end(), **record))
    for match in MD_IMAGE.finditer(text):
        record = {'tag': 'markdown-image', 'src': match.group(2), 'alt': match.group(1), 'has_alt': bool(match.group(1)),
                  'width': None, 'height': None, 'loading': None, 'priority': False, 'responsive': False,
                  'fill': False, 'local_asset': local_asset(index, match.group(2))}
        record['issues'] = image_issues(record)
        out['media'].append(index.evidence('media', path, match.start(), match.end(), **record))


def analyze_page_inventory(index):
    metadata_skill = run_signal_profile(index, 'metadata')
    out = {key: [] for key in ('title_tags', 'meta_tags', 'link_tags', 'html_tags', 'headings', 'text_blocks',
                               'links', 'media', 'front_matter')}
    declared = []
    for path in index.templates():
        text, language = index.files[path], language_of(path)
        _head_tags(index, path, text, out)
        _headings(index, path, text, language, out)
        if language in CONTENT_LANGUAGES:
            _markdown_blocks(index, path, text, out)
        else:
            _markup_text(index, path, text, out)
        _links(index, path, text, out)
        _media(index, path, text, out)
    for record in records_of(metadata_skill, *metadata_skill['signals']):
        for match in DECLARED_FIELD.finditer(record.get('code', '')):
            declared.append({'field': match.group(1), 'value': ' '.join(match.group(3).split()),
                             'declared_in': record['id'], 'location': record['location']})
    description_found = any(m['name'] and m['name'].lower() in {'description', 'og:description'} for m in out['meta_tags']) \
        or any(d['field'] == 'description' for d in declared)
    if description_found:
        evaluate_gaps(metadata_skill, {'@literal:description'})
    has_h1 = any(h['level'] == 1 for h in out['headings'])
    content_skill = run_signal_profile(index, 'content', extra_found={'@heading:1'} if has_h1 else ())
    return {
        'metadata': {'title_tags': out['title_tags'], 'meta_tags': out['meta_tags'], 'link_tags': out['link_tags'],
                     'html_tags': out['html_tags'], 'declared_values': declared, 'apis': metadata_skill},
        'headings': out['headings'], 'text_blocks': out['text_blocks'], 'front_matter': out['front_matter'],
        'links': out['links'], 'media': out['media'], 'content_sources': content_skill,
        'data_content': data_file_prose_strings(index),
    }


# Inventoried href -> kind, first matching rule wins (no match -> 'internal'). Shares the action / fragment rules
# with page_value_extraction.classify_href_with_resources (href_kind_rules.py).
INVENTORY_HREF_KIND_RULES_IN_PRIORITY_ORDER = (
    HrefKindRule('dynamic', matches=lambda href: not isinstance(href, str)),
    ACTION_SCHEME_RULE,
    FRAGMENT_RULE,
    HrefKindRule('absolute', matches=lambda href: re.match(r'^(?:https?:)?//', href)),
)


def classify_href_without_hosts(href):
    """dynamic | action | fragment | absolute | internal for an inventoried href (no host check;
    INVENTORY_HREF_KIND_RULES_IN_PRIORITY_ORDER, no match -> internal)."""
    return href_kind(INVENTORY_HREF_KIND_RULES_IN_PRIORITY_ORDER, href) or 'internal'


def image_issues(record):
    issues = []
    if not record['has_alt']:
        issues.append('missing-alt')
    if not record['fill'] and not (record['width'] and record['height']) and record['tag'] != 'StaticImage':
        issues.append('missing-dimensions (CLS)')
    if not record['loading'] and not record['priority'] and record['tag'] in {'img', 'markdown-image'}:
        issues.append('no-loading-attribute')
    asset = record.get('local_asset') or {}
    if asset.get('size_bytes', 0) > LARGE_ASSET_BYTES:
        issues.append('large-local-file (' + str(asset['size_bytes'] // 1024) + ' KiB, LCP)')
    if isinstance(record['src'], str) and re.search(r'\.(?:png|jpe?g|gif|bmp)(?:$|\?)', record['src'], re.I):
        issues.append('legacy-format (consider webp/avif)')
    return issues


def data_file_prose_strings(index, limit=400):
    """Prose-like string values in JSON/YAML data files (candidate page copy)."""
    records = []
    pattern = re.compile(r'''^\s*["']?([\w-]+)["']?\s*:\s*(["'])((?:(?!\2).){20,})\2''', re.M)
    for path in index.paths(languages={'json', 'yaml'}, exclude_docs=True):
        if 'content-data' not in file_roles(path) or path.endswith(('package.json', 'package-lock.json', 'tsconfig.json', 'composer.json', 'composer.lock', 'skills-lock.json')) or 'locale' in path:
            continue
        for match in pattern.finditer(index.files[path]):
            if len(match.group(3).split()) >= 4 and len(records) < limit:
                records.append(index.evidence('data-text', path, match.start(), match.end(),
                                              key=match.group(1), text=match.group(3)))
    return records


class PageInventoryTool:
    """Tool: per-file tag inventory (title/meta, headings, text, links, images, media, data content)."""

    name = 'page_inventory'

    def analyze(self, index):
        return analyze_page_inventory(index)
