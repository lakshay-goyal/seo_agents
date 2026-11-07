"""eeat_candidates(): deterministic per-page E-E-A-T signal candidates (bylines, dates, trust links, citations; no model)."""

from __future__ import annotations

import re

TRUST_LINK = re.compile(r'(?i)\b(about|contact|privacy|terms|imprint|impressum|legal|cookie|refund|shipping|returns|team|careers|press|editorial|faq)\b')


def eeat_candidates(values):
    """Deterministic E-E-A-T harvest (bylines, dates, trust links, citations); the LLM only classifies."""
    blocks = values['content']['blocks']
    signals = []
    byline = [b for b in blocks if re.match(r'(?i)^\s*(?:by|written by|author:?|posted by)\s+\S', b['text'] or '')]
    dates = [b for b in blocks if re.search(r'(?i)\b(?:published|updated|last updated|posted)\b.{0,30}\d{4}|\b\d{4}-\d{2}-\d{2}\b', b['text'] or '')]
    trust = [l for l in values['links']['out'] if TRUST_LINK.search((l.get('href') or '') + ' ' + (l.get('anchor') or ''))]
    citations = [l for l in values['links']['out'] if l.get('kind') == 'absolute' and l.get('in_main') and not l.get('in_chrome')]
    schema_types = {t for item in values['head'].get('json_ld', []) for t in item.get('types', [])}
    for name, rows, edit_key in (('authorship', byline, 'edit'), ('dates', dates, 'edit')):
        signals.append({'signal': name, 'status': 'observed' if rows else 'not_observed', 'method': 'deterministic',
                        'evidence': [{'text': r['text'][:200], 'edit': r[edit_key]} for r in rows[:5]]})
    signals.append({'signal': 'trust_pages', 'status': 'observed' if trust else 'not_observed', 'method': 'deterministic',
                    'evidence': [{'href': l['href'], 'anchor': l['anchor']} for l in trust[:10]]})
    signals.append({'signal': 'citations', 'status': 'observed' if citations else 'not_observed', 'method': 'deterministic',
                    'evidence': [{'href': l['href'], 'anchor': l['anchor']} for l in citations[:10]]})
    signals.append({'signal': 'structured_identity', 'status': 'observed' if schema_types & {'Organization', 'Person', 'LocalBusiness', 'Article', 'BlogPosting', 'Review', 'Product'} else 'not_observed',
                    'method': 'deterministic', 'evidence': sorted(schema_types)})
    return signals
