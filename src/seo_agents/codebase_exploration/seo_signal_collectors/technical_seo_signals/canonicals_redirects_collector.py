"""Canonicals, redirect/rewrite rules, trailing-slash policy, 404 handling and soft-404 risk.

Every hosting/framework rule becomes one row `{from, to, status, kind: redirect|rewrite, file, line}`.
Rewrites (internal, URL unchanged) are never reported as redirects. `redirects` is the redirect-only view
consumed by the site model; `redirect_rules` keeps both kinds. The rules themselves (hosting configs, server
configs, framework configs, Hugo `aliases` / Jekyll `redirect_from` front matter) are parsed in
`source_code_analysis/repository_snapshot/hosting_config_parsing.py`.
"""

import re

from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.hosting_config_parsing import line_number, redirect_rules
from seo_agents.codebase_exploration.source_code_analysis.signal_profiles.signal_profile_runner import records_of, run_signal_profile
from seo_agents.codebase_exploration.seo_signal_collectors.base_seo_signal_collector import BaseSeoSignalCollector

CATCH_ALL = re.compile(r'^/?(?:\(\.\*\)|\.\*|\*\*?|:\w+[*+]|:path\*|:\w+\(\.\*\)\*?|\*\s*$|\[\.\.\.\w+\])$|/\(\.\*\)$|/\*$|/:\w+\*$')
SHELL_TARGET = re.compile(r'^/?(?:index\.html?|200\.html|404\.html)?$')
CLIENT_CATCH_ALL = [
    (re.compile(r'''\bpath\s*[:=]\s*\{?\s*['"]\*{1,2}['"]'''), 'router-catch-all'),
    (re.compile(r'''['"]/:pathMatch\(\.\*\)\*?['"]|['"]/:catchAll\(\.\*\)['"]'''), 'router-catch-all'),
    (re.compile(r'''<Route\b[^>]*\bpath\s*=\s*['"]\*['"]'''), 'router-catch-all'),
]
EXPRESSION_VALUE = re.compile(r'\{\{|\{%|<\?|\$\{|^\{|\bprops\.|\bAstro\.|\.Permalink|^\w+(?:\.\w+)+$')


def soft_404_risks(index, rules):
    """Catch-alls that make unknown URLs answer 200 with the app shell (soft 404 unless the host 404s)."""
    risks = []
    for rule in rules:
        if rule['kind'] == 'rewrite' and rule.get('from') and CATCH_ALL.search(str(rule['from']).strip()) \
                and SHELL_TARGET.match(str(rule.get('to') or '').split('?', 1)[0]):
            risks.append({'kind': 'host-catch-all-rewrite', 'file': rule['file'], 'line': rule.get('line'),
                          'detail': f"{rule['from']} -> {rule['to']} serves the app shell (200) for every unknown URL"})
    for path in index.paths(languages={'javascript', 'typescript', 'vue', 'svelte', 'astro'}):
        text = index.files[path]
        for pattern, kind in CLIENT_CATCH_ALL:
            for match in pattern.finditer(text):
                risks.append({'kind': kind, 'file': path, 'line': line_number(text, match.start()),
                              'detail': 'client-side catch-all route renders a not-found view with HTTP 200 unless the host returns 404'})
    for path in index.paths('error.vue'):
        if path.count('/') == 0 or path.startswith(('app/', 'src/')):
            risks.append({'kind': 'nuxt-error-page', 'file': path, 'line': 1,
                          'detail': 'Nuxt error.vue: confirm unknown URLs return 404 (throw createError({statusCode: 404}))'})
    return risks


CANONICAL_TAG = re.compile(r'''<link\b(?=[^>]*\brel\s*=\s*["'{]?\s*["']?canonical["'])[^>]*?\bhref\s*=\s*(?:"([^"]*)"|'([^']*)'|\{([^}]*)\})''', re.I | re.S)
CANONICAL_TAG_REVERSED = re.compile(r'''<link\b[^>]*?\bhref\s*=\s*(?:"([^"]*)"|'([^']*)'|\{([^}]*)\})[^>]*\brel\s*=\s*["']canonical["']''', re.I | re.S)
CANONICAL_PROP = re.compile(r'''\bcanonical(?:_url|URL|Url)?\s*[:=]\s*(?:["'`]([^"'`\n]+)["'`]|([\w.$()\[\]]+))''')


def canonical_values(index, records):
    """Values of the canonical declaration itself (never neighbouring lines), tagged literal vs expression."""
    values = []
    for record in records:
        path = record['location']['file']
        lines = index.lines(path)
        code = '\n'.join(lines[record['location']['line_start'] - 1:record['location']['line_end'] + 1])
        found = []
        for pattern in (CANONICAL_TAG, CANONICAL_TAG_REVERSED):
            for match in pattern.finditer(code):
                literal = match.group(1) if match.group(1) is not None else match.group(2)
                found.append((literal if literal is not None else match.group(3), literal is None))
        if not found:
            for match in CANONICAL_PROP.finditer(code):
                found.append((match.group(1) or match.group(2), match.group(1) is None))
        for value, is_expression in found:
            value = (value or '').strip()
            if not value:
                continue
            expression = is_expression or bool(EXPRESSION_VALUE.search(value))
            values.append({'value': None if expression else value, 'expression': value if expression else None,
                           'value_origin': 'expression' if expression else 'literal',
                           'file': path, 'line': record['location']['line_start']})
    return values


def analyze_canonicals_redirects(index):
    result = run_signal_profile(index, 'canonicals-redirects')
    rules = redirect_rules(index)
    result['redirect_rules'] = rules
    result['redirects'] = [r for r in rules if r['kind'] == 'redirect']
    result['rewrites'] = [r for r in rules if r['kind'] == 'rewrite']
    result['soft_404_risks'] = soft_404_risks(index, rules)
    canonicals = canonical_values(index, records_of(result, 'canonical'))
    result['canonical_declarations'] = canonicals
    result['canonical_values'] = sorted({c['value'] for c in canonicals if c['value']})
    return result


class CanonicalsRedirectsCollector(BaseSeoSignalCollector):
    """Collector: Canonicals, redirect/rewrite rules, trailing-slash policy, 404 handling and soft-404 risk."""

    name = 'canonicals_redirects'
    seo_category = 'technical'
    description = 'Canonicals, redirect/rewrite rules, trailing-slash policy, 404 handling and soft-404 risk.'
    signal_profile = 'canonicals-redirects'
    requires = ()

    def run(self, index, results):
        return analyze_canonicals_redirects(index)
