"""TopicClusterBuilder: group pages whose primary keywords share a content word into topic clusters with one pillar.

Pages whose primaries share a content token (brand words excluded) form a cluster (union-find). The pillar is the
page whose primary is the broadest head: fewest tokens, then highest search volume, then shallowest URL. Every
PageKeywordPlan gets `cluster` = {'role': 'pillar' | 'cluster' | 'standalone', 'pillar_url', 'related_urls', ...}.
"""

from __future__ import annotations

from seo_agents.keyword_research.keyword_page_assignment.keyword_record_accessors import evidence_metric_value, slot_of
from seo_agents.keyword_research.keyword_text_normalization import stemmed_content_token_set


class TopicClusterBuilder:
    """Sets PageKeywordPlan.cluster on every plan."""

    def assign_clusters(self, pages, plans, records, business):
        """Pages whose primaries share a content token (brand words excluded) form a cluster; the pillar is the page
        whose primary is the broadest head (fewest tokens, then highest volume, then shallowest URL)."""
        brand = stemmed_content_token_set(getattr(business, 'brand', '') or '')
        heads = {pid: stemmed_content_token_set(plan.primary, drop=brand) for pid, plan in plans.items() if plan.primary}
        parent = {pid: pid for pid in heads}

        def root(pid):
            while parent[pid] != pid:
                parent[pid] = parent[parent[pid]]
                pid = parent[pid]
            return pid
        ids = list(heads)
        for i, left in enumerate(ids):
            for right in ids[i + 1:]:
                if heads[left] & heads[right]:
                    parent[root(right)] = root(left)
        groups = {}
        for pid in ids:
            groups.setdefault(root(pid), []).append(pid)
        volume = {}
        for record in records:
            if slot_of(record) == 'primary':
                volume[record.candidate.page_id] = evidence_metric_value(record, 'search_volume') or 0
        for plan in plans.values():
            plan.cluster = {'role': 'standalone', 'pillar_url': None, 'related_urls': []}
        for members in groups.values():
            if len(members) < 2:
                continue
            pillar = min(members, key=lambda p: (len(heads[p]), -volume.get(p, 0), pages[p].url.count('/'), pages[p].url))
            shared = sorted(set.intersection(*(heads[p] for p in members)) or set().union(*(heads[p] for p in members)))
            for pid in members:
                related = [pages[p].url for p in members if p != pid]
                plans[pid].cluster = {'role': 'pillar' if pid == pillar else 'cluster', 'pillar_url': pages[pillar].url,
                                      'related_urls': related, 'shared_terms': shared}
