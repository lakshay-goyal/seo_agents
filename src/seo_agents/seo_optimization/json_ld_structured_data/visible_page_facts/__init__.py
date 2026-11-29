"""Facts for JSON-LD read from the page exactly as visitors see it (never invented).

Every function takes the on-page `ctx` (and the page plan where the plan adds visible content) and returns plain
values. Anything that cannot be read from the page is left out so the caller asks the owner instead.

Files, in reading order (one per schema.org fact family):
    page_text_facts.py                  absolute_percent_encoded_url_or_none(), page_url(), visible_text(), clean_label(), current_h1(),
                                        title_head(), meta_value(): helpers every other module builds on
    identity_and_contact_facts.py       same_as(), contact(), author(): Organization / Person identity
    image_and_video_facts.py            page_images(), logo(), video_objects_on_page(): ImageObject / VideoObject
    publication_date_facts.py           dates(): Article datePublished / dateModified
    offer_and_rating_facts.py           offers(), subscription(), rating(): Product / Offer / AggregateRating
    software_application_facts.py       features(), is_software(), is_web_app(), app_category(), operating_systems()
    how_to_and_faq_facts.py             steps(), questions(): HowTo / FAQPage
    showcase_facts.py                   showcase(): ItemList of featured projects or products
    breadcrumb_and_child_page_facts.py  known_pages(), trail(), children(): BreadcrumbList / CollectionPage
"""
