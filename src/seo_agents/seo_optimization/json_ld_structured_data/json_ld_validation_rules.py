"""Validates a JSON-LD @graph against strict schema.org / Google rules and prunes invalid optional nodes.

Severity:
- `error`: the markup is wrong (bad @id/ref, bad URL/date/price/currency/enum, HTML or placeholders in text, content
  that is not visible on the page, self-serving or third-party ratings). Optional nodes with errors are pruned.
- `needs_input`: a property Google requires for the rich result is missing and only the owner can supply it
  (e.g. `Offer.price`, `VideoObject.uploadDate`). The node still describes the page; the owner is asked.
- `warning`: a recommended property is missing or the feature no longer earns a rich result (FAQ, HowTo).

Sources: developers.google.com/search/docs/appearance/structured-data/* (sd-policies, article, breadcrumb, product-snippet,
review-snippet, software-app, video, organization, site-names) as of 2026-11.

Files: json_ld_vocabulary.py (types and patterns), json_ld_property_checks.py (checks shared by every node) and
json_ld_type_rules.py (one rule class per @type family, kept in JsonLdTypeRuleRegistry). This module walks the
@graph, runs the shared checks, then the type rules in registry order, and prunes invalid optional nodes.
"""

from __future__ import annotations

from seo_agents.seo_optimization.json_ld_structured_data.json_ld_vocabulary import (
    ABS_URL, CONTEXT, DATE_PROPS, ISO_8601_DATE_OR_DATETIME, KNOWN_BY_LOWER, TEXT_PROPS, URL_PROPS, is_ref, types_of)
from seo_agents.seo_optimization.json_ld_structured_data.json_ld_property_checks import (JsonLdIssueCollector,
                                                                                         wrap_in_list_unless_list,
                                                                                         check_text_values,
                                                                                         check_url_values)
from seo_agents.seo_optimization.json_ld_structured_data.json_ld_type_rules import JsonLdTypeRuleRegistry

JSON_LD_TYPE_RULES = JsonLdTypeRuleRegistry()


def _check_node(issues, node, ids, visible, top=True):
    kinds = types_of(node)
    if not kinds:
        issues.add('error', node, '@type', 'node without @type')
        return
    for kind in kinds:
        proper = KNOWN_BY_LOWER.get(kind.lower())
        if proper and proper != kind:
            issues.add('error', node, '@type', f'unknown type {kind!r}: schema.org types are case-sensitive, use {proper!r}')
    for prop, value in node.items():
        if prop in URL_PROPS:
            check_url_values(issues, node, prop, value)
        elif prop in DATE_PROPS:
            for item in wrap_in_list_unless_list(value):
                if not isinstance(item, str) or not ISO_8601_DATE_OR_DATETIME.match(item):
                    issues.add('error', node, prop, f'must be ISO 8601, got {item!r}')
        elif prop in TEXT_PROPS:
            check_text_values(issues, node, prop, value, visible)
        for item in wrap_in_list_unless_list(value):
            if is_ref(item) and item['@id'] not in ids:
                issues.add('error', node, prop, f'reference {item["@id"]} does not resolve in the @graph')
            elif isinstance(item, dict) and '@type' in item and prop != '@context':
                _check_node(issues, item, ids, visible, top=False)

    if not top and set(node) <= {'@type', '@id', 'name', 'url'}:
        return  # a nested stub ({"@type": "WebPage", "@id": ...}) identifies an entity; it is not a full description

    for rule in JSON_LD_TYPE_RULES.rules_for(kinds, node):
        rule.check(issues, node, kinds, visible, top)


def json_ld_issues(data, *, visible=None):
    """All issues of a `{'@context', '@graph'}` document. `visible`: normalized visible text (see `lowercase_unicode_words_without_tags`) used to
    check that FAQ/HowTo/rating text is on the page; None skips the visibility checks."""
    issues = JsonLdIssueCollector()
    if not isinstance(data, dict) or data.get('@context') not in (CONTEXT, CONTEXT + '/', 'http://schema.org'):
        issues.add('error', None, '@context', '@context must be https://schema.org')
        return issues.rows
    graph = data.get('@graph')
    if not isinstance(graph, list) or not graph:
        issues.add('error', None, '@graph', '@graph must be a non-empty list')
        return issues.rows
    ids = {}
    for node in graph:
        node_id = node.get('@id') if isinstance(node, dict) else None
        if not node_id:
            issues.add('error', node, '@id', 'every top-level node needs an @id')
            continue
        if not ABS_URL.match(node_id.split('#')[0] or 'x') or '#' not in node_id:
            issues.add('error', node, '@id', f'@id must be an absolute URL with a #fragment, got {node_id!r}')
        if node_id in ids:
            issues.add('error', node, '@id', f'duplicate @id {node_id}')
        ids[node_id] = node
    for node in graph:
        if isinstance(node, dict):
            issues.owner = node.get('@id')
            _check_node(issues, node, ids, visible)
    issues.owner = None
    return issues.rows


def errors_of(rows):
    return [r for r in rows if r['level'] == 'error']


def prune_invalid_nodes(data, *, visible=None, keep=()):
    """Drop top-level nodes that have errors (except `keep` @ids) and refs to them, until the graph is clean.
    Returns (data, issues, dropped)."""
    dropped = []
    for _ in range(10):
        rows = json_ld_issues(data, visible=visible)
        bad = {r['id'] for r in errors_of(rows) if r['id'] and r['id'] not in keep}
        bad &= {n.get('@id') for n in data['@graph']}
        if not bad:
            return data, rows, dropped
        dropped += [{'@id': n['@id'], '@type': n.get('@type'),
                     'errors': [r['message'] for r in rows if r['id'] == n['@id'] and r['level'] == 'error']}
                    for n in data['@graph'] if n.get('@id') in bad]
        graph = [strip_refs(n, bad) for n in data['@graph'] if n.get('@id') not in bad]
        data = {**data, '@graph': graph}
    return data, json_ld_issues(data, visible=visible), dropped


def strip_refs(value, ids):
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if is_ref(v) and v['@id'] in ids:
                continue
            if isinstance(v, list):
                v = [strip_refs(i, ids) for i in v if not (is_ref(i) and i['@id'] in ids)]
                if not v:
                    continue
            else:
                v = strip_refs(v, ids)
            out[k] = v
        return out
    return value
