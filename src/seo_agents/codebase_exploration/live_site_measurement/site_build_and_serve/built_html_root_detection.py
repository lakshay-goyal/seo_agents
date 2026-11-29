"""Find the directory that holds a site's *built* HTML, and whether its hosting config rewrites to index.html.

    is_unbuilt_source_shell()  index.html is an unbuilt source shell (%PUBLIC_URL%, <script src="/src/main.tsx">, ...)
    html_root()                the directory that holds a built index.html (itself or one level down), never a shell
    spa_rewrite_configured()   hosting config rewrites every path to index.html (Vercel / Netlify / Firebase)
"""

from __future__ import annotations

from pathlib import Path
import re


UNBUILT_SHELL = re.compile(r'%PUBLIC_URL%|<script[^>]+src=["\']/?src/[^"\']+\.(?:[jt]sx?|vue|svelte)["\']|<%=?\s*BASE_URL', re.I)


def is_unbuilt_source_shell(directory):
    """True when the directory's index.html is an unbuilt source shell (a dev-server entry, not built output)."""
    index = Path(directory) / 'index.html'
    try:
        return index.is_file() and bool(UNBUILT_SHELL.search(index.read_text(errors='ignore')[:20000]))
    except OSError:
        return False


def html_root(directory):
    """Directory that holds the site's built index.html (itself or one level down); never a source shell."""
    directory = Path(directory)
    if is_unbuilt_source_shell(directory):
        return None
    if (directory / 'index.html').is_file():
        return directory
    for child in sorted(directory.iterdir()) if directory.is_dir() else []:
        if child.is_dir() and (child / 'index.html').is_file() and not is_unbuilt_source_shell(child):
            return child
    return directory if any(directory.glob('*.html')) else None


def spa_rewrite_configured(root):
    """vercel.json / netlify _redirects / firebase.json rewrite everything to index.html."""
    for name in ('vercel.json', 'public/_redirects', '_redirects', 'netlify.toml', 'firebase.json', 'static.json'):
        path = Path(root) / name
        if path.is_file():
            text = path.read_text(errors='ignore')
            if re.search(r'(?:"destination"\s*:\s*"/index\.html"|/\*\s+/index\.html\s+200|to\s*=\s*"/index\.html")', text):
                return True
    return False
