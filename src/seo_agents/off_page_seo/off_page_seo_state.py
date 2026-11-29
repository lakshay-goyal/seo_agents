"""OffPageSeoState: what every node of the off-page workflow reads and writes, and the node names in graph order."""

from __future__ import annotations

from typing import Any, TypedDict

WORKFLOW_NODES = ('load', 'competitors', 'discover', 'deduplicate', 'evaluate', 'prioritize', 'outreach', 'ledger',
                  'monitor', 'measure', 'write')


class OffPageSeoState(TypedDict, total=False):
    # inputs
    reports_dir: str
    out_dir: str
    site_url: str | None
    cli_competitors: list
    strategies: list
    ledger_path: str
    # load
    profile: Any                 # TargetSiteProfile
    context: Any                 # DiscoveryContext (budgets, caches, unavailable sources)
    ledger: Any                  # OutreachLedger
    data_sources: dict
    # competitors / discover / deduplicate / evaluate / prioritize
    competitors: list
    opportunities: list
    dedupe_stats: dict
    # outreach / ledger / monitor / measure
    drafts_written: int
    draft_failures: list
    ledger_changes: dict
    ledger_counts: dict
    monitoring_events: list
    measurement: dict
    # write
    discovery: dict
    generated_at: str
    written: dict
    warnings: list
    errors: list
