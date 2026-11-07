"""CrawlDiscoveryStage (graph node 'discover'): queue the next crawl wave from links seen on measured pages.

Pure Python. MAX_WAVES caps the number of crawl waves (the workflow also uses it for the recursion limit).
"""

from __future__ import annotations

import os

from seo_agents.shared.workflow_support.step_logger import log

MAX_WAVES = 40  # crawl waves; each costs two supersteps (measure_page, discover)


class CrawlDiscoveryStage:
    """Stage D crawl expansion: links seen on measured pages that are not measured yet (BFS waves)."""

    name = 'discover'

    def __call__(self, state):
        config = state['config']
        measured = state.get('measured', {})
        depth = dict(state.get('depth', {}))
        changed = True
        while changed:  # propagate click depth along observed edges
            changed = False
            for target, origin, _ in state.get('found', []):
                if origin in depth and (target not in depth or depth[origin] + 1 < depth[target]):
                    depth[target] = depth[origin] + 1
                    changed = True
        wave = state.get('wave', 0) + 1
        budget = config['max_pages'] - len(measured)
        max_depth = int(os.getenv('SEO_MAX_CRAWL_DEPTH', '10'))
        queued = {path for path, _, _ in state.get('frontier', [])}
        new, seen_new = [], set()
        for target, _, url in state.get('found', []):
            if target in measured or target in queued or target in seen_new:
                continue
            if depth.get(target) is not None and depth[target] > max_depth:
                continue
            seen_new.add(target)
            new.append((target, depth.get(target), url))
        frontier = new[:max(0, budget)] if wave <= MAX_WAVES else []
        update = {'frontier': frontier, 'depth': depth, 'wave': wave}
        if frontier:  # the manifest is rebuilt once, in attribute, with every crawled path
            log(f'crawl: {len(frontier)} new internal URLs discovered (measured {len(measured)})')
        return update
