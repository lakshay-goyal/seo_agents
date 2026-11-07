"""images.json and links.json: deduplicated images and links with used_on[] route ids and edit pointers."""

from __future__ import annotations

from urllib.parse import urlsplit

from seo_agents.codebase_exploration.exploration_report_writers.report_schema_validation import EXPLORATION_SCHEMA_VERSION
from seo_agents.codebase_exploration.exploration_report_writers.exploration_shards.shard_json_formatting import short_content_hash
from seo_agents.codebase_exploration.source_code_analysis.page_content.href_kind_rules import HrefKindRule, href_kind, is_contact_href, is_fragment_href


# links.json kind of a measured link (href stripped), first matching rule wins; the shared fragment / contact tests
# come from href_kind_rules.py. No match -> own-host check in link_kind().
LINK_KIND_RULES_IN_PRIORITY_ORDER = (
    HrefKindRule('js-only', matches=lambda href, link: href in {'', '#'} or href.startswith('javascript:')),
    HrefKindRule('anchor', matches=lambda href, link: is_fragment_href(href)),
    HrefKindRule('contact', matches=lambda href, link: is_contact_href(href)),
    HrefKindRule('internal', matches=lambda href, link: link.get('kind') == 'internal'),
)


class ImageAndLinkShardsMixin:
    """ExplorationShardBuilder shards for images.json and links.json (each also returns ids per page)."""

    def images(self):
        by_key = {}
        page_ids = {}
        for page in self.pages:
            ids = []
            for image in page['images']:
                key = image.get('src') or (image.get('edit') or {}).get('file', '') + str((image.get('edit') or {}).get('line'))
                img = 'img_' + short_content_hash(key)
                ids.append(img)
                record = by_key.get(img)
                if record is None:
                    alt = image.get('alt')
                    alt_edit = image.get('alt_edit') or {}
                    alt_status = ('missing' if alt is None else 'empty' if alt == '' else
                                  'expression' if alt_edit.get('kind') in {'computed', 'prop'} or image.get('alt_expression') else 'literal')
                    natural, rendered = image.get('natural') or [], image.get('rendered') or []
                    overserve = None
                    if natural and rendered and natural[0] and rendered[0]:
                        ratio = natural[0] / max(1, rendered[0])
                        overserve = {'1x': round(ratio, 2), '2x': round(ratio / 2, 2)}
                    record = {'img_id': img, 'src': image.get('src'), 'asset_file': image.get('asset_file'),
                              'bytes': image.get('transfer_bytes') or image.get('size_bytes'), 'natural': natural or image.get('intrinsic'),
                              'rendered': rendered, 'dpr_overserve': overserve, 'format': image.get('format'),
                              'loading': image.get('loading'), 'fetchpriority': image.get('fetchpriority'),
                              'dimensions_set': bool(image.get('width') and image.get('height')), 'srcset': image.get('srcset'),
                              'above_fold': image.get('above_fold'), 'alt': alt, 'alt_status': alt_status,
                              'alt_edit': self.edit(image.get('alt_edit')), 'src_edit': self.edit(image.get('edit')),
                              'section': image.get('section'), 'used_on': []}
                    by_key[img] = record
                if self.rid[page['id']] not in record['used_on']:
                    record['used_on'].append(self.rid[page['id']])
            page_ids[page['id']] = list(dict.fromkeys(ids))
        # LCP candidate: first above-the-fold image of a route (lazy-loading it delays LCP).
        for page in self.pages:
            first = next((i for i in page['images'] if i.get('above_fold')), None)
            record = by_key.get('img_' + short_content_hash(first.get('src') or '')) if first is not None and first.get('src') else None
            if record is not None:
                record.setdefault('lcp_candidate_on', []).append(self.rid[page['id']])
        return {'schema': EXPLORATION_SCHEMA_VERSION, 'images': list(by_key.values())}, page_ids

    def link_kind(self, link):
        """js-only | anchor | contact | internal | external for links.json (LINK_KIND_RULES_IN_PRIORITY_ORDER on the
        stripped href; no match -> internal when the resolved host is the site's own host, else external)."""
        href = str(link.get('href') or '').strip()
        kind = href_kind(LINK_KIND_RULES_IN_PRIORITY_ORDER, href, link)
        if kind is not None:
            return kind
        host = (urlsplit(link.get('resolved') or href).hostname or '').lower()
        own = {self.host, ((self.site.get('served') or {}).get('canonical_host') or {}).get('requested', '').split('://')[-1]}
        if not host or host in own or host.removeprefix('www.') in {o.removeprefix('www.') for o in own if o}:
            return 'internal'
        return 'external'

    def links(self):
        by_key, page_ids = {}, {}
        for page in self.pages:
            ids = []
            for link in page['links']['out']:
                edit = link.get('edit') or {}
                key = f"{link.get('href')}|{link.get('anchor')}|{edit.get('file')}:{edit.get('line')}"
                lid = 'lnk_' + short_content_hash(key)
                ids.append(lid)
                record = by_key.get(lid)
                if record is None:
                    record = {'link_id': lid, 'href': link.get('href'), 'resolved': link.get('resolved') if link.get('resolved') != link.get('href') else None,
                              'anchor': link.get('anchor'), 'kind': self.link_kind(link), 'rel': link.get('rel'), 'target': link.get('target'),
                              'status': link.get('status'), 'state': link.get('state'), 'redirect_chain': link.get('redirect_chain'), 'section': link.get('section'),
                              'in_main': link.get('in_main'), 'in_chrome': link.get('in_chrome'), 'href_edit': self.edit(edit), 'anchor_edit': self.edit(link.get('anchor_edit')),
                              'used_on': []}
                    by_key[lid] = record
                if self.rid[page['id']] not in record['used_on']:
                    record['used_on'].append(self.rid[page['id']])
            page_ids[page['id']] = list(dict.fromkeys(ids))
        return {'schema': EXPLORATION_SCHEMA_VERSION, 'links': list(by_key.values())}, page_ids
