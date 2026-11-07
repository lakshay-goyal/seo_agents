"""ExplorationShardRegistry: which shard files exist and the builder method behind each, in build order.

build_exploration() builds them all from one site model, then compacts and scrubs every shard.
"""

from __future__ import annotations

from seo_agents.codebase_exploration.site_model.issue_ranking import build_issues
from seo_agents.codebase_exploration.exploration_report_writers.exploration_shards.exploration_shard_builder import ExplorationShardBuilder
from seo_agents.codebase_exploration.exploration_report_writers.exploration_shards.shard_json_formatting import drop_empty_values_and_zero_counts, strip_repository_root_paths


class ExplorationShardRegistry:
    """Shard file name -> ExplorationShardBuilder method (one place to add a site-wide shard)."""

    # images/links run first (they also return the per-page ids), then routes, these, the page shards and summary.
    SITE_WIDE_SHARDS = (('metadata.json', ExplorationShardBuilder.metadata),
                        ('structured_data.json', ExplorationShardBuilder.structured_data),
                        ('performance.json', ExplorationShardBuilder.performance),
                        ('performance_history.json', ExplorationShardBuilder.performance_history),
                        ('keywords.json', ExplorationShardBuilder.keywords),
                        ('entity.json', ExplorationShardBuilder.entity),
                        ('site.json', ExplorationShardBuilder.site_shard))

    @classmethod
    def build_all(cls, builder, model):
        """{relative path: shard} in write order: routes, images, links, site-wide shards, pages/<route_id>, summary."""
        images, image_ids = builder.images()
        links, link_ids = builder.links()
        shards = {'routes.json': builder.routes(), 'images.json': images, 'links.json': links}
        for file_name, build_shard in cls.SITE_WIDE_SHARDS:
            shards[file_name] = build_shard(builder)
        for page in builder.pages:
            shards[f"pages/{builder.rid[page['id']]}.json"] = builder.page(page, link_ids[page['id']], image_ids[page['id']])
        shards['summary.json'] = builder.summary(build_issues(model, builder.rid, hosting=model['site'].get('hosting')))
        return shards


def build_exploration(model, *, files=None, deterministic=None, roots=()):
    """Return ({relative path: object}, {ev_id: object}, builder) for the sharded layout."""
    builder = ExplorationShardBuilder(model, files=files, deterministic=deterministic)
    shards = ExplorationShardRegistry.build_all(builder, model)
    cleaned = {}
    for name, shard in shards.items():
        out = drop_empty_values_and_zero_counts(strip_repository_root_paths(shard, roots))
        for key in ('issues', 'routes', 'images', 'links'):
            if key in shard and key not in out:
                out[key] = [] if isinstance(shard[key], list) else {}
        cleaned[name] = out
    shards = cleaned
    evidence = {ev: drop_empty_values_and_zero_counts(strip_repository_root_paths(record, roots)) for ev, record in builder.evidence.records.items()}
    return shards, evidence, builder
