"""Check 21 (deterministic): the page's consolidated change proposals - fact-check verdicts applied, scope gate,
reference validation, dedup, the <=15-change view, the before/after checklist and keyword coverage.

All of that is PageChangeProposals (change_proposals/page_change_proposals.py); this check collects the proposals of
every earlier check in run order, asks for the consolidated set and adds the fact-check quality verdict, the review
preview HTML and the failed checks.
"""

from __future__ import annotations

from seo_agents.seo_optimization.change_proposals import expected_page_preview_renderer
from seo_agents.seo_optimization.change_proposals.page_change_proposals import PageChangeProposals
from seo_agents.seo_optimization.seo_check_framework.base_seo_check import BaseSeoCheck, check_result
from seo_agents.seo_optimization.seo_check_framework.page_context import PageContext


def check_qa(ctx, prior, writer=None):
    from seo_agents.seo_optimization.seo_check_framework.seo_check_factory import CHECK_RUN_ORDER  # factory imports this module
    page = PageContext.of(ctx, prior)
    proposals = PageChangeProposals.collect(page, CHECK_RUN_ORDER).consolidated()
    changes, more = proposals.changes, proposals.changes_more
    return check_result(data={'changes': changes, 'changes_more': more, 'advice': proposals.advice,
                              'client_inputs': proposals.client_inputs, 'site_changes': proposals.site_changes,
                              'checklist': proposals.checklist, 'keyword_coverage': proposals.keyword_coverage,
                              'quality': page.earlier_result_data('fact_check').get('quality'),
                              'expected_page_html': expected_page_preview_renderer.page_from_changes(changes + more, page),
                              'failed_checks': page.errors_of_failed_checks(),
                              'needs_prerender': proposals.needs_prerender})


class QaConsolidationCheck(BaseSeoCheck):
    """Check: Scope gate, reference validation, dedup/conflicts, the <=15-change view and the before/after checklist (deterministic)."""

    name = 'qa'
    skill = 'qa-consolidation'
    seo_category = 'quality_assurance'
    uses_model = False
    depends_on = ()

    def run(self, ctx, prior, writer):
        return check_qa(ctx, prior, writer)
