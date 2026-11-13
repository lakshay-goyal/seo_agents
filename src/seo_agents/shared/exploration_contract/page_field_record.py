"""The page FIELD RECORD and the EDIT REFERENCE: the values of site_model/pages/<id>.json and where to change them.

Codebase exploration (step 3) writes every head tag, og / twitter property, heading, image and content block of a page
as a field record; the exploration report reader and the later stages read them back. This module is the one place
that knows the record's keys and vocabulary. The JSON keys and values are a data contract: they never change.

FIELD RECORD   {'value': ..., 'method': ..., 'edit': EDIT REFERENCE or None, 'confidence': 0..1, **extras}
               value        the measured (served / rendered) or declared (source) value; None when absent
               method       how the value was read (FIELD_METHODS): rendered, raw-html, source-literal, ...
               edit         where the value is changed; None when no source location was found
               confidence   0..1, how sure exploration is that `edit` is the right location
               extras       candidates (several equally good locations, a gap worker picks one), gap / gap_reason (why
                            no edit was found), lens_agreement (source and served value agree), source_declared,
                            note, via_template, grounding, el (element-index id), add_target

EDIT REFERENCE {'kind': ..., 'file': ..., 'line': ..., 'col': ..., **details}
               kind         SITE_MODEL_EDIT_KINDS: literal, prop, json, yaml, toml, markdown, i18n, computed, cms, add
               details      end_line / end_col (exact value span), pointer / i18n_key (data location), attr, via,
                            in_loop / template_n / data_source / scope / shared / shared_by (who else the edit changes),
                            verify (grounded | heuristic | failed), resolved_by, platform (cms edits)

The exploration shards (seo_reports/exploration/) store the same record in a compact FACT form, translated here and
nowhere else:
               field record                         shard FACT
               confidence 0.973                ->   conf 0.97
               method rendered / raw-html      ->   method rendered@<host> / raw@<host>; llm -> llm; others -> source
               edit kind cms                   ->   edit kind platform
               edit keys                       ->   only SHARD_EDIT_KEYS (empty values dropped)

    writing   field_record(), platform_managed_edit_reference()
    reading   is_field_record(), field_value(), field_method(), field_confidence(), field_edit(), edit_kind(),
              field_edit_reference(), head_field(), head_field_value(), social_tag_fields()
    shards    shard_method(), shard_confidence(), shard_edit_kind(), shard_edit_reference(), shard_fact()
"""

from __future__ import annotations

# ---------------------------------------------------------------- vocabulary: methods
FIELD_METHOD_NONE = 'none'                            # nothing was read (an empty field record)
FIELD_METHOD_RENDERED = 'rendered'                    # the rendered DOM (Playwright)
FIELD_METHOD_RAW_HTML = 'raw-html'                    # the served HTML before JavaScript
FIELD_METHOD_SOURCE_LITERAL = 'source-literal'        # a literal in the source code
FIELD_METHOD_SOURCE_EXPRESSION = 'source-expression'  # an expression in the source code (value unknown or computed)
FIELD_METHOD_SOURCE_I18N = 'source-i18n'              # a translation catalog value
FIELD_METHOD_FRONT_MATTER = 'front-matter'            # a content file's front matter
FIELD_METHOD_LLM = 'llm'                              # chosen by an LLM gap worker
FIELD_METHODS = frozenset({FIELD_METHOD_RENDERED, FIELD_METHOD_RAW_HTML, FIELD_METHOD_SOURCE_LITERAL,
                           FIELD_METHOD_SOURCE_EXPRESSION, FIELD_METHOD_SOURCE_I18N, FIELD_METHOD_FRONT_MATTER,
                           FIELD_METHOD_NONE, FIELD_METHOD_LLM})

# ---------------------------------------------------------------- vocabulary: edit kinds
EDIT_KIND_LITERAL = 'literal'      # a literal string in a template / script
EDIT_KIND_PROP = 'prop'            # a component prop passed by the caller
EDIT_KIND_JSON = 'json'
EDIT_KIND_YAML = 'yaml'
EDIT_KIND_TOML = 'toml'
EDIT_KIND_MARKDOWN = 'markdown'    # markdown body or front matter
EDIT_KIND_I18N = 'i18n'            # a translation catalog entry
EDIT_KIND_COMPUTED = 'computed'    # an expression: the line computes the value, it does not contain it
EDIT_KIND_CMS = 'cms'              # managed in a CMS / platform admin, not in the repository
EDIT_KIND_ADD = 'add'              # where a new tag goes (the value does not exist yet)

# Every edit kind the site model writes (the gap worker may answer every kind but `add`, in this order).
SITE_MODEL_EDIT_KINDS = (EDIT_KIND_LITERAL, EDIT_KIND_PROP, EDIT_KIND_JSON, EDIT_KIND_YAML, EDIT_KIND_TOML,
                         EDIT_KIND_MARKDOWN, EDIT_KIND_I18N, EDIT_KIND_COMPUTED, EDIT_KIND_CMS, EDIT_KIND_ADD)
# The value lives in a data file (with a pointer into it).
DATA_FILE_EDIT_KINDS = frozenset({EDIT_KIND_JSON, EDIT_KIND_YAML, EDIT_KIND_TOML, EDIT_KIND_MARKDOWN})
# The value lives in a data file or a translation catalog.
DATA_OR_TRANSLATION_EDIT_KINDS = DATA_FILE_EDIT_KINDS | {EDIT_KIND_I18N}
# The value comes from data, not from the template that renders it (data files, catalogs, the CMS).
DATA_DRIVEN_EDIT_KINDS = DATA_OR_TRANSLATION_EDIT_KINDS | {EDIT_KIND_CMS}
# The edit does not point at the value's own characters: an expression, the CMS, or an insertion point.
UNLOCATED_EDIT_KINDS = frozenset({EDIT_KIND_COMPUTED, EDIT_KIND_CMS, EDIT_KIND_ADD})

# ---------------------------------------------------------------- vocabulary: the exploration shard FACT form
SHARD_EDIT_KIND_PLATFORM = 'platform'
# Edit kinds the shards may contain (the report schema's enum, in its order).
SHARD_EDIT_KINDS = (EDIT_KIND_LITERAL, EDIT_KIND_JSON, EDIT_KIND_YAML, EDIT_KIND_TOML, EDIT_KIND_MARKDOWN, EDIT_KIND_I18N,
                    EDIT_KIND_PROP, EDIT_KIND_COMPUTED, EDIT_KIND_ADD, SHARD_EDIT_KIND_PLATFORM)
SHARD_EDIT_KIND_BY_SITE_MODEL_EDIT_KIND = {EDIT_KIND_CMS: SHARD_EDIT_KIND_PLATFORM}
# The edit reference keys a shard keeps, in this order.
SHARD_EDIT_KEYS = ('kind', 'file', 'line', 'col', 'end_line', 'end_col', 'pointer', 'attr', 'prop', 'i18n_key', 'via',
                   'anchor', 'insert', 'scope', 'template_n', 'in_loop', 'src_hint', 'verify', 'resolved_by', 'composed_from')
SHARD_CONFIDENCE_KEY = 'conf'


# ---------------------------------------------------------------- writing
def field_record(value=None, method=FIELD_METHOD_NONE, edit=None, confidence=0.0, **extras):
    """A field record {value, method, edit, confidence, **extras}; with no arguments, the empty record."""
    return {'value': value, 'method': method, 'edit': edit, 'confidence': confidence, **extras}


def platform_managed_edit_reference(platform, template_file=None, *, via=None):
    """Edit reference of a value managed in a CMS / platform admin (kind cms, verify heuristic): the platform name,
    why (`via`) when given, and the template that renders it when known."""
    edit = {'kind': EDIT_KIND_CMS, 'platform': platform, 'verify': 'heuristic'}
    if via:
        edit['via'] = via
    if template_file:
        edit['file'] = template_file
    return edit


# ---------------------------------------------------------------- reading
def is_field_record(item):
    """A dict that carries an `edit` key and no `file` key: a field record (or any record with an edit), not a bare
    edit reference."""
    return isinstance(item, dict) and 'edit' in item and 'file' not in item


def field_value(field):
    """The value of a field record; a bare (non-dict) value is returned as is."""
    if isinstance(field, dict):
        return field.get('value')
    return field


def field_method(field):
    """How the field's value was read (FIELD_METHODS), or None."""
    return field.get('method') if isinstance(field, dict) else None


def field_confidence(field):
    """The field's confidence (0..1), or None."""
    return field.get('confidence') if isinstance(field, dict) else None


def field_edit(field):
    """The field's edit reference (a dict), or None when it has none."""
    edit = field.get('edit') if isinstance(field, dict) else None
    return edit if isinstance(edit, dict) else None


def edit_kind(edit):
    """The kind of an edit reference (SITE_MODEL_EDIT_KINDS), or None."""
    return edit.get('kind') if isinstance(edit, dict) else None


def field_edit_reference(field, fallback=None):
    """Where a change to the field must be made: {edit, method, confidence (+ lens_agreement)}; without an edit, the
    `fallback` insertion point as {edit: fallback, method: 'add', confidence: None}; else None."""
    if isinstance(field, dict) and field.get('edit'):
        reference = {'edit': field['edit'], 'method': field.get('method'), 'confidence': field.get('confidence')}
        if field.get('lens_agreement') is not None:
            reference['lens_agreement'] = field['lens_agreement']
        return reference
    if fallback:
        return {'edit': fallback, 'method': 'add', 'confidence': None}
    return None


def head_field(record, name):
    """The field record of one <head> value (title, description, canonical, robots, lang, viewport, keywords, ...)
    of a page record or page context (anything with a `head` dict); None when absent."""
    head = record.get('head') if hasattr(record, 'get') else None
    return head.get(name) if isinstance(head, dict) else None


def head_field_value(record, name):
    """The value of one <head> field (head_field), or None."""
    return field_value(head_field(record, name))


def social_tag_fields(record, group):
    """{property: field record} of the `og` or `twitter` group of a page's head ({} when absent)."""
    fields = head_field(record, group)
    return fields if isinstance(fields, dict) else {}


# ---------------------------------------------------------------- the exploration shard FACT form
def shard_method(method, host):
    """A field method as the shards write it: rendered@<host>, raw@<host>, llm, source or none."""
    if method == FIELD_METHOD_RENDERED:
        return 'rendered@' + host
    if method == FIELD_METHOD_RAW_HTML:
        return 'raw@' + host
    if method == FIELD_METHOD_LLM:
        return FIELD_METHOD_LLM
    return 'source' if method and method != FIELD_METHOD_NONE else FIELD_METHOD_NONE


def shard_confidence(confidence):
    """A field confidence as the shards write it (`conf`): a float rounded to 2 places, 0 when missing."""
    return round(float(confidence or 0), 2)


def shard_edit_kind(kind):
    """A site-model edit kind as the shards write it (cms -> platform; every other kind unchanged)."""
    return SHARD_EDIT_KIND_BY_SITE_MODEL_EDIT_KIND.get(kind, kind)


def shard_edit_reference(edit):
    """An edit reference in the shard form: only SHARD_EDIT_KEYS with a value, the kind translated; None for an edit
    without a kind. The caller adds route ids (shared_by) and the evidence id."""
    if not isinstance(edit, dict) or not edit.get('kind'):
        return None
    out = {key: edit[key] for key in SHARD_EDIT_KEYS if edit.get(key) not in (None, '', [], {})}
    out['kind'] = shard_edit_kind(out['kind'])
    return out


def shard_fact(field, host, shard_edit, value_key='value'):
    """A field record as a shard FACT {value, method, conf, edit (+ grounding)}; None when the field has no value.
    `shard_edit(edit, candidates)` writes the edit reference (it also records the evidence snippet)."""
    if not isinstance(field, dict) or field.get(value_key) in (None, ''):
        return None
    out = {'value': field[value_key], 'method': shard_method(field.get('method'), host),
           SHARD_CONFIDENCE_KEY: shard_confidence(field.get('confidence')),
           'edit': shard_edit(field.get('edit'), field.get('candidates'))}
    if field.get('grounding'):
        out['grounding'] = field['grounding']
    return out
