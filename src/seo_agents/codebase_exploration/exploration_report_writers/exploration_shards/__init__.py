"""Exploration shards: build every seo_reports/exploration/ file from one site model (exploration_writer.py writes them).

ExplorationShardRegistry lists the shard files and the ExplorationShardBuilder method behind each; the builder is
composed of one mixin per shard family and owns the shared FACT / EDIT shapes and the evidence snippets.

Files in reading order:
    exploration_shard_registry.py   ExplorationShardRegistry (shard file -> builder method), build_exploration()
    exploration_shard_builder.py    ExplorationShardBuilder: route ids, host, evidence; edit() / method() / fact()
    route_and_page_shards.py        RouteAndPageShardsMixin: routes.json, pages/<route_id>.json
    image_and_link_shards.py        ImageAndLinkShardsMixin: images.json, links.json (deduplicated, used_on[])
    head_metadata_shards.py         HeadMetadataShardsMixin + RECIPES: metadata.json, structured_data.json
    keyword_and_entity_shards.py    KeywordAndEntityShardsMixin: keywords.json, entity.json
    site_level_shards.py            SiteLevelShardsMixin: performance.json, site.json, summary.json (token budget)
    edit_evidence_snippets.py       EditEvidenceSnippets: evidence/<ev_id>.json snippets, deduplicated, capped
    exploration_manifest.py         build_manifest_shard(): manifest.json (versions, lens banner, coverage, validation, files)
    shard_reference_checks.py       referential_errors(): every cited route / link / image / evidence id exists
    shard_json_formatting.py        short_content_hash(), route_id(), drop_empty_values_and_zero_counts(),
                                    strip_repository_root_paths(), compact_or_indented_json(), estimated_token_count()
"""
