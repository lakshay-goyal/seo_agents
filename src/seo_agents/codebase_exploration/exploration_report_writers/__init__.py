"""Exploration report writers: everything codebase exploration writes under seo_reports/.

    repo_context_writer.py        RepoContextWriter: seo_reports/repo_context.json (collector results, references)
    site_model_writer.py          seo_reports/site_model/: index.json, site.json, pages/<page_id>.json
    exploration_writer.py         ExplorationWriter: write / load seo_reports/exploration/ (manifest, summary, routes,
                                  pages, metadata, ...) + lazy evidence/ + schemas/
    exploration_shards/           ExplorationShardRegistry + ExplorationShardBuilder: build every shard, the manifest
                                  and the cross-shard reference checks
    report_schema_validation.py   tiny JSON Schema validator and the exploration schemas
"""
