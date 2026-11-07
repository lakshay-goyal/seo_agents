"""Hosting and framework redirect/rewrite rules and response headers parsed from config files (pure text parsing).

redirect_rules() reads every config file listed in REDIRECT_PARSERS_BY_FILE_PATTERN (in order): Netlify `_redirects`,
netlify.toml, vercel/netlify/firebase/staticwebapp JSON, Apache / nginx (SERVER_CONFIG_DIRECTIVE_RULES_IN_PRIORITY_ORDER,
first matching directive wins), JS framework configs (JS_CONFIG_REDIRECT_PARSERS_IN_ORDER: Next, Nuxt, Astro, Gatsby)
and Hugo / Jekyll front-matter aliases. Every rule becomes one row `{from, to, status, kind: redirect|rewrite, file, line}`. Rewrites (internal,
URL unchanged) are never reported as redirects. Header rows are `{for, name, value, file, line?}`.
Catch-all host rewrites (every unknown URL -> the app shell; soft-404 risk) are found separately by
catch_all_rewrites() through CATCH_ALL_REWRITE_RULES_IN_PRIORITY_ORDER: one rule per host config (vercel.json,
Netlify, .htaccess, nginx, firebase.json / static.json); the first matching rule reads the file.
"""

from collections.abc import Callable
from dataclasses import dataclass
import json
from pathlib import PurePosixPath
import re
import tomllib

from seo_agents.codebase_exploration.source_code_analysis.page_content.page_inventory import YAML_OR_TOML_FRONT_MATTER
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule


def line_number(text, offset):
    return text.count('\n', 0, offset) + 1


def _rule(kind, source, target, status, path, line, **extra):
    return {'from': source, 'to': target, 'status': status, 'kind': kind, 'file': path, 'line': line,
            **{k: v for k, v in extra.items() if v is not None}}


def _find_line(text, needle):
    position = text.find(needle) if needle else -1
    return line_number(text, position) if position >= 0 else None


def _redirects_file(index, path):
    """Netlify / Cloudflare Pages `_redirects`: `from to [status][!]`; 200 = rewrite."""
    rules = []
    for number, line in enumerate(index.lines(path), 1):
        parts = line.split('#', 1)[0].split()
        if len(parts) < 2:
            continue
        status_token = next((p for p in parts[2:] if re.fullmatch(r'\d{3}!?', p)), None)
        status = int(status_token.rstrip('!')) if status_token else 301
        kind = 'rewrite' if status in {200} else 'redirect' if 300 <= status < 400 else 'rewrite'
        rules.append(_rule(kind, parts[0], parts[1], status, path, number,
                           force=True if status_token and status_token.endswith('!') else None))
    return rules


def _netlify_toml(index, path):
    text = index.files[path]
    try:
        document = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, ValueError):
        return []
    rules = []
    for entry in document.get('redirects', []) or []:
        if not isinstance(entry, dict):
            continue
        status = int(entry.get('status') or 301)
        kind = 'redirect' if 300 <= status < 400 else 'rewrite'
        rules.append(_rule(kind, entry.get('from'), entry.get('to'), status, path,
                           _find_line(text, str(entry.get('from'))), force=entry.get('force')))
    return rules


def _json_hosting(index, path):
    text = index.files[path]
    try:
        document = json.loads(text)
    except ValueError:
        return []
    if not isinstance(document, dict):
        return []
    rules = []
    name = path.rsplit('/', 1)[-1]
    hosting = document.get('hosting', document) if name == 'firebase.json' else document
    if isinstance(hosting, list):  # firebase multi-site
        hosting = hosting[0] if hosting and isinstance(hosting[0], dict) else {}
    if not isinstance(hosting, dict):
        return []
    for entry in hosting.get('redirects', []) or []:
        if not isinstance(entry, dict):
            continue
        source = entry.get('source') or entry.get('src')
        if name == 'firebase.json':
            status = int(entry.get('type') or 301)
        elif entry.get('statusCode'):
            status = int(entry['statusCode'])
        else:  # vercel.json: `permanent` defaults to true -> 308
            status = 307 if entry.get('permanent') is False else 308
        rules.append(_rule('redirect', source, entry.get('destination') or entry.get('dest'), status, path,
                           _find_line(text, json.dumps(source) if source else None)))
    for entry in hosting.get('rewrites', []) or []:
        if not isinstance(entry, dict):
            continue
        source = entry.get('source') or entry.get('src')
        target = entry.get('destination') or entry.get('dest') or (entry.get('function') and 'function:' + str(entry['function']))
        rules.append(_rule('rewrite', source, target, 200, path, _find_line(text, json.dumps(source) if source else None)))
    for entry in hosting.get('routes', []) or []:  # vercel legacy routes / Azure Static Web Apps
        if not isinstance(entry, dict):
            continue
        source = entry.get('src') or entry.get('route')
        status = entry.get('status') or entry.get('statusCode')
        target = entry.get('dest') or entry.get('redirect') or entry.get('rewrite') or (entry.get('headers') or {}).get('Location')
        if not target:
            continue
        is_redirect = bool(entry.get('redirect')) or (status and 300 <= int(status) < 400)
        rules.append(_rule('redirect' if is_redirect else 'rewrite', source, target,
                           int(status) if status else (302 if is_redirect else 200), path,
                           _find_line(text, json.dumps(source) if source else None)))
    fallback = (document.get('navigationFallback') or {}).get('rewrite') if isinstance(document.get('navigationFallback'), dict) else None
    if fallback:
        rules.append(_rule('rewrite', '/*', fallback, 200, path, _find_line(text, 'navigationFallback')))
    return rules


def _location_block(match, location, path, number):
    """nginx `location /path {`: later `return 30x` lines redirect FROM this location (no row of its own)."""
    return match.group(1), []


def _redirect_permanent(match, location, path, number):
    """Apache `RedirectPermanent from to` -> a 301 redirect."""
    return location, [_rule('redirect', match.group(1), match.group(2), 301, path, number)]


def _redirect_or_redirect_match(match, location, path, number):
    """Apache `Redirect[Match] [permanent|temp|seeother|gone|NNN] from to` -> a redirect (default 302)."""
    token = match.group(1) or 'temp'
    status = {'permanent': 301, 'temp': 302, 'seeother': 303, 'gone': 410}.get(token) or int(token)
    return location, [_rule('redirect', match.group(2), match.group(3), status, path, number)]


def _apache_rewrite_rule(match, location, path, number):
    """Apache `RewriteRule from to [flags]`: a redirect only with an [R] / [R=NNN] flag, else a rewrite (200)."""
    flags = match.group(3) or ''
    redirect = re.search(r'(?:^|,)\s*R(?:=(\d{3}))?\s*(?:,|$)', flags)
    return location, [_rule('redirect' if redirect else 'rewrite', match.group(1), match.group(2),
                            int(redirect.group(1) or 302) if redirect else 200, path, number)]


def _nginx_return(match, location, path, number):
    """nginx `return 30x target;` inside a location block -> a redirect from that location."""
    return location, [_rule('redirect', location, match.group(2), int(match.group(1)), path, number)]


def _nginx_rewrite(match, location, path, number):
    """nginx `rewrite from to [permanent|redirect|last|break];`: a redirect for permanent / redirect flags or an
    absolute target, else a rewrite (200)."""
    flag = match.group(3)
    kind = 'redirect' if flag in {'permanent', 'redirect'} or match.group(2).startswith(('http://', 'https://')) else 'rewrite'
    status = 301 if flag == 'permanent' else 302 if kind == 'redirect' else 200
    return location, [_rule(kind, match.group(1), match.group(2), status, path, number)]


@dataclass(frozen=True)
class ServerConfigDirectiveRule:
    """One Apache / nginx directive: its line pattern and what a matching line yields.

    pattern                 matched with re.match against the comment-stripped line
    required_group          when set, a match counts only if this group is non-empty (else later rules are tried)
    apply(match, location, path, line) -> (current nginx location, rule rows for this line)"""

    name: str
    pattern: re.Pattern
    apply: Callable[[re.Match, object, str, int], tuple]
    required_group: int | None = None

    def matches(self, stripped):
        """The re.Match when this directive handles the line, else None."""
        match = self.pattern.match(stripped)
        if match and self.required_group is not None and not match.group(self.required_group):
            return None
        return match


# First matching rule handles the line (the old if/continue ladder, same order); no match = the line is ignored.
SERVER_CONFIG_DIRECTIVE_RULES_IN_PRIORITY_ORDER = (
    ServerConfigDirectiveRule('nginx location block', re.compile(r'location\s+(?:[=~^*]+\s*)?(\S+)\s*\{'), _location_block),
    ServerConfigDirectiveRule('apache RedirectPermanent', re.compile(r'RedirectPermanent\s+(\S+)\s+(\S+)'), _redirect_permanent),
    ServerConfigDirectiveRule('apache Redirect / RedirectMatch',
                              re.compile(r'Redirect(?:Match)?\s+(?:(permanent|temp|seeother|gone|\d{3})\s+)?(\S+)(?:\s+(\S+))?'),
                              _redirect_or_redirect_match, required_group=3),
    ServerConfigDirectiveRule('apache RewriteRule', re.compile(r'RewriteRule\s+(\S+)\s+(\S+)(?:\s+\[([^\]]*)\])?'), _apache_rewrite_rule),
    ServerConfigDirectiveRule('nginx return 30x', re.compile(r'return\s+(30[12378])\s+(\S+?);?$'), _nginx_return),
    ServerConfigDirectiveRule('nginx rewrite', re.compile(r'rewrite\s+(\S+)\s+(\S+?)(?:\s+(permanent|redirect|last|break))?\s*;'),
                              _nginx_rewrite),
)


def _server_config(index, path):
    """Apache .htaccess and nginx: only real redirects count; RewriteRule without [R] is a rewrite.

    Each non-empty line goes through SERVER_CONFIG_DIRECTIVE_RULES_IN_PRIORITY_ORDER; the first matching rule wins."""
    rules, location = [], None
    for number, line in enumerate(index.lines(path), 1):
        stripped = line.split('#', 1)[0].strip()
        if not stripped:
            continue
        rule = first_matching_rule(SERVER_CONFIG_DIRECTIVE_RULES_IN_PRIORITY_ORDER, stripped)
        if rule is not None:
            location, rows = rule.apply(rule.matches(stripped), location, path, number)
            rules.extend(rows)
    return rules


JS_RULE = re.compile(r'''source\s*:\s*["'`]([^"'`]+)["'`][\s\S]{0,300}?destination\s*:\s*["'`]([^"'`]+)["'`]''')


def _next_style_redirect_and_rewrite_functions(index, path):
    """next.config `redirects()` / `rewrites()` (also `redirects: async () =>`): {source, destination} pairs;
    redirects default to 308 (307 with `permanent: false`), rewrites are 200. Scanned in every JS config file."""
    text, rules = index.files[path], []
    for function in ('redirects', 'rewrites'):
        for match in re.finditer(r'\b(?:async\s+)?' + function + r'\s*(?:\(\s*\)|:\s*(?:async\s*)?\(\s*\)\s*=>)\s*\{?', text):
            end = index.block_end(path, match.end() - 1) if text[match.end() - 1:match.end()] == '{' else min(len(text), match.end() + 5000)
            body = text[match.end():end]
            for rule in JS_RULE.finditer(body):
                tail = body[rule.end():rule.end() + 160].split('}', 1)[0]
                if function == 'rewrites':
                    rules.append(_rule('rewrite', rule.group(1), rule.group(2), 200, path, line_number(text, match.end() + rule.start())))
                    continue
                code = re.search(r'statusCode\s*:\s*(\d{3})', tail)
                permanent = re.search(r'permanent\s*:\s*(true|false)', tail)
                status = int(code.group(1)) if code else 307 if permanent and permanent.group(1) == 'false' else 308
                rules.append(_rule('redirect', rule.group(1), rule.group(2), status, path,
                                   line_number(text, match.end() + rule.start())))
    return rules


def _nuxt_route_rules(index, path):
    """nuxt.config `routeRules`: `'/x': {redirect: '/y'}` or `{redirect: {to, statusCode}}` (default 307) and
    `{proxy: '...'}` rewrites."""
    text, rules = index.files[path], []
    rules_match = re.search(r'\brouteRules\s*:\s*\{', text)
    if rules_match:
        body = text[rules_match.end():index.block_end(path, rules_match.end() - 1)]
        for entry in re.finditer(r'''['"`]([^'"`]+)['"`]\s*:\s*\{[^{}]*?\bredirect\s*:\s*(?:['"`]([^'"`]+)['"`]|\{([^{}]*)\})''', body):
            target, status = entry.group(2), 307
            if entry.group(3):
                to = re.search(r'''to\s*:\s*['"`]([^'"`]+)''', entry.group(3))
                code = re.search(r'statusCode\s*:\s*(\d{3})', entry.group(3))
                target, status = (to.group(1) if to else None), int(code.group(1)) if code else 307
            rules.append(_rule('redirect', entry.group(1), target, status, path, line_number(text, rules_match.end() + entry.start())))
        for entry in re.finditer(r'''['"`]([^'"`]+)['"`]\s*:\s*\{[^{}]*?\bproxy\s*:\s*['"`]([^'"`]+)''', body):
            rules.append(_rule('rewrite', entry.group(1), entry.group(2), 200, path, line_number(text, rules_match.end() + entry.start())))
    return rules


def _astro_redirects(index, path):
    """astro.config `redirects: {'/x': '/y'}` or `{'/x': {destination, status}}` (default 301)."""
    text, rules = index.files[path], []
    block = re.search(r'\bredirects\s*:\s*\{', text)
    if block:
        body = text[block.end():index.block_end(path, block.end() - 1)]
        for entry in re.finditer(r'''['"`]([^'"`]+)['"`]\s*:\s*(?:['"`]([^'"`]+)['"`]|\{([^{}]*)\})''', body):
            target, status = entry.group(2), 301
            if entry.group(3):
                to = re.search(r'''destination\s*:\s*['"`]([^'"`]+)''', entry.group(3))
                code = re.search(r'status\s*:\s*(\d{3})', entry.group(3))
                target, status = (to.group(1) if to else None), int(code.group(1)) if code else 301
            rules.append(_rule('redirect', entry.group(1), target, status, path, line_number(text, block.end() + entry.start())))
    return rules


def _gatsby_create_redirect_calls(index, path):
    """gatsby-node `createRedirect({fromPath, toPath, isPermanent, statusCode})` (301 permanent, else 302).
    Scanned in every JS config file."""
    text, rules = index.files[path], []
    for call in re.finditer(r'\bcreateRedirect\s*\(\s*\{', text):
        body = text[call.end():index.block_end(path, call.end() - 1)]
        source = re.search(r'''fromPath\s*:\s*['"`]([^'"`]+)''', body)
        target = re.search(r'''toPath\s*:\s*['"`]([^'"`]+)''', body)
        permanent = re.search(r'isPermanent\s*:\s*(true|false)', body)
        code = re.search(r'statusCode\s*:\s*(\d{3})', body)
        status = int(code.group(1)) if code else 301 if permanent and permanent.group(1) == 'true' else 302
        rules.append(_rule('redirect', source.group(1) if source else None, target.group(1) if target else None,
                           status, path, line_number(text, call.start())))
    return rules


@dataclass(frozen=True)
class JsConfigRedirectParser:
    """One framework's redirect syntax in a JS config file.

    applies_to(file name) -> truthy when this parser reads that config file; parse(index, path) -> rule rows."""

    framework: str
    applies_to: Callable[[str], object]
    parse: Callable[[object, str], list]


# EVERY parser that applies to a file runs, in this order (rows keep this order). The Next-style redirects() /
# rewrites() scan and Gatsby's createRedirect() scan read every JS config file, as before.
JS_CONFIG_REDIRECT_PARSERS_IN_ORDER = (
    JsConfigRedirectParser('next', applies_to=lambda name: True, parse=_next_style_redirect_and_rewrite_functions),
    JsConfigRedirectParser('nuxt', applies_to=lambda name: name.startswith('nuxt.config'), parse=_nuxt_route_rules),
    JsConfigRedirectParser('astro', applies_to=lambda name: name.startswith('astro.config'), parse=_astro_redirects),
    JsConfigRedirectParser('gatsby', applies_to=lambda name: True, parse=_gatsby_create_redirect_calls),
)


def _js_config(index, path):
    """next.config redirects()/rewrites(), Nuxt routeRules, Astro `redirects`, Gatsby createRedirect:
    every JS_CONFIG_REDIRECT_PARSERS_IN_ORDER parser that applies to the file name, in order."""
    name = path.rsplit('/', 1)[-1]
    rules = []
    for parser in JS_CONFIG_REDIRECT_PARSERS_IN_ORDER:
        if parser.applies_to(name):
            rules += parser.parse(index, path)
    return rules


def _front_matter_aliases(index, path):
    """Hugo `aliases` and Jekyll `redirect_from` generate meta-refresh pages pointing at this page."""
    match = YAML_OR_TOML_FRONT_MATTER.match(index.files[path])
    if not match:
        return []
    block, rules = match.group(1), []
    for key in ('aliases', 'redirect_from'):
        found = re.search(r'(?m)^' + key + r'\s*[:=]\s*(.*)$', block)
        if not found:
            continue
        inline = found.group(1).strip()
        values = re.findall(r'''['"]?(/[^'",\]\s]*)['"]?''', inline) if inline else []
        if not values:  # YAML list on following lines
            following = block[found.end():]
            values = [v for v in re.findall(r'(?m)^\s*-\s*[\'"]?(/[^\'"\s]*)', following.split('\n\n', 1)[0])]
        for value in values:
            rules.append(_rule('redirect', value, path, None, path, line_number(index.files[path], match.start(1) + found.start()),
                               mechanism='meta-refresh', to_is_source_file=True))
    return rules


@dataclass(frozen=True)
class RedirectConfigFiles:
    """One redirect source: the config files it reads and the parser for one such file.

    file_patterns   SourceIndex.paths() globs; exclude_docs skips documentation files
    accepts_text    when set, only files whose text it accepts are parsed (front matter must start the file)
    parse(index, path) -> rule rows"""

    file_patterns: tuple
    parse: Callable[[object, str], list]
    exclude_docs: bool = False
    accepts_text: Callable[[str], object] | None = None


# Registry: config file patterns -> parser, in the order their rows are collected (earlier rows win de-duplication).
REDIRECT_PARSERS_BY_FILE_PATTERN = (
    RedirectConfigFiles(('_redirects',), _redirects_file),
    RedirectConfigFiles(('netlify.toml',), _netlify_toml),
    RedirectConfigFiles(('vercel.json', 'netlify.json', 'firebase.json', 'staticwebapp.config.json'), _json_hosting),
    RedirectConfigFiles(('.htaccess', 'nginx*.conf', '*.nginx', 'nginx/*.conf', 'conf.d/*.conf'), _server_config),
    RedirectConfigFiles(('next.config.*', 'nuxt.config.*', 'astro.config.*', 'gatsby-node.*'), _js_config),
    RedirectConfigFiles(('*.md', '*.markdown', '*.html'), _front_matter_aliases, exclude_docs=True,
                        accepts_text=lambda text: text.startswith(('---', '+++'))),
)


def redirect_rules(index):
    """Every redirect / rewrite row of the repository (REDIRECT_PARSERS_BY_FILE_PATTERN, in order), de-duplicated by
    (file, line, from, to, kind)."""
    rules = []
    for source in REDIRECT_PARSERS_BY_FILE_PATTERN:
        for path in index.paths(*source.file_patterns, exclude_docs=source.exclude_docs):
            if source.accepts_text is None or source.accepts_text(index.files[path]):
                rules += source.parse(index, path)
    seen, unique = set(), []
    for rule in rules:
        key = (rule['file'], rule.get('line'), rule['from'], rule['to'], rule['kind'])
        if key not in seen:
            seen.add(key)
            unique.append(rule)
    return unique


# ---------------------------------------------------------------- response headers
def headers_file(index, path):
    rows, current = [], None
    for number, line in enumerate(index.lines(path), 1):
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        if not line[:1].isspace():
            current = line.strip()
            continue
        if ':' in line and current:
            name, value = line.strip().split(':', 1)
            rows.append({'for': current, 'name': name.strip(), 'value': value.strip(), 'file': path, 'line': number})
    return rows


def headers_json(index, path):
    try:
        document = json.loads(index.files[path])
    except ValueError:
        return []
    hosting = document.get('hosting', document) if isinstance(document, dict) else {}
    if isinstance(hosting, list):
        hosting = hosting[0] if hosting else {}
    rows = []
    for entry in (hosting.get('headers') or []) if isinstance(hosting, dict) else []:
        if not isinstance(entry, dict):
            continue
        source = entry.get('source') or entry.get('route')
        headers = entry.get('headers') or []
        items = headers.items() if isinstance(headers, dict) else ((h.get('key'), h.get('value')) for h in headers if isinstance(h, dict))
        for name, value in items:
            rows.append({'for': source, 'name': name, 'value': value, 'file': path})
    global_headers = (document.get('globalHeaders') or {}) if isinstance(document, dict) else {}
    rows += [{'for': '/*', 'name': k, 'value': v, 'file': path} for k, v in global_headers.items()]
    return rows


def headers_toml(index, path):
    try:
        document = tomllib.loads(index.files[path])
    except (tomllib.TOMLDecodeError, ValueError):
        return []
    rows = []
    for entry in document.get('headers', []) or []:
        for name, value in ((entry.get('values') or {}) if isinstance(entry, dict) else {}).items():
            rows.append({'for': entry.get('for'), 'name': name, 'value': value, 'file': path})
    return rows


def headers_server(index, path):
    rows = []
    for number, line in enumerate(index.lines(path), 1):
        match = re.match(r'\s*(?:add_header|Header\s+(?:always\s+)?set)\s+"?([\w-]+)"?\s+"?([^";]+)', line)
        if match:
            rows.append({'for': None, 'name': match.group(1), 'value': match.group(2).strip(), 'file': path, 'line': number})
    return rows


# ---------------------------------------------------------------- catch-all host rewrites (soft-404 risk)
CATCH_ALL_DESTINATION = re.compile(r'^/?(?:index\.html?|200\.html)?$')


def _vercel_catch_all_rewrites(path, name, text):
    """vercel.json `rewrites` / `routes` whose source is a catch-all and whose destination is the app shell."""
    found = []
    try:
        document = json.loads(text)
    except ValueError:
        return found
    for rule in (document.get('rewrites') or []) + (document.get('routes') or []) if isinstance(document, dict) else []:
        if not isinstance(rule, dict):
            continue
        source = str(rule.get('source') or rule.get('src') or '')
        dest = str(rule.get('destination') or rule.get('dest') or '')
        if re.fullmatch(r'/?(?:\(\.\*\)|\.\*|:path\*|\(\.\+\)|:\w+\*|\*)', source) and CATCH_ALL_DESTINATION.match(dest):
            found.append({'kind': 'host-rewrite', 'file': path, 'rule': f'{source} -> {dest}', 'host': 'vercel'})
    return found


def _netlify_catch_all_rewrites(path, name, text):
    """Netlify `_redirects` line `/* /index.html 200` or netlify.toml [[redirects]] from="/*" to="/index.html" status=200."""
    return [{'kind': 'host-rewrite', 'file': path, 'rule': ' '.join(match.group(0).split())[:120], 'host': 'netlify'}
            for match in re.finditer(r'(?m)^\s*/\*\s+/index\.html\s+200\b|from\s*=\s*["\']/\*["\'][^\[]*?to\s*=\s*["\']/index\.html["\'][^\[]*?status\s*=\s*200', text, re.S)]


@dataclass(frozen=True)
class CatchAllRewriteRule:
    """One host config that can rewrite every unknown URL to the app shell.

    matches(path, name, text) -> truthy when this file is that host config (and, for single-rule hosts, the rewrite
    is present); result(path, name, text) -> the list of host-rewrite records it declares (may be empty)."""

    name: str
    matches: Callable[[str, str, str], object]
    result: Callable[[str, str, str], list]


CATCH_ALL_REWRITE_RULES_IN_PRIORITY_ORDER = (
    CatchAllRewriteRule(
        'vercel.json',
        matches=lambda path, name, text: name == 'vercel.json',
        result=_vercel_catch_all_rewrites),
    CatchAllRewriteRule(
        'netlify (_redirects / netlify.toml)',
        matches=lambda path, name, text: name == '_redirects' or name == 'netlify.toml',
        result=_netlify_catch_all_rewrites),
    CatchAllRewriteRule(
        'apache .htaccess RewriteRule to index.html',
        matches=lambda path, name, text: name == '.htaccess' and re.search(r'(?m)^\s*RewriteRule\s+\S+\s+/?index\.html\s*(?:\[L\])?\s*$', text),
        result=lambda path, name, text: [{'kind': 'host-rewrite', 'file': path, 'rule': 'RewriteRule . /index.html', 'host': 'apache'}]),
    CatchAllRewriteRule(
        'nginx try_files ... /index.html',
        matches=lambda path, name, text: re.search(r'(?:^|/)nginx[^/]*\.conf$|(?:^|/)conf\.d/', path) and re.search(r'try_files\s+\$uri[^;]*\s/index\.html\s*;', text),
        result=lambda path, name, text: [{'kind': 'host-rewrite', 'file': path, 'rule': 'try_files ... /index.html', 'host': 'nginx'}]),
    CatchAllRewriteRule(
        'firebase.json / static.json ** -> /index.html',
        matches=lambda path, name, text: name in {'firebase.json', 'static.json'} and re.search(r'"source"\s*:\s*"\*\*"[^}]*"destination"\s*:\s*"/index\.html"', text),
        result=lambda path, name, text: [{'kind': 'host-rewrite', 'file': path, 'rule': '** -> /index.html',
                                          'host': 'firebase' if name == 'firebase.json' else 'static'}]),
)


def catch_all_rewrites(files):
    """Host rewrites that answer every unknown URL with the app shell (HTTP 200): soft-404 risk, and
    robots.txt/sitemap.xml served as HTML when those files don't exist (PR #8: vercel.json `/(.*) -> /index.html`)."""
    found = []
    for path, text in files.items():
        name = PurePosixPath(path).name
        rule = first_matching_rule(CATCH_ALL_REWRITE_RULES_IN_PRIORITY_ORDER, path, name, text)
        if rule:
            found.extend(rule.result(path, name, text))
    return found
