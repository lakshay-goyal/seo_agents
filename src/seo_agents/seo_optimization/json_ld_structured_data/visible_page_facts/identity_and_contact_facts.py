"""Organization / Person identity facts: sameAs profile URLs, contact email and phone, the visible author byline."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from seo_agents.seo_optimization.json_ld_structured_data.visible_page_facts.page_text_facts import clean_label, meta_value

NAME = r"[A-Z][a-zA-Z.'-]+(?:\s+[A-Z][a-zA-Z.'-]+){0,3}"
BYLINE = re.compile(rf'^\s*(?:(?i:written\s+)?(?i:by)\s*:?\s+(?P<name>{NAME})|(?i:author)\s*:\s*(?P<name2>{NAME}))\s*(?:$|[,|·•—–-])')


PROFILE_PATHS = {  # host -> how many path segments a profile URL has (deeper = a repo, post or share link)
    'github.com': 1, 'gitlab.com': 1, 'twitter.com': 1, 'x.com': 1, 'instagram.com': 1, 'facebook.com': 1,
    'medium.com': 1, 'dev.to': 1, 'dribbble.com': 1, 'behance.net': 1, 'threads.net': 1, 'tiktok.com': 1,
    'bsky.app': 2, 'linkedin.com': 2, 'youtube.com': 2, 'crunchbase.com': 2, 'g2.com': 2, 'producthunt.com': 2,
    'wikipedia.org': 2, 'wikidata.org': 2, 'stackoverflow.com': 3,
}


def same_as(urls):
    """Profile/identity URLs only (no repositories, posts, share or intent links), deduplicated."""
    out = []
    for url in urls or []:
        if not isinstance(url, str) or not re.match(r'^https?://', url) or re.search(r'(?i)/(?:intent|share|sharer)\b', url):
            continue
        parts = urlsplit(url)
        host = re.sub(r'^(?:www\.|m\.|[a-z]{2}\.)', '', parts.netloc.lower())
        segments = [s for s in parts.path.split('/') if s]
        depth = next((d for h, d in PROFILE_PATHS.items() if host == h or host.endswith('.' + h)), None)
        if depth is not None and len(segments) > depth:
            continue
        clean = f'{parts.scheme}://{parts.netloc}{parts.path.rstrip("/")}'
        if clean not in out:
            out.append(clean)
    return out


def contact(ctx):
    email = phone = None
    for link in ctx.get('links') or []:
        href = link.get('href') if isinstance(link.get('href'), str) else ''
        if href.lower().startswith('mailto:') and not email:
            email = href[7:].split('?')[0].strip() or None
        elif href.lower().startswith('tel:') and not phone:
            digits = re.sub(r'[^\d+]', '', href[4:])
            phone = digits if len(re.sub(r'\D', '', digits)) >= 7 else None
    return {'email': email, 'telephone': phone}


def author(ctx):
    """Author name from a visible byline or <meta name=author>; None when absent."""
    for signal in ctx.get('eeat_observed') or []:
        if signal.get('signal') == 'authorship' and signal.get('status') == 'observed':
            for row in signal.get('evidence') or []:
                match = BYLINE.search(str((row.get('text') if isinstance(row, dict) else row) or ''))
                if match:
                    return clean_label(match.group('name') or match.group('name2'))
    name = meta_value(ctx, 'author')
    return clean_label(name) if name and len(name.split()) <= 5 and not re.search(r'https?://|@', name) else None
