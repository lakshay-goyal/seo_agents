"""Find where to ADD a missing value: head tags (title, description, canonical, og:*) and body content (H1, intro, FAQ).

Every target is a real insertion point (file + line + col + position relative to an anchor) for the
detected stack, with a `scope` saying whether the edit affects one route, a shared layout or the whole shell.
"""

from __future__ import annotations

import re

from seo_agents.codebase_exploration.source_code_analysis.source_text_scanning.start_tag_end_scanner import StartTagEndScanner

HEAD_CLOSE = re.compile(r'</head\s*>', re.I)
HEAD_BLOCK = re.compile(r'''\{%-?\s*block\s+(?:extra_?head|head(?:_extra)?|meta|extrahead|seo|title)\b[^%]*%\}|@section\s*\(\s*['"](?:head|meta|seo|title)['"]\s*\)|@push\s*\(\s*['"](?:head|meta|seo)['"]\s*\)|\{\{-?\s*define\s+"(?:head|meta)"\s*-?\}\}''')
SPA_FAMILIES = {'react-spa', 'vue-spa', 'svelte-spa', 'preact-spa', 'solid-spa', 'angular', 'spa'}
CMS_FAMILIES = {'shopify-theme', 'wordpress-theme', 'wordpress-block-theme', 'ghost-theme', 'drupal', 'magento'}
CONTENT_SUFFIXES = ('.md', '.markdown', '.mdx')


def line_col(source, offset):
    line = source.count('\n', 0, offset) + 1
    return line, offset - (source.rfind('\n', 0, offset) + 1)


def after_imports(source):
    """(line, col) just after the last top-level import statement, or None when the file has none."""
    last, in_import = None, False
    for number, line in enumerate(source.splitlines(), 1):
        stripped = line.strip()
        if not in_import and re.match(r'import\b', stripped):
            in_import = True
        if in_import:
            if re.search(r'''(?:from\s+)?["'][^"']+["']\s*;?\s*$''', stripped) or re.match(r'''import\s+["']''', stripped):
                in_import, last = False, (number, len(line))
        elif stripped and not stripped.startswith(('//', '/*', '*', "'use ", '"use ')):
            if last is not None:
                break
    return last


def insertion_target(kind, file, line, col, position, anchor, scope, recipe):
    return {'kind': kind, 'file': file, 'line': line, 'col': col, 'position': position, 'anchor': anchor,
            'scope': scope, 'recipe': recipe}


def api_target(source, file, regex, anchor, recipe):
    """Existing metadata declaration -> insert inside it; else after imports; else at file start."""
    match = re.search(regex, source, re.M)
    if match:
        line, col = line_col(source, match.start())
        return insertion_target('add', file, line, col, 'inside-start', anchor, 'route', recipe)
    imports = after_imports(source)
    if imports:
        return insertion_target('add', file, imports[0], imports[1], 'after', 'last import', 'route', recipe)
    return insertion_target('add', file, 1, 0, 'before', 'start-of-file', 'route', recipe)


def front_matter_target(source, file):
    match = re.match(r'\A(---|\+\+\+)\s*\n.*?\n(\1)\s*(?:\n|\Z)', source, re.S)
    if match:
        line, col = line_col(source, match.start(2))
        return insertion_target('markdown', file, line, col, 'before', match.group(1), 'route', 'add the key to the page front matter')
    return insertion_target('markdown', file, 1, 0, 'before', 'start-of-file', 'route', 'add a front matter block (---) with the key')


def head_close_target(ctx, files, kind, scope_of, recipe):
    for file in files:
        source = ctx.files.get(file, '')
        match = HEAD_CLOSE.search(source)
        if match:
            line, col = line_col(source, match.start())
            return insertion_target(kind, file, line, col, 'before', '</head>', scope_of(file), recipe)
    return None


def add_location(ctx, page, resolver):
    """Where to ADD a missing head value (title, description, canonical, og:*, JSON-LD) for this stack.

    Always a real insertion point (file + line + col + position relative to an anchor), never a
    `line: 1` placeholder. `scope` says who else is affected: `route` (this page only), `layout`
    (pages sharing the layout) or `shell` (every route: SPA index.html, theme.liquid, header.php).
    Tries HEAD_ADD_LOCATION_STEPS_IN_PRIORITY_ORDER (one per stack / fallback); a step returns None to pass.
    """
    request = HeadAddLocationRequest(ctx, page, resolver)
    for step in HEAD_ADD_LOCATION_STEPS_IN_PRIORITY_ORDER:
        target = step(request)
        if target is not None:
            return target
    return {'kind': 'add', 'file': request.template or None, 'line': None, 'col': None, 'position': 'unknown', 'anchor': None,
            'scope': 'route', 'recipe': 'no <head> or head API found in the composition; locate the document shell manually',
            'verify': 'unresolved'}


class HeadAddLocationRequest:
    """The page being asked about: stack (fingerprint primary), template file and source, composition, page files."""

    def __init__(self, ctx, page, resolver):
        self.ctx = ctx
        self.primary = ctx.fingerprint.get('primary') or ''
        self.template = page.get('template') or ''
        self.source = ctx.files.get(self.template, '')
        self.composition = list(resolver.composition)
        self.page_files = resolver.page_files

    def scope_of(self, file):
        """route (this page only) | shell (every route) | layout (pages sharing the file)."""
        if file == self.template or (file in self.page_files and len(self.ctx.file_pages.get(file, [])) <= 1):
            return 'route'
        if file in self.ctx.shells or self.primary in SPA_FAMILIES or file.endswith(('index.html', 'app.html')):
            return 'shell'
        return 'layout'

    @property
    def head_close_recipe(self):
        if self.primary in SPA_FAMILIES:
            return ('shared SPA shell: per-route values need prerendering (vite-ssg/Vike/react-snap) or a runtime head manager '
                    '(react-helmet-async / @unhead / Angular Title+Meta) in the route component; a static tag here applies to every route')
        return 'tags before </head>'


def _content_front_matter(request):
    """Markdown / MDX page: the page front matter."""
    if request.template.endswith(CONTENT_SUFFIXES):
        return front_matter_target(request.source, request.template)
    return None


def _next_app_router_metadata(request):
    if request.primary == 'next' and re.search(r'(?:^|/)app/', request.template):
        return api_target(request.source, request.template, r'^export\s+(?:const\s+metadata\b|(?:async\s+)?function\s+generateMetadata\b)',
                          'export const metadata', 'export const metadata: Metadata = { title, description, alternates: { canonical }, openGraph }')
    return None


def _next_pages_head(request):
    if request.primary == 'next':
        template, source = request.template, request.source
        head = next((e for e in request.ctx.by_file.get(template, []) if e['tag'] == 'Head'), None)
        if head is not None:
            return insertion_target('add', template, head['line'], head.get('col', 0), 'inside-start', '<Head>', 'route', '<meta> / <link> children of next/head <Head>')
        return api_target(source, template, r'^import\s+Head\b', 'import Head', "import Head from 'next/head' and render <Head> in the page")
    return None


def _remix_meta_export(request):
    if request.primary == 'remix':
        return api_target(request.source, request.template, r'^export\s+(?:const|function|let)\s+meta\b', 'export const meta', 'export const meta: MetaFunction = () => [...]')
    return None


def _gatsby_head_export(request):
    if request.primary == 'gatsby':
        return api_target(request.source, request.template, r'^export\s+(?:const|function)\s+Head\b', 'export const Head', 'export const Head = () => <><title/>...</>')
    return None


def _nuxt_seo_meta(request):
    template, source = request.template, request.source
    if request.primary == 'nuxt' and template.endswith('.vue'):
        match = re.search(r'\b(?:useSeoMeta|useHead|useServerSeoMeta)\s*\(', source) or re.search(r'<script\b[^>]*\bsetup\b[^>]*>', source)
        if match:
            line, col = line_col(source, match.end() if match.group(0).startswith('<script') else match.start())
            position = 'after' if match.group(0).startswith('<script') else 'inside-start'
            return insertion_target('add', template, line, col, position, match.group(0)[:40], 'route', 'useSeoMeta({ title, description, ogTitle, ... })')
        tpl = re.search(r'<template\b', source)
        line, col = line_col(source, tpl.start()) if tpl else (1, 0)
        return insertion_target('add', template, line, col, 'before', '<template>', 'route', '<script setup>useSeoMeta({ ... })</script>')
    return None


def _sveltekit_head(request):
    template, source = request.template, request.source
    if request.primary == 'sveltekit' and template.endswith('.svelte'):
        head = next((e for e in request.ctx.by_file.get(template, []) if e['tag'] == 'svelte:head'), None)
        if head is not None:
            return insertion_target('add', template, head['line'], head.get('col', 0), 'inside-start', '<svelte:head>', 'route', 'tags inside <svelte:head>')
        close = re.search(r'</script>', source)
        line, col = line_col(source, close.end()) if close else (1, 0)
        return insertion_target('add', template, line, col, 'after' if close else 'before', '</script>' if close else 'start-of-file', 'route',
                                '<svelte:head><title>...</title><meta name="description" ...></svelte:head>')
    return None


def _astro_head(request):
    """Astro page: its own </head>, else the front-matter fence (props for the layout); else pass."""
    template, source = request.template, request.source
    if request.primary == 'astro' and template.endswith('.astro'):
        own = head_close_target(request.ctx, [template], 'add', request.scope_of, 'tags before </head>')
        if own:
            return own
        fm = re.match(r'\A\s*---\n.*?\n(---)', source, re.S)
        if fm:
            line, col = line_col(source, fm.start(1))
            return insertion_target('add', template, line, col, 'before', '---', 'route', 'pass title/description props to the layout component')
    return None


def _cms_theme_head(request):
    """CMS theme: </head> in the template, its layouts or the theme shells (platform SEO fields first)."""
    if request.primary in CMS_FAMILIES:
        found = head_close_target(request.ctx, [request.template] + request.composition[::-1] + sorted(request.ctx.shells), 'cms', request.scope_of,
                                  'platform SEO fields first; otherwise tags before </head> (affects every page using it)')
        if found:
            return found
    return None


def _template_head_block(request):
    """Django/Jinja/Twig/Blade/Hugo child template that already overrides a head block."""
    block = HEAD_BLOCK.search(request.source)
    if block:
        line, col = line_col(request.source, block.end())
        return insertion_target('add', request.template, line, col, 'after', block.group(0)[:40], 'route', 'tags inside the head block override')
    return None


def _document_head_close(request):
    """</head> in the template, then its layouts (innermost first), then the shells."""
    template, composition = request.template, request.composition
    ordered = [template] + [f for f in composition[::-1] if f != template] + [f for f in sorted(request.ctx.shells) if f not in composition]
    return head_close_target(request.ctx, ordered, 'add', request.scope_of, request.head_close_recipe) or None


def _spa_after_imports(request):
    """SPA route component without a document: after its last import."""
    if request.primary in SPA_FAMILIES and request.source:
        imports = after_imports(request.source)
        if imports:
            return insertion_target('add', request.template, imports[0], imports[1], 'after', 'last import', 'route', request.head_close_recipe)
    return None


# Chain of Responsibility: per-stack head insertion points, first step that answers wins (the former if-chain order).
HEAD_ADD_LOCATION_STEPS_IN_PRIORITY_ORDER = (
    _content_front_matter,
    _next_app_router_metadata,
    _next_pages_head,
    _remix_meta_export,
    _gatsby_head_export,
    _nuxt_seo_meta,
    _sveltekit_head,
    _astro_head,
    _cms_theme_head,
    _template_head_block,
    _document_head_close,
    _spa_after_imports,
)


def tag_end(source, line, col):
    """(line, col) just after the start tag that begins at (line, col); quotes and {} are skipped (4000-char window)."""
    lines = source.splitlines(keepends=True)
    if not 0 < line <= len(lines):
        return None
    offset = sum(len(l) for l in lines[:line - 1]) + col
    scanner = StartTagEndScanner(source, offset, min(len(source), offset + 4000),
                                 backslash_escapes=False, brace_depth_floor_at_zero=False)
    after_tag = scanner.index_after_tag_end()
    return None if after_tag is None else line_col(source, after_tag)


def body_add_location(ctx, page, composition, page_files, elements, in_head):
    """Where to ADD body content (H1, intro/direct answer, FAQ) for this page: inside the page's own
    <main>/<article> or root element, never in <head>; front matter-driven pages get the content file."""
    template = page.get('template') or ''
    source = ctx.files.get(template, '')
    if template.endswith(CONTENT_SUFFIXES):
        match = re.match(r'\A(---|\+\+\+)\s*\n.*?\n\1[ \t]*\n?', source, re.S)
        line = source.count('\n', 0, match.end()) + 1 if match else 1
        return insertion_target('markdown', template, line, 0, 'before', 'body start', 'route', 'markdown body (first lines after front matter)')
    skip = {'html', 'head', 'title', 'meta', 'link', 'script', 'style', 'template', 'svelte:head', 'Head', 'Helmet', 'noscript', '#fragment'}
    own = [e for e in elements if e['file'] in page_files and e['id'] not in in_head and e['tag'] not in skip
           and e['kind'] != 'component' and not e.get('in_loop')]
    url = page.get('url') or ''
    routed = []
    for e in elements:  # pathname-switch / conditional routing: the element rendered for this URL
        if e['file'] in page_files and e.get('condition') and e.get('branch') == 'then' and \
                re.search(r'''["'`]''' + re.escape(url) + r'''["'`]''', e['condition']):
            if e['kind'] == 'component' and e.get('component_fn_ref'):
                roots = sorted((r for r in ctx.by_file.get(e['file'], []) if r.get('component_fn') == e['component_fn_ref']
                                and r['tag'] not in skip and r['kind'] != 'component' and not r.get('in_loop')),
                               key=lambda r: (r['line'], r.get('col', 0)))
                routed.extend(roots[:1])
            elif e['kind'] != 'component':
                routed.append(e)
    for pool in (routed, [e for e in own if e['tag'].lower() in {'main', 'article'}],
                 [e for e in own if e['tag'].lower() == 'body'], [e for e in own if not e.get('parent')]):
        if pool:
            chosen = pool[0]
            end = tag_end(ctx.files.get(chosen['file'], ''), chosen['line'], chosen.get('col', 0))
            if end:
                # an element selected by this URL's route condition renders only here, even in a shared file
                shared = pool is not routed and (chosen.get('shared') or len(ctx.file_pages.get(chosen['file'], [])) > 1)
                return insertion_target('add', chosen['file'], end[0], end[1], 'after', '<' + chosen['tag'] + '>',
                              'layout' if shared else 'route', 'insert body content (H1 first) as the first child')
    return {'kind': 'add', 'file': template or None, 'line': None, 'col': None, 'position': 'unknown', 'anchor': None,
            'scope': 'route', 'recipe': 'no page-owned body element found', 'verify': 'unresolved'}
