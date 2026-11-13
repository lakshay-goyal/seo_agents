"""Decide which candidate location a served value is attributed to, or record an attribution gap for the LLM worker.

Several equally good candidates keep the best guess with low confidence plus a `candidates` list and queue a
gap item; no candidate falls back to the source lens edit, a composed template, or an honest `edit: None`.
Never invents a `line: 1` location.
"""

from __future__ import annotations

from seo_agents.codebase_exploration.site_model.source_lens.edit_insertion_points import CMS_FAMILIES
from seo_agents.codebase_exploration.site_model.value_attribution.comparable_values import casefolded_unescaped_text_or_empty
from seo_agents.shared.exploration_contract.page_field_record import (EDIT_KIND_ADD, EDIT_KIND_CMS, EDIT_KIND_COMPUTED,
                                                                       UNLOCATED_EDIT_KINDS, field_record,
                                                                       platform_managed_edit_reference)


class AttributionDecider:
    """Picks one edit per observed value; owns the gap queue and the page currently being attributed."""

    def __init__(self, ctx, candidate_finder):
        self.ctx = ctx
        self.candidate_finder = candidate_finder
        self.gaps = []
        self.cms = ctx.fingerprint.get('primary') in CMS_FAMILIES
        # The page being attributed (set by ServedValueAttributor.attribute; current_attr per field).
        self.current_composition, self.current_page_files, self.current_attr = set(), set(), None

    def unresolved(self, page, pointer, value, method, context=None, fallback=None):
        """No location matched: keep a real expression location (heuristic) or emit edit=None + gap."""
        if self.cms:
            edit = platform_managed_edit_reference(self.ctx.fingerprint.get('primary'), page.get('template'),
                                                   via='served value has no literal source; managed in the platform admin')
            return field_record(value, method, edit, 0.35, lens_agreement=False)
        candidates = self.candidate_finder.expression_candidates(self.current_composition, self.current_page_files, self.current_attr,
                                                                 head=pointer.startswith('/head/'))
        if len(candidates) == 1:
            chosen = {k: v for k, v in candidates[0].items() if k not in {'tier', 'el'}}
            chosen.update(verify='heuristic', via='only expression in the page files; literal value not in source')
            return field_record(value, method, chosen, 0.4, lens_agreement=False)
        if candidates:
            options = [{'id': 'c' + str(index + 1), **{k: v for k, v in c.items() if k != 'tier'}, 'snippet': self.candidate_finder.snippet(c['file'], c['line'])}
                       for index, c in enumerate(candidates)]
            self.gaps.append({'task': 'attribute_value', 'page_id': page['id'], 'url': page['url'], 'field': pointer,
                              'observed': value, 'candidates': options, 'template': page.get('template'), **(context or {})})
            return field_record(value, method, None, 0.2, candidates=options, gap='no-literal-source', lens_agreement=False)
        return field_record(value, method, None, 0.0, gap='no-source-match', lens_agreement=False)

    def decide(self, page, pointer, value, candidates, fallback=None, method='rendered', context=None):
        """Pick an edit; queue a gap when the best tier is ambiguous. Never invents a line-1 location."""
        if not candidates:
            if value and (fallback is None or not fallback.get('edit') or fallback['edit'].get('kind') in UNLOCATED_EDIT_KINDS):
                composed = self.candidate_finder.composed(value, self.current_composition, self.current_page_files,
                                                          attr=self.current_attr)
                if composed is not None:
                    return composed | {'method': method}
            if fallback and fallback.get('edit') and fallback['edit'].get('kind') != 'add' and isinstance(fallback['edit'].get('line'), int) \
                    and fallback['edit']['line'] > 0:
                edit = dict(fallback['edit'])
                if edit.get('kind') == 'literal' and casefolded_unescaped_text_or_empty(fallback.get('value')) != casefolded_unescaped_text_or_empty(value):
                    edit['kind'] = EDIT_KIND_CMS if self.cms else EDIT_KIND_COMPUTED
                    edit['via'] = 'source literal differs from served value: ' + str(fallback.get('value'))[:80]
                edit['verify'] = 'heuristic'
                return field_record(value, method, edit, 0.5, lens_agreement=False)
            if fallback and (fallback.get('edit') or {}).get('kind') == EDIT_KIND_CMS:
                return field_record(value, method, {**fallback['edit'], 'verify': 'heuristic'}, 0.4, lens_agreement=False)
            result = self.unresolved(page, pointer, value, method, context)
            if fallback and (fallback.get('edit') or {}).get('kind') == EDIT_KIND_ADD:
                result['add_target'] = fallback['edit']  # where a NEW value would go; not where this one comes from
            return result
        best = [c for c in candidates if c['tier'] == candidates[0]['tier']]
        chosen = {k: v for k, v in best[0].items() if k not in {'tier', 'el'}}
        if len(best) == 1:
            chosen.setdefault('verify', 'grounded')
            return field_record(value, method, chosen, 0.9 if best[0]['tier'] <= 1 else 0.75, el=best[0].get('el'))
        options = []
        for index, c in enumerate(candidates):
            option = {'id': 'c' + str(index + 1), **{k: v for k, v in c.items() if k != 'tier'}, 'snippet': self.candidate_finder.snippet(c['file'], c['line'])}
            sites = self.candidate_finder.call_sites(c['file']) if c.get('kind') in {'literal', 'computed'} else []
            if sites:
                option['call_sites'] = sites
            options.append(option)
        self.gaps.append({'task': 'attribute_value', 'page_id': page['id'], 'url': page['url'], 'field': pointer,
                          'observed': value, 'candidates': options, 'template': page.get('template'), **(context or {})})
        chosen['verify'] = 'heuristic'
        return field_record(value, method, chosen, 0.45, candidates=options, gap='attribution-ambiguous')
