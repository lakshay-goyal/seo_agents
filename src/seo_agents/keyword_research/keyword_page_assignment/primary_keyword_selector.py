"""PrimaryKeywordSelector: exactly one primary keyword per page, and no primary shared by two pages.

    extra primaries on a page -> secondary (while secondaries have room) or REJECT + QUOTA_FULL
    a page with no primary    -> its strongest secondary / short-tail keyword is promoted to primary
    the same primary on two pages -> the weaker one is REJECT + CANNIBALIZATION (reason names the owner page)
"""

from __future__ import annotations

from dataclasses import replace

from seo_agents.keyword_research.keyword_domain_models import KeywordKind, RejectionCode
from seo_agents.keyword_research.keyword_page_assignment.keyword_record_accessors import (demote_to_rejected,
                                                                                          keyword_strength, slot_of)
from seo_agents.keyword_research.keyword_text_normalization import normalize


class PrimaryKeywordSelector:
    """Settles the primary slot of every page (mutates the mapper's record copies in place)."""

    def one_primary_per_page(self, pages, records, corpora, targets):
        by_page = {}
        for record in records:
            if slot_of(record):
                by_page.setdefault(record.candidate.page_id, []).append(record)
        secondary_room = targets.secondary if targets is not None else 4
        for page_id, accepted in by_page.items():
            ranked = sorted(accepted, key=lambda r: -keyword_strength(r, corpora))
            primaries = [r for r in ranked if slot_of(r) == 'primary']
            if not primaries:
                promotable = [r for r in ranked if slot_of(r) in ('secondary', 'short_tail')]
                if promotable:
                    best = promotable[0]
                    best.verdict = replace(best.verdict, assigned_kind=KeywordKind.PRIMARY,
                                           reasons=list(best.verdict.reasons) + ['promoted to primary by the mapper: the page '
                                                                                 'had no accepted primary'])
                continue
            for extra in primaries[1:]:
                used = sum(1 for r in accepted if slot_of(r) == 'secondary')
                if used < secondary_room:
                    extra.verdict = replace(extra.verdict, assigned_kind=KeywordKind.SECONDARY,
                                            reasons=list(extra.verdict.reasons) + [
                                                f"kept as secondary: '{primaries[0].candidate.keyword}' is this page's primary"])
                else:
                    demote_to_rejected(extra, RejectionCode.QUOTA_FULL,
                                       f"quota full: '{primaries[0].candidate.keyword}' is this page's primary and secondaries are full")
        owners = {}
        for record in sorted(records, key=lambda r: -keyword_strength(r, corpora)):
            if slot_of(record) != 'primary':
                continue
            key = normalize(record.candidate.keyword)
            if key in owners:
                winner = owners[key]
                demote_to_rejected(record, RejectionCode.CANNIBALIZATION,
                                   f"cannibalization: '{record.candidate.keyword}' is already the primary of "
                                   f"{pages[winner.candidate.page_id].url}",
                                   mapped_page_id=winner.candidate.page_id)
            else:
                owners[key] = record
