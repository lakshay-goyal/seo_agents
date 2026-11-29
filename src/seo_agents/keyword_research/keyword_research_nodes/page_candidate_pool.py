"""Per-page candidate pool helpers shared by the nodes: admit new candidates, order them by relevance to the page.

    admit()            new, normalized, page-bound candidates (skips keywords the page has already seen)
    relevance_order()  needed kinds first, then token overlap with the page, then input order

Used by ExpandKeywordCandidatesNode (pool -> batch), CompetitorDiscoveryNode (which competitor keywords to enrich up front) and
ResearchLoopNode (the initial pool of every page loop).
"""

from __future__ import annotations

from dataclasses import replace

from seo_agents.keyword_research.keyword_domain_models import KeywordKind
from seo_agents.keyword_research.keyword_text_normalization import normalize, stemmed_content_token_set


def admit(candidates, page_id, seen, *, iteration=None, **overrides):
    """New, normalized, page-bound candidates (skips keywords this page has already seen)."""
    out = []
    for candidate in candidates or []:
        keyword = normalize(candidate.keyword)
        if not keyword or keyword in seen:
            continue
        seen.add(keyword)
        changes = {'keyword': keyword, 'page_id': page_id, **overrides}
        if iteration is not None:
            changes['iteration'] = iteration
        out.append(replace(candidate, **changes))
    return out


def relevance_order(candidates, page, needs):
    """Needed kinds first, then token overlap with the page (title, headings, copy, queries), then input order."""
    corpus = stemmed_content_token_set(' '.join([page.title or '', page.description or ''] + page.headings + page.copy[:20]
                                                + page.existing_queries))

    def wanted(candidate):
        kind = candidate.kind.value
        if candidate.kind == KeywordKind.SECONDARY and candidate.tail.value == 'short':
            kind = 'short_tail'
        return needs.get(kind, 0) > 0 or (candidate.kind == KeywordKind.SECONDARY and needs.get('primary', 0) > 0)
    scored = [(0 if wanted(c) else 1, -len(stemmed_content_token_set(c.keyword) & corpus), i, c) for i, c in enumerate(candidates)]
    return [c for *_, c in sorted(scored, key=lambda row: row[:3])]
