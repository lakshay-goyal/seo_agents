"""On-page checks (seo_category 'on_page'): the content and HTML a writer edits on the page.

Files, in run order:
    search_intent_check.py                 1  'intent'            primary query, intent, journey stage (model)
    keyword_placement_check.py             2  'keyword_plan'      where target keywords appear, stuffing, gaps
    page_plan_check.py                     3  'page_plan'         title, meta, H1, outline, sections, FAQ (model)
    image_alt_and_internal_links_check.py  4  'media_links'       alt text, generic anchors, internal links (model)
    eeat_advice_check.py                   5  'advice'            E-E-A-T / AEO / GEO advice (model, optional)
    link_accessibility_check.py            7  'accessibility'     accessible link names, JS-only and broken links
    social_meta_check.py                   10 'social_meta'       Open Graph and X card tags
    head_hygiene_check.py                  12 'head_hygiene'      the current title / meta description hygiene (pixel widths: CHARACTER_WIDTH_RULES_IN_PRIORITY_ORDER)
    heading_structure_check.py             13 'heading_structure' H1 count/visibility, heading hierarchy
    content_quality_check.py               14 'content_quality'   thin / near-duplicate / readability / placeholder copy
"""
