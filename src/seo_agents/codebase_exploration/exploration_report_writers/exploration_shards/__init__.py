"""Exploration shards: build every seo_reports/exploration/ file from one site model (exploration_writer.py writes them).

ExplorationShardBuilder builds every shard in one fixed order and owns the shared FACT / EDIT shapes and the evidence
snippets; build_exploration() compacts and scrubs what it builds.

Files in reading order:
    exploration_shard_builder.py    build_exploration(), compact_shard(), ExplorationShardBuilder: route ids, host,
                                    evidence; edit() / method() / fact(); one method per shard (routes, pages, images,
                                    links, metadata, structured data, keywords, entity, performance, site, summary)
    edit_evidence_snippets.py       EditEvidenceSnippets: evidence/<ev_id>.json snippets, deduplicated, capped
    exploration_manifest.py         build_manifest_shard(): manifest.json (versions, lens banner, coverage, validation, files)
    shard_reference_checks.py       referential_errors(): every cited route / link / image / evidence id exists
    shard_json_formatting.py        short_content_hash(), route_id(), drop_empty_values_and_zero_counts(),
                                    strip_repository_root_paths(), compact_or_indented_json(), estimated_token_count()
"""
