"""Schema.org JSON-LD for SEO proposals: visible facts -> @id graph nodes -> strict validation.

Files, in reading order:
    visible_page_facts/          facts read from the page exactly as visitors see them, one module per fact family
    json_ld_vocabulary.py        schema.org type families, property groups, value patterns; types_of(), lowercase_unicode_words_without_tags(), plain_text()
    json_ld_node_builders.py     node builders shared by the structured-data check and the article renderer
    json_ld_validation_rules.py  json_ld_issues() / prune_invalid_nodes(): walks the @graph, runs shared checks, then the per-@type rules;
                                 invalid optional nodes are pruned, never shipped
    json_ld_property_checks.py   checks shared by every node: JsonLdIssueCollector, URL/text values, require_property(), Offer, Rating
    json_ld_type_rules.py        JsonLdTypeRuleRegistry: one rule class per @type family, applied in a fixed order
"""
