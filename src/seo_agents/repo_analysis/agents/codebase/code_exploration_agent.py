"""Repository profile: manifests, dependencies, languages, entry points and parsed hosting config.

`deployment_config` is the parsed hosting layer ({host, redirects, rewrites, headers}) from vercel.json,
netlify.toml, _headers, _redirects, firebase.json, wrangler.toml, staticwebapp.config.json and nginx/Apache
config: many SEO fixes (redirect status, soft 404, headers) live there rather than in application code.
"""

import json
from pathlib import PurePosixPath
import re

from seo_agents.repo_analysis.tools.repository.hosting_rules import (headers_file, headers_json, headers_server, headers_toml,
                                                                   redirect_rules)
from seo_agents.repo_analysis.tools.repository.project_profile import analyze_project
from seo_agents.repo_analysis.tools.signal_profiles.signal_profile_runner import run_signal_profile
from seo_agents.repo_analysis.agents.base_agent import RepoAnalysisAgent

HOSTS = [('vercel.json', 'vercel'), ('netlify.toml', 'netlify'), ('wrangler.toml', 'cloudflare'), ('wrangler.json', 'cloudflare'),
         ('wrangler.jsonc', 'cloudflare'), ('firebase.json', 'firebase'), ('staticwebapp.config.json', 'azure-static-web-apps'),
         ('amplify.yml', 'aws-amplify'), ('app.yaml', 'google-app-engine'), ('render.yaml', 'render'), ('fly.toml', 'fly.io'),
         ('CNAME', 'github-pages'), ('_headers', 'netlify-or-cloudflare-pages'), ('_redirects', 'netlify-or-cloudflare-pages'),
         ('.htaccess', 'apache'), ('nginx.conf', 'nginx'), ('Caddyfile', 'caddy')]


def deployment_config(index):
    names = {PurePosixPath(p).name: p for p in index.paths(exclude_tests=True)}
    hosts = [host for name, host in HOSTS if name in names]
    headers = []
    for name, path in names.items():
        if name == '_headers':
            headers += headers_file(index, path)
        elif name in {'vercel.json', 'firebase.json', 'staticwebapp.config.json'}:
            headers += headers_json(index, path)
        elif name == 'netlify.toml':
            headers += headers_toml(index, path)
        elif name == '.htaccess' or re.match(r'nginx.*\.conf$', name):
            headers += headers_server(index, path)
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


class CodeExplorationAgent(RepoAnalysisAgent):
    """Agent: Repository profile: manifests, dependencies, languages, entry points and parsed hosting config."""

    name = 'code_exploration'
    description = 'Repository profile: manifests, dependencies, languages, entry points and parsed hosting config.'
    signal_profile = 'code-exploration'
    requires = ()

    def run(self, index, results):
        return explore_code(index)
