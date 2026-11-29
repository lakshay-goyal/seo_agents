"""OpportunityDeduplicator: one opportunity per (type, prospect page, broken URL), with every source's evidence kept.

Rules, in order:
    1. Same stable id (type + normalized prospect URL + broken URL; see off_page_domain_models.opportunity_id):
       merge. Evidence is unioned by evidence id, `sources` unioned, details filled in (first value wins),
       provider metrics merged; two different authority values become `authority_estimates` so the evaluator can
       flag the conflict instead of silently picking one.
    2. (Page-level types) same type and same domain where one entry has no page URL (a domain-level gap prospect) and another has
       one: the domain-level entry is folded into the page-level one.
    3. The same prospect page found by different strategies stays as separate opportunities (a page can be both a
       resource page and an unlinked mention), but each lists the others in `details['also_found_as']` so outreach
       contacts the publisher once.

URL normalization: lower-case host, no 'www.', no trailing slash, no fragment, no utm_* parameters.
"""

from __future__ import annotations

from collections import defaultdict

from seo_agents.off_page_seo.off_page_domain_models import normalize_url_for_identity


def merge_into(kept, other):
    known = {e.id for e in kept.evidence}
    kept.evidence.extend(e for e in other.evidence if e.id not in known)
    kept.sources = list(dict.fromkeys(kept.sources + other.sources))
    for key, value in other.details.items():
        kept.details.setdefault(key, value)
    for key, value in other.provider_metrics.items():
        current = kept.provider_metrics.get(key)
        if current is None:
            kept.provider_metrics[key] = value
        elif key == 'domain_rank' and value is not None and value != current:
            estimates = kept.provider_metrics.setdefault('authority_estimates', [
                {'source': kept.provider_metrics.get('source'), 'domain_rank': current}])
            estimates.append({'source': other.provider_metrics.get('source'), 'domain_rank': value})
    kept.title = kept.title or other.title
    kept.page_text = kept.page_text or other.page_text
    kept.page_signals = kept.page_signals or other.page_signals
    return kept


class OpportunityDeduplicator:
    """Tool: deduplicate([Opportunity]) -> ([Opportunity], {'input', 'output', 'merged'})."""

    def deduplicate(self, opportunities):
        by_id = {}
        merged = 0
        for opportunity in opportunities:
            opportunity.prospect_domain = (opportunity.prospect_domain or '').lower().removeprefix('www.')
            existing = by_id.get(opportunity.id)
            if existing is None:
                by_id[opportunity.id] = opportunity
            else:
                merge_into(existing, opportunity)
                merged += 1
        # rule 2: fold domain-level entries into a page-level entry of the same type and domain
        page_level = defaultdict(list)
        for opportunity in by_id.values():
            if opportunity.prospect_url:
                page_level[(opportunity.type, opportunity.prospect_domain)].append(opportunity)
        result = []
        for opportunity in by_id.values():
            targets = page_level.get((opportunity.type, opportunity.prospect_domain)) or []
            if not opportunity.prospect_url and targets:
                merge_into(targets[0], opportunity)
                merged += 1
                continue
            result.append(opportunity)
        # rule 3: cross-reference the same page found by different strategies
        by_page = defaultdict(list)
        for opportunity in result:
            if opportunity.prospect_url:
                by_page[normalize_url_for_identity(opportunity.prospect_url)].append(opportunity)
        for group in by_page.values():
            if len(group) > 1:
                for opportunity in group:
                    opportunity.details['also_found_as'] = sorted({o.type.value for o in group if o is not opportunity})
        return result, {'input': len(opportunities), 'output': len(result), 'merged': merged}
