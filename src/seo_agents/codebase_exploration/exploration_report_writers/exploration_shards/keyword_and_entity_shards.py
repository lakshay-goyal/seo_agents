"""keywords.json and entity.json: top terms per route, and Person/Organization candidates (name, sameAs, logo, ...)."""

from __future__ import annotations

from collections import Counter
import re

from seo_agents.codebase_exploration.live_site_measurement.html_summarizer import LAYOUT_CHROME_TAGS
from seo_agents.codebase_exploration.exploration_report_writers.report_schema_validation import EXPLORATION_SCHEMA_VERSION

SOCIAL_PROFILE_URL_SHAPE = re.compile(r'^https?://(?:www\.)?(?:linkedin\.com/(?:in|company)/|github\.com/[^/]+/?$|(?:twitter|x)\.com/(?!intent|share)[^/]+/?$|'
                    r'instagram\.com/[^/]+/?$|facebook\.com/(?!sharer)[^/]+/?$|youtube\.com/(?:@|c/|channel/)|medium\.com/@|'
                    r'dev\.to/[^/]+/?$|mastodon\.[^/]+/@|bsky\.app/profile/|threads\.net/@|dribbble\.com/[^/]+/?$|behance\.net/[^/]+/?$)', re.I)


KEYWORD_SHARD_STOPWORDS = set('the and for with your you are from that this our has have was were will can not all but get more about into out '
                              'its it’s i’m i am me my we us they them their there here what when where which who how also just than then so '
                              'les des une pour dans avec sur der die das und mit für von'.split())


class KeywordAndEntityShardsMixin:
    """ExplorationShardBuilder shards for keywords.json and entity.json."""

    def keywords(self):
        routes = {}
        for page in self.pages:
            parts = [page['head']['title'].get('value') or '', page['head']['description'].get('value') or '']
            parts += [h_.get('text') or '' for h_ in page['headings']]
            parts += [b.get('text') or '' for b in page['content'].get('blocks') or [] if b.get('section') not in LAYOUT_CHROME_TAGS]
            words = [w for w in re.findall(r"[^\W\d_][\w'’-]{2,}", ' '.join(parts).casefold()) if w not in KEYWORD_SHARD_STOPWORDS]
            grams = Counter(words) + Counter(' '.join(pair) for pair in zip(words, words[1:]))
            routes[self.rid[page['id']]] = [{'term': t, 'n': n} for t, n in grams.most_common(20) if n > 1 or len(grams) < 40][:20]
        return {'schema': EXPLORATION_SCHEMA_VERSION, 'routes': routes, 'method': 'lexical uni/bi-grams over title, description, headings and non-chrome copy'}

    def entity(self):
        names, roles, same_as, emails, logos, og_images = Counter(), Counter(), {}, {}, {}, {}
        for page in self.pages:
            head = page['head']
            for item in head.get('json_ld') or []:
                value = item.get('value') if isinstance(item.get('value'), dict) else {}
                if set(item.get('types') or []) & {'Person', 'Organization', 'LocalBusiness'} and value.get('name'):
                    names[value['name']] += 5
                    if value.get('jobTitle'):
                        roles[value['jobTitle']] += 5
                    for url in value.get('sameAs') or []:
                        same_as.setdefault(url, {'url': url, 'source': 'json-ld'})
            title = head['title'].get('value') or ''
            segments = [s.strip() for s in re.split(r'\s+[|\-–—·:]\s+', title) if s.strip()]
            if len(segments) > 1:
                names[segments[0]] += 1
                roles[segments[-1]] += 1
            site_name = (head.get('og') or {}).get('site_name') or {}
            if site_name.get('value'):
                names[site_name['value']] += 3
            image = (head.get('og') or {}).get('image') or {}
            if image.get('value'):
                og_images.setdefault(image['value'], {'src': image['value'], 'source': 'og:image', 'edit': self.edit(image.get('edit'))})
            for link in page['links']['out']:
                href = str(link.get('href') or '')
                if href.startswith('mailto:'):
                    emails.setdefault(href[7:].split('?')[0], {'email': href[7:].split('?')[0], 'edit': self.edit(link.get('edit'))})
                elif SOCIAL_PROFILE_URL_SHAPE.search(href):
                    same_as.setdefault(href.rstrip('/'), {'url': href.rstrip('/'), 'source': 'link', 'anchor': link.get('anchor'),
                                                          'edit': self.edit(link.get('edit'))})
            for image in page['images']:
                src = str(image.get('src') or '')
                if re.search(r'logo|brand|avatar|portrait|profile|headshot', src, re.I):
                    logos.setdefault(src, {'src': src, 'kind': 'portrait' if re.search(r'avatar|portrait|profile|headshot', src, re.I) else 'logo',
                                           'natural': image.get('natural')})
                natural = image.get('natural') or []
                if natural and natural[0] and natural[0] >= 1200:
                    og_images.setdefault(src, {'src': src, 'source': 'large image', 'natural': natural,
                                               'note': 'og:image should be 1200x630; crop or generate one'})
        for row in ((self.deterministic.get('brand_entity_signals') or {}).get('same_as_urls') or [])[:20]:
            url = row if isinstance(row, str) else (row or {}).get('url')
            if url and SOCIAL_PROFILE_URL_SHAPE.search(url):
                same_as.setdefault(url.rstrip('/'), {'url': url.rstrip('/'), 'source': 'json-ld/sameAs'})
        return {'schema': EXPLORATION_SCHEMA_VERSION, 'name': names.most_common(1)[0][0] if names else None,
                'name_candidates': [n for n, _ in names.most_common(5)], 'role_candidates': [r for r, _ in roles.most_common(3)],
                'same_as': list(same_as.values())[:20], 'email': list(emails.values())[:5], 'logo_candidates': list(logos.values())[:10],
                'og_image_candidates': list(og_images.values())[:10],
                'note': 'Candidates harvested deterministically; confirm identity with the owner before publishing schema.'}
