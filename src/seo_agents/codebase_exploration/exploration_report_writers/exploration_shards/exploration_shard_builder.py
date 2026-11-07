"""ExplorationShardBuilder: one site model in, every exploration shard out; owns the shared FACT / EDIT shapes.

Each shard family lives in its own mixin module (routes + pages, images + links, head metadata + structured data,
keywords + entity, site-level); this class adds the shared state (route ids, host, evidence) and the shapes they use.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from seo_agents.codebase_exploration.exploration_report_writers.exploration_shards.edit_evidence_snippets import EditEvidenceSnippets
from seo_agents.codebase_exploration.exploration_report_writers.exploration_shards.head_metadata_shards import HeadMetadataShardsMixin
from seo_agents.codebase_exploration.exploration_report_writers.exploration_shards.image_and_link_shards import ImageAndLinkShardsMixin
from seo_agents.codebase_exploration.exploration_report_writers.exploration_shards.keyword_and_entity_shards import KeywordAndEntityShardsMixin
from seo_agents.codebase_exploration.exploration_report_writers.exploration_shards.route_and_page_shards import RouteAndPageShardsMixin
from seo_agents.codebase_exploration.exploration_report_writers.exploration_shards.shard_json_formatting import route_id
from seo_agents.codebase_exploration.exploration_report_writers.exploration_shards.site_level_shards import SiteLevelShardsMixin

EDIT_KEYS = ('kind', 'file', 'line', 'col', 'end_line', 'end_col', 'pointer', 'attr', 'prop', 'i18n_key', 'via', 'anchor',
             'insert', 'scope', 'template_n', 'in_loop', 'src_hint', 'verify', 'resolved_by', 'composed_from')


class ExplorationShardBuilder(RouteAndPageShardsMixin, ImageAndLinkShardsMixin, HeadMetadataShardsMixin,
                              KeywordAndEntityShardsMixin, SiteLevelShardsMixin):
    """Builds every exploration shard (routes, pages, images, links, metadata, ...) from one site model."""

    def __init__(self, model, files=None, deterministic=None):
        self.model = model
        self.site = model['site']
        self.pages = [p for p in model['pages'].values()]
        self.rid = {p['id']: route_id(p) for p in self.pages}
        self.evidence = EditEvidenceSnippets(files)
        self.deterministic = deterministic or {}
        canonical = (self.site.get('served') or {}).get('canonical_host') or {}
        self.host = canonical.get('host') or urlsplit((self.site.get('serve') or {}).get('base_url') or '').hostname or 'site'
        fp = self.site.get('framework') or {}
        self.framework = fp.get('primary')

    def edit(self, edit, alternatives=None):
        if not isinstance(edit, dict) or not edit.get('kind'):
            return None
        out = {k: edit[k] for k in EDIT_KEYS if edit.get(k) not in (None, '', [], {})}
        if out['kind'] == 'cms':
            out['kind'] = 'platform'
        shared = [self.rid[p] for p in edit.get('shared_by') or [] if p in self.rid]
        if len(shared) > 1:
            out['shared_by'] = sorted(shared)
        ev = self.evidence.add(edit, alternatives)
        if ev:
            out['evidence'] = ev
        return out

    def method(self, method):
        if method == 'rendered':
            return 'rendered@' + self.host
        if method == 'raw-html':
            return 'raw@' + self.host
        if method in {'llm'}:
            return 'llm'
        return 'source' if method and method != 'none' else 'none'

    def fact(self, field, value_key='value'):
        if not isinstance(field, dict) or field.get(value_key) in (None, ''):
            return None
        out = {'value': field[value_key], 'method': self.method(field.get('method')),
               'conf': round(float(field.get('confidence') or 0), 2), 'edit': self.edit(field.get('edit'), field.get('candidates'))}
        if field.get('grounding'):
            out['grounding'] = field['grounding']
        return out
