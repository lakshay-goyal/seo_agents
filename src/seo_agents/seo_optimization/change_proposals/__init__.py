"""Change proposals: the shape of one proposed change, the expected-page preview and site-wide changes.

Files, in reading order:
    change_operations.py               ChangeOperations: atomic change schema, edit targets, scope gate, dedup
    expected_page_preview_renderer.py  ExpectedPagePreviewRenderer: typed content blocks -> escaped semantic HTML
    site_wide_change_builder.py        SiteWideChangeBuilder: changes shared by every page (after all checks ran)
"""
