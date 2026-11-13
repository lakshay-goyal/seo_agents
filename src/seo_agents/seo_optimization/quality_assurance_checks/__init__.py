"""Quality-assurance checks (seo_category 'quality_assurance'): checks of the proposals the earlier checks generated.

Files, in run order:
    fact_check_freshness_check.py  11 'fact_check'  every model-written claim checked against the page facts (one verdict
                                                    per change) + freshness
    qa_consolidation_check.py      21 'qa'          PageChangeProposals: verdicts, scope gate, dedup, <=15-change view,
                                                    before/after checklist (last)
"""
