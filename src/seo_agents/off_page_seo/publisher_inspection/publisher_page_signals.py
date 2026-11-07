"""Deterministic signals about a publisher page: editorial quality, transparency and spam footprints.

    publisher_page_signals(document, page_url, own_domain) -> dict

Every signal is an observed fact about the HTML we fetched (counts, matched phrases), never a judgment. The
credibility scorers and spam-risk rules turn these facts into scores and findings, and they cite the matched
phrases as evidence. Vocabulary lists are deliberately short and explicit so a reader can audit them.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

# Phrases that say links are for sale (Google: buying or selling links that pass ranking credit is link spam).
LINK_SELLING_PATTERNS = (
    r'\bbuy (?:a )?(?:guest post|backlinks?|dofollow links?)\b', r'\blink insertions?\b', r'\bdo-?follow links? for\b',
    r'\bsponsored post (?:price|rate|fee)s?\b', r'\bguest post (?:price|rate|fee)s?\b', r'\bprice per (?:post|link)\b',
    r'[$€£]\s?\d+\s*(?:usd\s*)?(?:per|/)\s*(?:post|link|article)\b', r'\bpermanent do-?follow\b', r'\bsell(?:ing)? backlinks\b',
    r'\bpaid (?:guest )?posts? (?:accepted|welcome)\b',
)
# Topics a hacked or link-farm page typically carries next to unrelated content.
SPAM_VOCABULARY = ('viagra', 'cialis', 'casino', 'slot gacor', 'online slots', 'payday loan', 'essay writing service',
                   'replica watches', 'porn', 'xxx', 'forex signals', 'crypto casino', 'betting tips', 'cbd gummies',
                   'escort')
COMMERCIAL_ANCHOR_WORDS = ('casino', 'loan', 'loans', 'cbd', 'viagra', 'betting', 'bet', 'slots', 'essay', 'replica',
                           'cheap', 'buy', 'discount', 'forex', 'crypto', 'vpn deal', 'payday', 'escort')
CONTRIBUTION_PATTERNS = (r'\bwrite for us\b', r'\bguest (?:post|author|contribut\w*) guidelines\b',
                         r'\bsubmission guidelines\b', r'\bbecome a contributor\b', r'\bcontribute (?:an article|to our blog)\b',
                         r'\bpitch (?:us|your story)\b', r'\bcontributor guidelines\b')
UNRELATED_NICHE_ACCEPTANCE = re.compile(r'\b(?:we )?accept\w*\b[^.]{0,80}\b(?:casino|cbd|crypto|betting|gambling|adult|essay)\b',
                                        re.I)
PARKED_DOMAIN = re.compile(r'\b(?:this domain (?:is|may be) for sale|buy this domain|domain parking)\b', re.I)
RESOURCE_WORDS = re.compile(r'\b(?:resources?|useful links|further reading|reading list|recommended (?:tools|reading)|'
                            r'tools we (?:use|love)|links?|directory of|curated)\b', re.I)
DIRECTORY_WORDS = re.compile(r'\b(?:submit (?:your )?(?:site|url|link)|add (?:your )?(?:link|url|listing)|web directory|'
                             r'link directory)\b', re.I)
ORIGINAL_DATA_WORDS = re.compile(r'\b(?:we surveyed|our survey|our study|we analy[sz]ed|original research|our data|'
                                 r'dataset|benchmark|report finds|we found that)\b', re.I)
BYLINE = re.compile(r'\b[Bb]y\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}\b')
DATE_TEXT = re.compile(r'\b(?:19|20)\d{2}-\d{2}-\d{2}\b|\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? \d{1,2},? (?:19|20)\d{2}\b')
TRUST_LINKS = {
    'about': re.compile(r'(?:/about|about us|about\b|who we are)', re.I),
    'contact': re.compile(r'(?:/contact|contact us|contact\b|get in touch)', re.I),
    'privacy': re.compile(r'(?:/privacy|privacy policy)', re.I),
    'editorial_policy': re.compile(r'(?:editorial (?:policy|guidelines|standards)|corrections policy|ethics policy|/editorial)', re.I),
}


# Share / follow widgets are often hidden until clicked; hidden links to them are not a spam footprint.
SHARE_WIDGET_HOSTS = ('facebook.com', 'x.com', 'twitter.com', 'linkedin.com', 'pinterest.com', 'reddit.com',
                      'whatsapp.com', 'wa.me', 't.me', 'telegram.me', 'tumblr.com', 'bsky.app', 'threads.net',
                      'instagram.com', 'youtube.com', 'mastodon.social', 'news.ycombinator.com')


def is_share_widget_host(host):
    return any(host == h or host.endswith('.' + h) for h in SHARE_WIDGET_HOSTS)


def host_of(url):
    try:
        return (urlsplit(url).hostname or '').lower().removeprefix('www.')
    except ValueError:
        return ''


def matched_phrases(patterns, text):
    found = []
    for pattern in patterns:
        match = re.search(pattern, text, re.I)
        if match:
            found.append(match.group(0).strip())
    return found


def publisher_page_signals(document, page_url, own_domain=None):
    """Observed facts about one fetched publisher page (see the module docstring)."""
    text = document.text or ''
    lowered = text.lower()
    page_host = host_of(page_url)
    external = [l for l in document.links if host_of(l.href) and host_of(l.href) != page_host]
    internal = [l for l in document.links if host_of(l.href) == page_host]
    words = max(1, document.word_count)
    commercial = [l for l in external if any(re.search(r'\b' + re.escape(w) + r'\b', (l.text or '').lower())
                                             for w in COMMERCIAL_ANCHOR_WORDS)]
    trust = {name: any(pattern.search((l.text or '') + ' ' + l.href) for l in internal or document.links)
             for name, pattern in TRUST_LINKS.items()}
    title_and_headings = ' '.join([document.title or ''] + document.headings[:10])
    return {
        'url': page_url,
        'https': page_url.startswith('https://'),
        'lang': document.lang,
        'title': document.title,
        'word_count': document.word_count,
        'external_link_count': len(external),
        'internal_link_count': len(internal),
        'external_domain_count': len({host_of(l.href) for l in external}),
        'external_links_per_100_words': round(len(external) * 100 / words, 2),
        'commercial_anchor_share': round(len(commercial) / len(external), 3) if external else 0.0,
        'commercial_anchor_examples': [l.text for l in commercial[:5]],
        'hidden_external_links': sum(1 for l in external if l.hidden and not is_share_widget_host(host_of(l.href))),
        'spam_vocabulary': [w for w in SPAM_VOCABULARY if re.search(r'\b' + re.escape(w) + r'\b', lowered)],
        'link_selling_phrases': matched_phrases(LINK_SELLING_PATTERNS, text),
        'contribution_guidelines': matched_phrases(CONTRIBUTION_PATTERNS, text),
        'accepts_unrelated_niches': bool(UNRELATED_NICHE_ACCEPTANCE.search(text)),
        'parked_domain': bool(PARKED_DOMAIN.search(text)),
        'resource_page_like': bool(RESOURCE_WORDS.search(title_and_headings)) and len(external) >= 5,
        'directory_like': bool(DIRECTORY_WORDS.search(text)) and len(external) >= 20,
        'original_data_signals': len(ORIGINAL_DATA_WORDS.findall(text)),
        'has_author': bool(document.meta.get('author') or document.meta.get('article:author')
                           or any('author' in l.rel for l in document.links) or BYLINE.search(text[:3000])),
        'has_publish_date': bool(document.meta.get('article:published_time') or document.meta.get('article:modified_time')
                                 or document.time_datetimes or DATE_TEXT.search(text[:5000])),
        'trust_links': trust,
        'meta_robots': sorted(document.meta_robots),
        'links_to_own_domain': bool(own_domain) and any(host_of(l.href) == own_domain for l in document.links),
        'public_emails': document.emails[:5],
    }
