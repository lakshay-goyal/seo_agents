"""SiteModelState: the shared LangGraph state every site-model stage reads and returns updates for.

Keys with a reducer (measured, depth, found, resolutions) are merged across the parallel Send branches.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict

from seo_agents.shared.workflow_support.langgraph_state_reducers import merge_dicts, merge_min_depth


class SiteModelState(TypedDict, total=False):
    config: dict
    snapshot: dict
    fingerprint: dict
    index: dict
    routes: Any
    learned: list
    limitations: list
    served: Any
    base_url: Any
    extra_urls: list
    pages: list
    manifest_notes: dict
    frontier: list
    measured: Annotated[dict, merge_dicts]
    depth: Annotated[dict, merge_min_depth]
    found: Annotated[list, operator.add]
    model_pages: list
    gaps: list
    ctx: Any
    performance: dict
    web_vitals_site: dict
    link_health: dict
    probes: dict
    tasks: list
    own_hosts: list
    wave: int
    resolutions: Annotated[list, operator.add]
    model: dict
