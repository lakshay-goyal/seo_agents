"""Repository profile: manifests, dependencies, languages, entry points and parsed hosting config.

`deployment_config` is the parsed hosting layer ({host, redirects, rewrites, headers}) from vercel.json,
netlify.toml, _headers, _redirects, firebase.json, wrangler.toml, staticwebapp.config.json and nginx/Apache
config: many SEO fixes (redirect status, soft 404, headers) live there rather than in application code.
"""

import json
from pathlib import PurePosixPath
import re

from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.hosting_config_parsing import (headers_file, headers_json, headers_server, headers_toml,
                                                                   redirect_rules)
from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.project_profile import analyze_project
from seo_agents.codebase_exploration.source_code_analysis.signal_profiles.signal_profile_runner import run_signal_profile
from seo_agents.codebase_exploration.seo_signal_collectors.base_seo_signal_collector import BaseSeoSignalCollector

HOSTS = [('vercel.json', 'vercel'), ('netlify.toml', 'netlify'), ('wrangler.toml', 'cloudflare'), ('wrangler.json', 'cloudflare'),
         ('wrangler.jsonc', 'cloudflare'), ('firebase.json', 'firebase'), ('staticwebapp.config.json', 'azure-static-web-apps'),
         ('amplify.yml', 'aws-amplify'), ('app.yaml', 'google-app-engine'), ('render.yaml', 'render'), ('fly.toml', 'fly.io'),
         ('CNAME', 'github-pages'), ('_headers', 'netlify-or-cloudflare-pages'), ('_redirects', 'netlify-or-cloudflare-pages'),
         ('.htaccess', 'apache'), ('nginx.conf', 'nginx'), ('Caddyfile', 'caddy')]

# Response-header readers by hosting-config file name: the one place to add a header source (Open/Closed).
HEADER_READERS_BY_FILE_NAME = {
    '_headers': headers_file,
    'vercel.json': headers_json,
    'firebase.json': headers_json,
    'staticwebapp.config.json': headers_json,
    'netlify.toml': headers_toml,
    '.htaccess': headers_server,
}
NGINX_CONFIG_FILE_NAME = re.compile(r'nginx.*\.conf$')   # nginx.conf, nginx-site.conf, ... (read by headers_server)


def header_reader_for(name):
    """The response-header reader for one hosting-config file name, or None when the file declares no headers."""
    if name in HEADER_READERS_BY_FILE_NAME:
        return HEADER_READERS_BY_FILE_NAME[name]
    return headers_server if NGINX_CONFIG_FILE_NAME.match(name) else None


def deployment_config(index):
    names = {PurePosixPath(p).name: p for p in index.paths(exclude_tests=True)}
    hosts = [host for name, host in HOSTS if name in names]
    headers = []
    for name, path in names.items():
        read_headers = header_reader_for(name)
        if read_headers:
            headers += read_headers(index, path)
    rules = redirect_rules(index)
    trailing = None
    for name in ('vercel.json',):
        if name in names:
            try:
                document = json.loads(index.files[names[name]])
                trailing = {k: document[k] for k in ('trailingSlash', 'cleanUrls') if isinstance(document, dict) and k in document} or None
            except ValueError:
                pass
    return {'host': hosts[0] if hosts else None, 'hosts': hosts,
            'files': sorted(names[n] for n, _ in HOSTS if n in names),
            'redirects': [r for r in rules if r['kind'] == 'redirect'],
            'rewrites': [r for r in rules if r['kind'] == 'rewrite'],
            'headers': headers, **({'url_policy': trailing} if trailing else {})}


def explore_code(index):
    profile = analyze_project(index)
    profile['deployment_config_files'] = profile.pop('deployment_config', [])
    profile['deployment_config'] = deployment_config(index)
    profile['skill'] = run_signal_profile(index, 'code-exploration')
    return profile


class ProjectProfileCollector(BaseSeoSignalCollector):
    """Collector: Repository profile: manifests, dependencies, languages, entry points and parsed hosting config."""

    name = 'code_exploration'
    seo_category = 'site_inventory'
    description = 'Repository profile: manifests, dependencies, languages, entry points and parsed hosting config.'
    signal_profile = 'code-exploration'
    requires = ()

    def run(self, index, results):
        return explore_code(index)
