"""Change proposals: the shape of one proposed change, the expected-page preview and site-wide changes.

Files, in reading order:
    change_field_meanings.py           CHANGE_FIELD_MEANINGS: what every change field means (impact, head, page specific, ...)
    page_change_proposals.py           make_change() + PageChangeProposals: a page's proposals from the checks to the
                                       consolidated set (verdicts, scope gate, dedup, view); the only place status changes
    before_after_checklist.py          the before/after checklist, keyword coverage and `serves` of a consolidated set
    change_operations.py               edit targets, advice, client inputs; ChangeOperations: every change operation as one tool
    expected_page_preview_renderer.py  ExpectedPagePreviewRenderer: typed content blocks -> escaped semantic HTML
    site_wide_change_builder.py        SiteWideChangeBuilder: changes shared by every page (after all checks ran)
"""
