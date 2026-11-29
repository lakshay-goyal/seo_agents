"""keyword_profile(): the deterministic lexical keyword profile of one page (top uni/bi-grams; topic and intent left to the LLM)."""

from __future__ import annotations

from collections import Counter
import re

from seo_agents.codebase_exploration.live_site_measurement.html_summarizer import LAYOUT_CHROME_TAGS


def keyword_profile(values):
    """Top 12 uni/bi-grams over the title, H1-H2 and the first 40 main-copy blocks (layout chrome excluded)."""
    text = ' '.join([values['head']['title'].get('value') or ''] + [h['text'] or '' for h in values['headings'] if h['level'] <= 2] +
                    [b['text'] for b in values['content']['blocks'][:40] if b.get('section') not in LAYOUT_CHROME_TAGS])
    words = [w for w in re.findall(r"[^\W\d_]{3,}", text.casefold()) if w not in KEYWORD_PROFILE_STOPWORDS]
    grams = Counter(words) + Counter(' '.join(pair) for pair in zip(words, words[1:]))
    return {'top_terms': [term for term, _ in grams.most_common(12)], 'method': 'lexical uni/bi-grams over title, H1-H2 and main copy',
            'topic': None, 'intent': None}


KEYWORD_PROFILE_STOPWORDS = set('the and for with your you are from that this our has have was were will can not all but get more about into out '
                                'les des une pour dans avec sur der die das und mit für von'.split())
