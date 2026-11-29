"""What every change `field` means: one row per field name in CHANGE_FIELD_MEANINGS.

A change proposal names the thing it changes with a dotted `field` ('head.title', 'headings.h1', 'images.alt',
'content.section[2]', 'platform.prerender'). Everything the stage needs to know about a field lives in its row:

    impact                  the change's impact when the check does not set one (high | medium | low)
    in_document_head        the field lives in <head> (or is a per-route identity signal: canonical, robots, lang);
                            on a shared shell/layout head these changes wait for prerendering / a per-route head
    page_specific           the value belongs to one route and must never be written into a shared shell/layout file
    per_rendered_instance   one change per rendered element (an alt, an anchor, a heading); a set_text / set_attr of it
                            on a shared template line would change every rendered item
    head_recipe_key         the key of the framework head recipe that says where this tag goes (title, description,
                            canonical, robots, json_ld, og); None when the recipe has no specific place for it
    claims_about_the_client the value is text that states facts about the client (fact-checked against the page facts)
    checklist_items         the before/after checklist rows (QA) a change to this field works on
    keyword_placement       the primary-keyword placement this field is ('title', 'h1', 'meta_description',
                            'first_100_words'), or None

Lookup (meaning_of_field): the name without its `[n]` index ('content.section[2]' -> 'content.section') is looked up
first; a name without its own row takes the row of its family ('head.og.title' -> 'head.og.', 'images.foo' ->
'images.'), and a name of no known family gets OTHER_FIELD.
"""

from __future__ import annotations

from dataclasses import dataclass

HIGH, MEDIUM, LOW = 'high', 'medium', 'low'
IMPACT_RANK = {HIGH: 0, MEDIUM: 1, LOW: 2}


@dataclass(frozen=True)
class ChangeFieldMeaning:
    """One row of CHANGE_FIELD_MEANINGS. `field` is a field name, or a family ending in '.' ('head.og.')."""

    field: str
    impact: str = LOW
    in_document_head: bool = False
    page_specific: bool = False
    per_rendered_instance: bool = False
    head_recipe_key: str | None = None
    claims_about_the_client: bool = False
    checklist_items: tuple = ()
    keyword_placement: str | None = None


def _head(field, impact, recipe=None, *, claims=False, checklist=(), placement=None):
    """A <head> field: in the document head and page specific."""
    return ChangeFieldMeaning(field, impact, in_document_head=True, page_specific=True, head_recipe_key=recipe,
                              claims_about_the_client=claims, checklist_items=checklist, keyword_placement=placement)


def _heading(level, impact=MEDIUM, *, page_specific=False, checklist=(), placement=None):
    """A heading element: one change per rendered heading, its text is a claim."""
    return ChangeFieldMeaning('headings.h' + str(level), impact, page_specific=page_specific, per_rendered_instance=True,
                              claims_about_the_client=True, checklist_items=checklist, keyword_placement=placement)


def _platform(name, impact=MEDIUM, *, checklist=()):
    """A hosting / server / build setting (op platform_config, site scope)."""
    return ChangeFieldMeaning('platform.' + name, impact, checklist_items=checklist)


CHANGE_FIELD_MEANINGS = (
    # ---------------------------------------------------------------- <head>
    _head('head.title', HIGH, 'title', claims=True, checklist=('title_tag', 'keyword_placement'), placement='title'),
    _head('head.description', HIGH, 'description', claims=True, checklist=('meta_description',),
          placement='meta_description'),
    _head('head.json_ld', MEDIUM, 'json_ld', checklist=('structured_data',)),
    _head('head.meta_keywords', LOW),
    _head('head.social', LOW, 'og', checklist=('social_meta',)),       # every Open Graph / X card tag in one insert
    _head('head.og.', LOW, 'og', checklist=('social_meta',)),          # head.og.title, head.og.image, ...
    _head('head.twitter.', LOW, 'og'),                                 # head.twitter.card
    _head('head.', LOW),
    # ---------------------------------------------------------------- headings
    _heading(1, HIGH, page_specific=True, checklist=('single_h1', 'keyword_placement'), placement='h1'),
    ChangeFieldMeaning('headings.h1_extra', MEDIUM, page_specific=True, per_rendered_instance=True,  # an extra H1 to demote
                       claims_about_the_client=True, checklist_items=('single_h1', 'keyword_placement')),
    _heading(2, checklist=('questions_answered',)),
    _heading(3, checklist=('questions_answered',)),
    _heading(4),
    _heading(5),
    _heading(6),
    ChangeFieldMeaning('headings.', MEDIUM, claims_about_the_client=True),
    # ---------------------------------------------------------------- body content
    ChangeFieldMeaning('content.direct_answer', HIGH, page_specific=True, claims_about_the_client=True,
                       checklist_items=('direct_answer', 'keyword_placement'), keyword_placement='first_100_words'),
    ChangeFieldMeaning('content.faq', MEDIUM, page_specific=True, claims_about_the_client=True,
                       checklist_items=('questions_answered',)),
    ChangeFieldMeaning('content.section', MEDIUM, page_specific=True, per_rendered_instance=True,
                       claims_about_the_client=True, checklist_items=('questions_answered',)),
    ChangeFieldMeaning('content.', MEDIUM, page_specific=True, claims_about_the_client=True),      # content.cta, ...
    ChangeFieldMeaning('freshness.', LOW, page_specific=True),                                     # freshness.published
    # ---------------------------------------------------------------- images
    ChangeFieldMeaning('images.alt', MEDIUM, per_rendered_instance=True, checklist_items=('image_alt_text',)),
    ChangeFieldMeaning('images.alt_template', MEDIUM, checklist_items=('image_alt_text',)),     # one template, every item
    ChangeFieldMeaning('images.', MEDIUM),                     # images.dimensions, .loading, .fetchpriority, .src
    # ---------------------------------------------------------------- links
    ChangeFieldMeaning('links.anchor', MEDIUM, per_rendered_instance=True),
    ChangeFieldMeaning('links.href', LOW, per_rendered_instance=True),
    ChangeFieldMeaning('links.rel', LOW, per_rendered_instance=True, checklist_items=('internal_link_rel',)),
    ChangeFieldMeaning('links.new', MEDIUM, page_specific=True),
    ChangeFieldMeaning('links.broken', HIGH),
    ChangeFieldMeaning('links.', LOW),                         # links.accessible_name, links.verify
    # ---------------------------------------------------------------- technical (per page)
    ChangeFieldMeaning('technical.canonical', HIGH, in_document_head=True, page_specific=True, head_recipe_key='canonical',
                       checklist_items=('canonical',)),
    ChangeFieldMeaning('technical.robots', HIGH, in_document_head=True, page_specific=True, head_recipe_key='robots'),
    ChangeFieldMeaning('technical.lang', MEDIUM, in_document_head=True, page_specific=True),        # <html lang>
    ChangeFieldMeaning('technical.lang_value', MEDIUM, in_document_head=True, page_specific=True),  # an invalid <html lang>
    ChangeFieldMeaning('technical.prerender', HIGH),
    ChangeFieldMeaning('technical.', MEDIUM),                  # technical.viewport, technical.hreflang
    # ---------------------------------------------------------------- platform and site files (site scope)
    _platform('prerender', HIGH, checklist=('served_html',)),
    _platform('per_route_head', HIGH),
    _platform('redirect', HIGH),
    _platform('soft_404', HIGH),
    ChangeFieldMeaning('platform.', MEDIUM),                   # https, hsts, favicon, compression, custom_404, ...
    ChangeFieldMeaning('site.', MEDIUM),                       # site.robots_txt, site.sitemap_xml, site.llms_txt
)
OTHER_FIELD = ChangeFieldMeaning('', LOW)                      # e.g. indexability.googlebot_meta

_BY_NAME = {row.field: row for row in CHANGE_FIELD_MEANINGS if not row.field.endswith('.')}
_FAMILIES_LONGEST_FIRST = sorted((row for row in CHANGE_FIELD_MEANINGS if row.field.endswith('.')),
                                 key=lambda row: -len(row.field))


def meaning_of_field(field):
    """The CHANGE_FIELD_MEANINGS row of a change field (see the module docstring for the lookup order)."""
    name = field.split('[', 1)[0]
    row = _BY_NAME.get(name)
    if row is not None:
        return row
    return next((family for family in _FAMILIES_LONGEST_FIRST if name.startswith(family.field)), OTHER_FIELD)


def default_impact(field):
    return meaning_of_field(field).impact


def is_head_field(field):
    return meaning_of_field(field).in_document_head


def is_page_specific(field):
    return meaning_of_field(field).page_specific


def is_per_rendered_instance(field):
    return meaning_of_field(field).per_rendered_instance


def head_recipe_key(field):
    return meaning_of_field(field).head_recipe_key


def makes_claims_about_the_client(field):
    return meaning_of_field(field).claims_about_the_client


def checklist_items_worked_on(field):
    return meaning_of_field(field).checklist_items


def keyword_placement_of(field):
    return meaning_of_field(field).keyword_placement
