"""SKILL.md vs profile drift (docs/seo-agents-analysis.html §8).

Every backticked token in `shared/config/signal_profiles/skills/<name>/SKILL.md` must appear in `profiles/<name>.json`
(signal ids, regexes, examples) or be listed in COVERED_BY_PYTHON for that skill. Allowlisted output keys
(snake_case identifiers) must also appear in the skill's Python modules, so a documented field cannot
silently disappear from the code.
"""

import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).parents[1] / 'src' / 'seo_agents' / 'shared' / 'config' / 'signal_profiles'
PY_ROOT = Path(__file__).parents[1] / 'src' / 'seo_agents' / 'codebase_exploration'
TOKEN = re.compile(r'`([^`\n]+)`')
IGNORED_PREFIXES = ('profiles/', 'tests/', 'agents/', 'seo_signal_collectors/')
IGNORED = {'COVERED_BY_PYTHON'}

PYTHON = {
    'ai-search-readiness': ['seo_signal_collectors/technical_seo_signals/ai_search_readiness_collector.py', 'seo_signal_collectors/technical_seo_signals/sitemap_robots_collector.py',
                            'source_code_analysis/page_content/robots_sitemap_parsing.py'],
    'brand-entity-signals': ['seo_signal_collectors/off_page_seo_signals/brand_entity_signals_collector.py'],
    'canonicals-redirects': ['seo_signal_collectors/technical_seo_signals/canonicals_redirects_collector.py', 'source_code_analysis/repository_snapshot/hosting_config_parsing.py'],
    'client-diagnostics': ['seo_signal_collectors/technical_seo_signals/rendering_strategy_collector.py'],
    'code-exploration': ['seo_signal_collectors/site_inventory_signals/project_profile_collector.py', 'source_code_analysis/repository_snapshot/project_profile.py'],
    'content': ['source_code_analysis/page_content/page_inventory.py'],
    'hreflang-i18n': ['seo_signal_collectors/technical_seo_signals/hreflang_i18n_collector.py'],
    'https-security-headers': ['seo_signal_collectors/technical_seo_signals/https_security_headers_collector.py'],
    'keywords': ['source_code_analysis/page_content/keyword_extraction.py', 'source_code_analysis/repository_snapshot/source_index.py'],
    'local-business-presence': ['seo_signal_collectors/off_page_seo_signals/local_business_presence_collector.py'],
    'metadata': ['source_code_analysis/page_content/page_inventory.py'],
    'mobile-parity': ['seo_signal_collectors/technical_seo_signals/mobile_parity_collector.py'],
    'performance-assets': ['seo_signal_collectors/technical_seo_signals/performance_assets_collector.py'],
    'rendering-strategy': ['seo_signal_collectors/technical_seo_signals/rendering_strategy_collector.py'],
    'routes': ['source_code_analysis/route_discovery/signal_profile_route_discovery.py'] + [
        'source_code_analysis/route_discovery/route_declaration_parsers/' + name for name in (
            'route_path_joining.py', 'jsx_route_parser.py', 'route_object_tree_parser.py', 'django_include_graph_parser.py',
            'rails_route_dsl_parser.py', 'next_config_parser.py')] + [
        'source_code_analysis/route_discovery/framework_route_adapters/' + name for name in (
            'framework_route_adapter_factory.py', 'route_rows_and_file_routing.py', 'source_bracket_matching.py', 'page_front_matter.py',
            'file_system_router_adapters.py', 'static_site_generator_adapters.py', 'cms_theme_adapters.py',
            'server_framework_adapters.py', 'route_constant_resolution.py', 'declared_spa_router_adapters.py',
            'router_less_spa_route_seeds.py', 'dynamic_route_instances.py')],
    'shareability-link-assets': [],
    'sitemap-robots': ['seo_signal_collectors/technical_seo_signals/sitemap_robots_collector.py', 'source_code_analysis/page_content/robots_sitemap_parsing.py'],
    'structured-data': ['seo_signal_collectors/on_page_seo_signals/structured_data_collector.py'],
}

COVERED_BY_PYTHON = {
    'ai-search-readiness': {'ai_crawler_policy', 'robots.txt', 'structure_by_file'},
    'brand-entity-signals': {'profiles_missing_from_same_as'},
    'canonicals-redirects': {
        '<link rel="canonical">', 'alternates.canonical', 'value_origin: expression',
        '{from, to, status, kind: redirect|rewrite, file, line}', 'redirect_rules', 'netlify.toml', 'vercel.json',
        'firebase.json', 'staticwebapp.config.json', '[R]', 'return 301', 'next.config', 'rewrites()', 'routeRules',
        'redirects:', 'createRedirect', 'aliases', 'redirect_from', 'soft_404_risks', '/(.*)', '/index.html', 'error.vue'},
    'client-diagnostics': {'#/', 'client_hazards_by_file'},
    'code-exploration': {'{host, redirects, rewrites, headers}', 'netlify.toml', 'firebase.json', 'staticwebapp.config.json'},
    'content': {'<h6>', '<a href>', '<Link to|href>', '<NuxtLink>', '<RouterLink>', '<img>', '<Image>', '<picture>/<source>',
                '<video>', '<iframe>', '{expressions}'},
    'hreflang-i18n': {'html_lang', 'lang={expr}', 'value_origin: expression', '<Html lang>', '_document', 'i18n_config',
                      '{locales, default, strategy}', 'next.config', 'defineRouting'},
    'https-security-headers': {'<meta http-equiv>'},
    'keywords': {'docs/', 'file:line', 'by_file', '<meta name="keywords">', 'tags'},
    'local-business-presence': {'status: not-applicable'},
    'metadata': {'<meta name|property>', '<link rel>', '<html lang>', "@section('title')", 'content_for :title', 'title:',
                 'description:'},
    'mobile-parity': set(),
    'performance-assets': {"import('x')", 'large_assets', 'legacy_format_assets', 'heavy_client_dependencies'},
    'rendering-strategy': {"output: 'export'", 'route_modes', '{mode, source_chain}', 'csr_only', 'config_mode'},
    'routes': {'is_dynamic', '[...slug]', 'layout/theme.liquid', 'templates/product.json', 'page.<variant>', 'customers/login',
               'functions.php', 'theme.json', 'page-{slug}', 'single-{cpt}', 'archive-{cpt}', '_index', '(group)', '@slot',
               '[param]', ':param', '$param', '{param}', 'blog.$slug', '/blog/:slug', '<Route>', '{ path, children: [...] }',
               'include()', 'namespace', 'scope', 'Route::get', 'basePath', 'i18n.locales', 'next.config.*', 'file_route',
               'locale_variants'},
    'shareability-link-assets': {'opengraph-image.*', 'twitter-image.*'},
    'sitemap-robots': {'sitemap*.xml', 'generated: template', 'lastmod', 'express.static({index: false})'},
    'structured-data': {'dangerouslySetInnerHTML={{__html: JSON.stringify(obj)}}', 'set:html', 'next-seo', 'define*()', '| json',
                        '@graph', 'schema_types', 'nested_schema_types'},
}


class SkillDocDriftTests(unittest.TestCase):
    def docs(self):
        return {p.parent.name: p.read_text() for p in sorted((ROOT / 'skills').glob('*/SKILL.md'))}

    def test_every_documented_token_is_in_profile_or_python(self):
        failures = []
        for name, text in self.docs().items():
            profile = (ROOT / 'profiles' / (name + '.json')).read_text()
            allowed = COVERED_BY_PYTHON.get(name, set())
            for token in dict.fromkeys(TOKEN.findall(text)):
                if token in IGNORED or token.startswith(IGNORED_PREFIXES):
                    continue
                if token in profile or json.dumps(token)[1:-1] in profile or token in allowed:
                    continue
                failures.append(f'{name}: `{token}` is neither in profiles/{name}.json nor in COVERED_BY_PYTHON')
        self.assertEqual(failures, [])

    def test_allowlisted_output_keys_exist_in_python(self):
        failures = []
        for name, tokens in COVERED_BY_PYTHON.items():
            source = ''.join((PY_ROOT / path).read_text() for path in PYTHON[name] if (PY_ROOT / path).exists())
            for token in tokens:
                if re.fullmatch(r'[a-z][a-z0-9]*(?:_[a-z0-9]+)+', token) and token not in source:
                    failures.append(f'{name}: documented key `{token}` not found in {PYTHON[name]}')
        self.assertEqual(failures, [])

    def test_allowlist_has_no_stale_entries(self):
        docs = self.docs()
        stale = [f'{name}: {token}' for name, tokens in COVERED_BY_PYTHON.items() for token in tokens
                 if '`' + token + '`' not in docs.get(name, '')]
        self.assertEqual(stale, [])

    def test_every_skill_doc_has_a_profile(self):
        for name in self.docs():
            self.assertTrue((ROOT / 'profiles' / (name + '.json')).exists(), name)


if __name__ == '__main__':
    unittest.main()
