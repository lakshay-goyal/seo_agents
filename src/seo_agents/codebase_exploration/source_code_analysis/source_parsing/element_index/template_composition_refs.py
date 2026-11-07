"""Composition references in template files (includes, sections, partials, layouts, extends, get_template_part ...) as `refs` rows."""

from __future__ import annotations

import re

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.markdown_parser import YAML_OR_TOML_FRONT_MATTER_SAME_FENCES


TEMPLATE_REFS = [
    # (languages or None for all markup, regex with group 'spec', kind)
    ({'liquid'}, re.compile(r'''\{%-?\s*(?:render|include)\s+['"](?P<spec>[^'"]+)['"]'''), 'liquid-snippet'),
    ({'liquid'}, re.compile(r'''\{%-?\s*section\s+['"](?P<spec>[^'"]+)['"]'''), 'liquid-section'),
    ({'liquid'}, re.compile(r'''\{%-?\s*sections\s+['"](?P<spec>[^'"]+)['"]'''), 'liquid-section-group'),
    ({'liquid'}, re.compile(r'''\{%-?\s*layout\s+['"](?P<spec>[^'"]+)['"]'''), 'liquid-layout'),
    ({'liquid', 'html', 'markdown'}, re.compile(r'''\{%-?\s*include(?:_relative)?\s+(?P<spec>[\w./\-]+\.\w+)'''), 'jekyll-include'),
    ({'jinja', 'twig', 'nunjucks', 'html', 'liquid'}, re.compile(r'''\{%-?\s*(?:extends|include|import|from|embed)\s+['"](?P<spec>[^'"]+)['"]'''), 'template-include'),
    ({'php'}, re.compile(r'''\bget_(?P<fn>header|footer|sidebar|searchform)\s*\(\s*(?:['"](?P<spec>[^'"]*)['"])?'''), 'wp-part'),
    ({'php'}, re.compile(r'''\bget_template_part\s*\(\s*['"](?P<spec>[^'"]+)['"](?:\s*,\s*['"](?P<name>[^'"]+)['"])?'''), 'wp-template-part'),
    ({'php'}, re.compile(r'''\b(?:include|require)(?:_once)?\s*\(?\s*(?:__DIR__\s*\.\s*|get_template_directory\(\)\s*\.\s*|get_stylesheet_directory\(\)\s*\.\s*)?['"](?P<spec>[^'"]+\.php)['"]'''), 'php-include'),
    ({'php'}, re.compile(r'''\blocate_template\s*\(\s*(?:array\(\s*)?['"](?P<spec>[^'"]+)['"]'''), 'php-include'),
    ({'php'}, re.compile(r'''<!--\s*wp:template-part\s*\{[^}]*"slug"\s*:\s*"(?P<spec>[^"]+)"'''), 'wp-block-part'),
    ({'html'}, re.compile(r'''<!--\s*wp:template-part\s*\{[^}]*"slug"\s*:\s*"(?P<spec>[^"]+)"'''), 'wp-block-part'),
    ({'html'}, re.compile(r'''<!--\s*wp:pattern\s*\{[^}]*"slug"\s*:\s*"(?P<spec>[^"]+)"'''), 'wp-pattern'),
    ({'php'}, re.compile(r'''@(?:extends|include|includeIf|includeWhen|component|each)\s*\(\s*['"](?P<spec>[^'"]+)['"]'''), 'blade-include'),
    ({'php'}, re.compile(r'''<x-(?P<spec>[\w.\-:]+)'''), 'blade-component'),
    ({'erb'}, re.compile(r'''\brender\s*\(?\s*(?:partial:\s*)?['"](?P<spec>[^'"]+)['"]'''), 'rails-partial'),
    ({'ejs'}, re.compile(r'''\binclude\s*\(\s*['"](?P<spec>[^'"]+)['"]'''), 'ejs-include'),
    ({'handlebars'}, re.compile(r'''\{\{>\s*['"]?(?P<spec>[\w./\-]+)'''), 'hbs-partial'),
    ({'handlebars'}, re.compile(r'''\{\{!<\s*(?P<spec>[\w./\-]+)'''), 'hbs-layout'),
    ({'html', 'go-template'}, re.compile(r'''\{\{-?\s*partial(?:Cached)?\s+"(?P<spec>[^"]+)"'''), 'hugo-partial'),
    ({'html', 'go-template'}, re.compile(r'''\{\{-?\s*template\s+"(?P<spec>[^"]+)"'''), 'go-template'),
    ({'razor'}, re.compile(r'''(?:@await\s+Html\.PartialAsync|@Html\.Partial|<partial\s+name=)\s*\(?\s*"(?P<spec>[^"]+)"'''), 'razor-partial'),
    ({'razor'}, re.compile(r'''\bLayout\s*=\s*"(?P<spec>[^"]+)"'''), 'razor-layout'),
]
FRONT_MATTER_LAYOUT = re.compile(r'(?m)^layout:\s*["\']?([\w./\-]+)')


def template_refs(file, source, language, refs):
    for languages, regex, kind in TEMPLATE_REFS:
        if languages and language not in languages:
            continue
        for match in regex.finditer(source):
            spec = match.groupdict().get('spec') or ''
            extra = {key: value for key, value in match.groupdict().items() if key not in {'spec'} and value}
            refs.append({'file': file, 'line': source.count('\n', 0, match.start()) + 1, 'kind': kind, 'spec': spec, **extra})
    fm = YAML_OR_TOML_FRONT_MATTER_SAME_FENCES.match(source)
    if fm:
        layout = FRONT_MATTER_LAYOUT.search(fm.group(2))
        if layout:
            refs.append({'file': file, 'line': fm.group(2)[:layout.start()].count('\n') + 2, 'kind': 'front-matter-layout', 'spec': layout.group(1)})
