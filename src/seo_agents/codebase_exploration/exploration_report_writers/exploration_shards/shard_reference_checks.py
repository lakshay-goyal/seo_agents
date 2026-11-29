"""Referential integrity across shards: every route, link, image and evidence id a shard cites must exist."""

from __future__ import annotations


def referential_errors(shards, evidence_ids):
    routes = {row['route_id'] for row in shards['routes.json']['routes']}
    links = {row['link_id'] for row in shards['links.json']['links']}
    images = {row['img_id'] for row in shards['images.json']['images']}
    errors = []

    def walk(obj, path):
        if isinstance(obj, dict):
            for key, value in obj.items():
                if key in {'used_on', 'shared_by', 'routes', 'lcp_candidate_on'} and isinstance(value, list):
                    errors.extend(f'{path}/{key}: unknown route {r}' for r in value if isinstance(r, str) and r.startswith('r_') and r not in routes)
                elif key == 'evidence' and isinstance(value, str) and value not in evidence_ids:
                    errors.append(f'{path}/evidence: missing {value}')
                else:
                    walk(value, f'{path}/{key}')
        elif isinstance(obj, list):
            for index, value in enumerate(obj):
                walk(value, f'{path}/{index}')
    for name, shard in shards.items():
        walk(shard, name)
        if name.startswith('pages/'):
            errors.extend(f'{name}: unknown link {i}' for i in shard.get('link_ids') or [] if i not in links)
            errors.extend(f'{name}: unknown image {i}' for i in shard.get('image_ids') or [] if i not in images)
    for rid in routes:
        if f'pages/{rid}.json' not in shards:
            errors.append(f'routes.json: no page shard for {rid}')
    return errors
