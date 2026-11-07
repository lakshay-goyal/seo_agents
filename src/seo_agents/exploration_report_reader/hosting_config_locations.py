"""Where to configure redirects, the 404 fallback and response headers on each hosting platform (text for change `where`).

    REDIRECT_CONFIG_LOCATION_BY_HOSTING          permanent host / http->https redirects
    SOFT_404_FIX_LOCATION_BY_HOSTING             serve a real 404 instead of the SPA index.html fallback
    RESPONSE_HEADER_CONFIG_LOCATION_BY_HOSTING   custom response headers (HSTS, X-Robots-Tag, compression, ...)
    response_header_config_location(hosting)     the response-header location, or a generic hint for unknown hosts
"""

from __future__ import annotations

REDIRECT_CONFIG_LOCATION_BY_HOSTING = {
    'vercel': 'Vercel project > Domains (set the apex to redirect permanently, 308) or vercel.json "redirects" with "permanent": true',
    'netlify': 'netlify.toml [[redirects]] with status = 301 (or _redirects "https://apex/* https://www.apex/:splat 301!")',
    'cloudflare': 'Cloudflare Redirect Rules / Bulk Redirects with status 301',
    'firebase': 'firebase.json hosting.redirects with "type": 301',
    'nginx': 'nginx server block: return 301 https://<canonical-host>$request_uri;',
    'apache': '.htaccess: RewriteRule ^(.*)$ https://<canonical-host>/$1 [R=301,L]',
}

SOFT_404_FIX_LOCATION_BY_HOSTING = {
    'vercel': 'vercel.json: replace the catch-all rewrite "/(.*)" -> /index.html with rewrites for real routes only, and ship a '
              '404.html (served with status 404)',
    'netlify': '_redirects / netlify.toml: list real SPA routes with status 200 and let unknown paths fall through to 404.html',
    'cloudflare': 'Pages: add a 404.html (disables the SPA fallback) or a Worker that returns 404 for unknown routes',
    'firebase': 'firebase.json: rewrite only real routes to /index.html; unknown paths serve 404.html',
    'nginx': 'nginx: try_files $uri $uri/ =404 for unknown paths (rewrite only real routes to /index.html)',
    'apache': '.htaccess: ErrorDocument 404 /404.html and rewrite only real routes',
}

RESPONSE_HEADER_CONFIG_LOCATION_BY_HOSTING = {
    'vercel': 'vercel.json "headers": [{"source": "/(.*)", "headers": [{"key": ..., "value": ...}]}]',
    'netlify': 'netlify.toml [[headers]] for = "/*" [headers.values] (or a _headers file in the publish directory)',
    'cloudflare': 'Cloudflare Pages _headers file, or Rules > Transform Rules > Modify Response Header',
    'github-pages': 'not configurable on GitHub Pages; put Cloudflare (or another CDN) in front and set the header there',
    'firebase': 'firebase.json hosting.headers [{"source": "**", "headers": [{"key": ..., "value": ...}]}]',
    'nginx': 'nginx server block: add_header <Name> "<value>" always;',
    'apache': '.htaccess: Header always set <Name> "<value>"',
}


def response_header_config_location(hosting):
    """Where to set a response header on `hosting` (any case); a generic hint when the platform is unknown."""
    return RESPONSE_HEADER_CONFIG_LOCATION_BY_HOSTING.get(str(hosting or '').lower(),
                                                          'hosting / CDN / web server response-header configuration')
