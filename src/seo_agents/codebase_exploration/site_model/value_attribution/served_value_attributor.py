"""ServedValueAttributor tool: attribute every measured (rendered or raw) page value to an edit location.

For each observed value the attributor tries, in order:
0. src hint        - build instrumentation stamped `data-src="file:line:col"` on the rendered node;
1. lens agreement  - the source lens already produced the same value for this field -> reuse its edit;
2. exact match     - a literal text/attribute in the element index (page files, then composition, then repo);
3. data match      - a JSON/YAML/front-matter string (edit.kind json|yaml|markdown + pointer);
4. i18n match      - a translation catalog value (edit.kind i18n + key);
5. template match  - the source value decorated by a title template / composed expression (computed + via);
6. otherwise       - the real expression location from the source lens (`computed`, verify=heuristic), or
                     `edit: null` with a gap. Never a `line: 1` placeholder.

Every edit carries `verify`: `grounded` (value seen at the cited span), `heuristic` (a plausible
expression/template location) or absent when there is no edit. Element-index extras
(end_line, end_col, in_loop, template_n, data_source, scope, shared, shared_by) are carried through.

Several equally good candidates -> the field keeps the best guess with low confidence
and a `candidates` list, and a gap item is queued for a small-model worker. The
model chooses a candidate ID; code fills file/line/col (doc §13 "constrain the answer").

This class attributes head, headings, images and content blocks itself and delegates candidate search
(AttributionCandidateFinder), the choice between candidates (AttributionDecider) and links (LinkAttributor).
"""

from __future__ import annotations

from collections import defaultdict
import copy
import json

from seo_agents.codebase_exploration.site_model.value_attribution.attribution_candidate_finder import AttributionCandidateFinder
from seo_agents.codebase_exploration.site_model.value_attribution.attribution_decider import AttributionDecider
from seo_agents.codebase_exploration.site_model.value_attribution.attribution_edit_records import data_kind, parse_src_hint
from seo_agents.codebase_exploration.site_model.value_attribution.comparable_values import asset_key, casefolded_unescaped_text_or_empty
from seo_agents.codebase_exploration.site_model.value_attribution.link_attributor import LinkAttributor
from seo_agents.shared.exploration_contract.page_field_record import (FIELD_METHOD_RAW_HTML, FIELD_METHOD_RENDERED,
                                                                       field_record, platform_managed_edit_reference)


class ServedValueAttributor:
    """Tool: map each served page value back to the source location that produces it."""

    def __init__(self, ctx, candidate_finder=None, decider=None, link_attributor=None):
        self.ctx = ctx
        self.candidate_finder = candidate_finder or AttributionCandidateFinder(ctx)
        self.decider = decider or AttributionDecider(ctx, self.candidate_finder)
        self.link_attributor = link_attributor or LinkAttributor(ctx, self.candidate_finder, self.decider)
        self.cms = self.decider.cms

    @property
    def gaps(self):
        """Attribution gap items queued for the LLM gap worker (owned by the decider)."""
        return self.decider.gaps

    def attribute(self, page, source, summary, lens):
        values = copy.deepcopy(source)
        composition = set(source.get('composition', []))
        page_files = {page['template']} | {f for f in composition if f.startswith(page['template'].rsplit('/', 1)[0])} if page.get('template') else set()
        self.decider.current_composition, self.decider.current_page_files, self.decider.current_attr = composition, page_files, None
        method = FIELD_METHOD_RENDERED if lens == 'rendered' else FIELD_METHOD_RAW_HTML
        args = (values, source, summary, method, composition, page_files, page)
        self._attribute_head(*args)
        self._attribute_headings(*args)
        self.link_attributor.attribute_links(*args)
        self._attribute_images(*args)
        self._attribute_blocks(*args)
        values['limitations'] = [l for l in values.get('limitations', []) if not l.startswith('Source lens:')]
        return values

    def _attribute_head(self, values, source, summary, method, composition, page_files, page):
        """Head fields, og/twitter, hreflang, JSON-LD and raw meta/link lists (in that order)."""
        head = values['head']
        hints = summary.get('src_hints') or {}
        where = (method, composition, page_files, page)
        self._attribute_head_field(head, hints, 'title', summary.get('title'), None, *where)
        self._attribute_head_field(head, hints, 'description', summary.get('description'), {'content'}, *where)
        self._attribute_head_field(head, hints, 'canonical', summary.get('canonical'), {'href'}, *where)
        self._attribute_head_field(head, hints, 'robots', summary.get('robots'), {'content'}, *where)
        self._attribute_head_field(head, hints, 'lang', summary.get('lang'), {'lang'}, *where)
        self._attribute_head_field(head, hints, 'viewport', summary.get('viewport'), {'content'}, *where)
        for group in ('og', 'twitter'):
            head[group] = self._attribute_social_group(head.get(group) or {}, summary.get(group) or {}, group, *where)
        head['hreflang'] = served_hreflang_records(summary, source)
        head['json_ld'] = served_json_ld_records(summary, source)
        head['canonical_count'] = summary.get('canonical_count')
        # Raw head <meta>/<link> lists (meta refresh, googlebot, charset, icon, preload, next/prev, amphtml); omitted when empty.
        meta_tags = raw_meta_tags(summary.get('meta'))
        if meta_tags:
            head['meta_tags'] = meta_tags
        head_links = raw_head_links(summary.get('head_links'))
        if head_links:
            head['head_links'] = head_links

    def _attribute_head_field(self, head, hints, key, observed, attr_names, method, composition, page_files, page):
        """One head field: absent | src hint | lens agreement | title-template agreement | candidate search + decision."""
        current = head.get(key) or field_record()
        if observed is None:
            if current.get('value') is not None:
                head[key] = field_record(None, method, current.get('edit'), 0.6, source_declared=current.get('value'),
                                               lens_agreement=False, note='declared in source but absent from the served page')
            else:
                head[key] = field_record(None, method, current.get('edit'), current.get('confidence') or 0.6)
            return
        edit, hint_file = self.candidate_finder.hinted(hints.get(key), observed, attr_names)
        if edit:
            head[key] = field_record(observed, method, edit, 0.98, lens_agreement=casefolded_unescaped_text_or_empty(current.get('value')) == casefolded_unescaped_text_or_empty(observed))
            return
        if casefolded_unescaped_text_or_empty(current.get('value')) == casefolded_unescaped_text_or_empty(observed) and current.get('edit'):
            head[key] = current | {'value': observed, 'method': method, 'confidence': 0.97, 'lens_agreement': True,
                                   'edit': {**current['edit'], 'verify': current['edit'].get('verify') or 'grounded'}}
            return
        via = current.get('via_template')
        if via and current.get('edit') and casefolded_unescaped_text_or_empty(observed).find(casefolded_unescaped_text_or_empty(current.get('value') or '').split('|')[0].strip()) >= 0:
            head[key] = current | {'value': observed, 'method': method, 'confidence': 0.85, 'lens_agreement': True}
            return
        candidates = self.candidate_finder.search(observed, composition, page_files, attr_names=attr_names, hint_file=hint_file)
        self.decider.current_attr = attr_names
        head[key] = self.decider.decide(page, '/head/' + key, observed, candidates, current, method)
        self.decider.current_attr = None

    def _attribute_social_group(self, declared, served, group, method, composition, page_files, page):
        """og / twitter: each property declared or served -> lens agreement, a decided served value, or absent."""
        merged = {}
        for name in sorted(set(declared) | set(served)):
            current = declared.get(name) or field_record()
            observed = served.get(name)
            if observed is not None and casefolded_unescaped_text_or_empty(current.get('value')) == casefolded_unescaped_text_or_empty(observed):
                merged[name] = current | {'value': observed, 'method': method, 'confidence': 0.95, 'lens_agreement': True}
            elif observed is not None:
                self.decider.current_attr = {'content'}
                merged[name] = self.decider.decide(page, f'/head/{group}/{name}', observed,
                                                   self.candidate_finder.search(observed, composition, page_files, attr_names={'content'}), current, method)
                self.decider.current_attr = None
            else:
                merged[name] = field_record(None, method, current.get('edit'), 0.6, source_declared=current.get('value'), lens_agreement=False)
        return merged

    def _attribute_headings(self, values, source, summary, method, composition, page_files, page):
        """Headings: reuse source edits by text (DOM order), otherwise search."""
        unused = list(source['headings'])
        headings = []
        observed_headings = summary.get('headings', [])
        for position, observed in enumerate(observed_headings):
            match = next((s for s in unused if s['level'] == observed['level'] and casefolded_unescaped_text_or_empty(s['text']) == casefolded_unescaped_text_or_empty(observed['text'])), None)
            if match:
                unused.remove(match)
                headings.append({**match, 'text': observed['text'], 'method': method, 'confidence': 0.95, 'lens_agreement': True,
                                 'path': observed.get('path'), 'visible': observed.get('visible'),
                                 **({'section': observed['section']} if not match.get('section') and observed.get('section') else {})})
                continue
            context = {'dom_path': observed.get('path'), 'section': observed.get('section'),
                       'neighbours': [h.get('text') for h in observed_headings[max(0, position - 1):position + 2] if h is not observed][:2]}
            edit, hint_file = self.candidate_finder.hinted(observed.get('src_hint'), observed['text'])
            if edit:
                decided = field_record(observed['text'], method, edit, 0.98)
            else:
                decided = self.decider.decide(page, f'/headings/{len(headings)}', observed['text'],
                                              self.candidate_finder.search(observed['text'], composition, page_files, hint_file=hint_file), None, method, context)
            headings.append({'level': observed['level'], 'text': observed['text'], 'el': decided.get('el'), 'method': method,
                             'edit': decided['edit'], 'confidence': decided['confidence'], 'section': observed.get('section'),
                             'path': observed.get('path'), 'visible': observed.get('visible'),
                             **({'candidates': decided['candidates']} if decided.get('candidates') else {}),
                             **({'gap': decided['gap']} if decided.get('gap') else {})})
        values['headings'] = headings
        values['source_only_headings'] = [{'level': s['level'], 'text': s['text'], 'edit': s['edit']} for s in unused][:30]

    def _attribute_images(self, values, source, summary, method, composition, page_files, page):
        """Images."""
        source_images = list(source['images'])
        images = []
        for observed in summary.get('images', []):
            name = (observed.get('src') or '').split('?')[0].rsplit('/', 1)[-1]
            match = next((s for s in source_images if s.get('alt') is not None and casefolded_unescaped_text_or_empty(s.get('alt')) == casefolded_unescaped_text_or_empty(observed.get('alt'))
                          and observed.get('alt')), None) or \
                next((s for s in source_images if s.get('src') and s['src'].split('?')[0].rsplit('/', 1)[-1] == name), None)
            if match is not None:
                source_images.remove(match)
            data_src = self.candidate_finder.assets.get(asset_key(observed.get('src'))) if match is None else None
            alt_edit = (match or {}).get('alt_edit')
            if match is None and observed.get('alt'):
                self.decider.current_attr = {'alt'}
                alt_field = self.candidate_finder.composed(observed['alt'], composition, page_files, attr={'alt'})
                self.decider.current_attr = None
                alt_edit = alt_field['edit'] if alt_field else None
            edit = (match or {}).get('edit') or ({'kind': data_kind(data_src[0]), 'file': data_src[0]['file'],
                                                  'line': data_src[0]['line'], 'pointer': data_src[0]['pointer'],
                                                  'scope': 'data', 'verify': 'grounded'} if data_src else None)
            if edit is None and observed.get('src_hint'):
                hinted = parse_src_hint(observed['src_hint'])
                if hinted and hinted[0] in self.ctx.files:
                    edit = {'kind': 'computed', 'file': hinted[0], 'line': hinted[1], 'col': hinted[2] or 0,
                            'verify': 'heuristic', 'via': 'data-src'}
            if edit is None and self.cms:
                edit = platform_managed_edit_reference(self.ctx.fingerprint.get('primary'), page.get('template'))
            record = {'src': observed.get('src'), 'resolved': observed.get('resolved'), 'alt': observed.get('alt'),
                      'alt_missing': observed.get('alt') is None, 'width': observed.get('width'), 'height': observed.get('height'),
                      'loading': observed.get('loading'), 'fetchpriority': observed.get('fetchpriority'),
                      'srcset': bool(observed.get('srcset')), 'natural': observed.get('natural'), 'rendered': observed.get('rendered'),
                      'above_fold': observed.get('above_fold'), 'transfer_bytes': observed.get('transfer_bytes'),
                      'format': (name.rsplit('.', 1)[-1].lower() if '.' in name else None), 'section': observed.get('section'),
                      'edit': edit, 'alt_edit': alt_edit, 'method': method,
                      **{k: observed[k] for k in ('visible', 'in_main', 'decoding') if observed.get(k) is not None},
                      **({'gap': 'no-source-match'} if edit is None else {}),
                      **({k: match[k] for k in ('asset_file', 'size_bytes', 'intrinsic') if k in match} if match else {})}
            if record['natural'] and record['natural'][0] and record['rendered'] and record['rendered'][0]:
                record['oversized_ratio'] = round(record['natural'][0] / max(1, record['rendered'][0]), 2)
            images.append(record)
        values['images'] = images

    def _attribute_blocks(self, values, source, summary, method, composition, page_files, page):
        """Content: repeated blocks keep their own locations, assigned in DOM order."""
        source_blocks = defaultdict(list)
        for block in source['content']['blocks']:
            source_blocks[casefolded_unescaped_text_or_empty(block['text'])].append(block)
        blocks = []
        for observed in summary.get('blocks', []):
            queue = source_blocks.get(casefolded_unescaped_text_or_empty(observed['text']))
            match = queue.pop(0) if queue else None
            edit = match['edit'] if match else None
            if edit is None:
                edit, hint_file = self.candidate_finder.hinted(observed.get('src_hint'), observed['text'])
                if edit is None:
                    candidates = self.candidate_finder.search(observed['text'], composition, page_files, hint_file=hint_file)
                    if len(candidates) == 1:
                        edit = {k: v for k, v in candidates[0].items() if k not in {'tier', 'el'}} | {'verify': 'grounded'}
            blocks.append({'tag': observed['tag'], 'text': observed['text'], 'section': observed.get('section'),
                           'in_main': observed.get('in_main'), 'edit': edit, 'method': method})
        values['content'] = {'main_words': summary.get('main_word_count'), 'total_words': summary.get('word_count'),
                             'blocks': blocks[:400], 'attributed_blocks': sum(1 for b in blocks if b['edit'])}


def served_hreflang_records(summary, source):
    """Served hreflang alternates, each with the edit of the source declaration of the same href (or None)."""
    return [{'hreflang': h.get('hreflang'), 'href': h.get('href'),
             'edit': next((s['edit'] for s in source['head'].get('hreflang', []) if casefolded_unescaped_text_or_empty(s.get('href')) == casefolded_unescaped_text_or_empty(h.get('href'))), None)}
            for h in summary.get('hreflang', [])]


def served_json_ld_records(summary, source):
    """Served JSON-LD items: types, validity, the edit of a source item sharing a type, and the parsed value.

    `value` (parsed JSON-LD, size-capped) lets the on-page stage merge existing nodes it does not regenerate."""
    return [{'types': item.get('types', []), 'valid': item.get('valid'), 'error': item.get('error'),
             'edit': next((s['edit'] for s in source['head'].get('json_ld', []) if set(s.get('types', [])) & set(item.get('types', []))), None),
             **({'value': item['value']} if item.get('value') is not None
                and len(json.dumps(item['value'], default=str)) <= 20000 else {})}
            for item in summary.get('json_ld', [])]


HEAD_LIST_CAP = 60


def raw_meta_tags(rows, cap=HEAD_LIST_CAP):
    """Served <meta> rows -> [{name, property, http_equiv, charset, content}] (only present keys), capped."""
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        item = {key: row.get(src) for key, src in (('name', 'name'), ('property', 'property'), ('http_equiv', 'http-equiv'),
                                                   ('charset', 'charset'), ('content', 'content')) if row.get(src) is not None}
        if item:
            out.append(item)
        if len(out) >= cap:
            break
    return out


def raw_head_links(rows, cap=HEAD_LIST_CAP):
    """Served <link> rows -> [{rel, href, as, hreflang, type, sizes}] (only present keys), capped."""
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        item = {key: row.get(key) for key in ('rel', 'href', 'as', 'hreflang', 'type', 'sizes') if row.get(key) is not None}
        if item.get('rel') or item.get('href'):
            out.append(item)
        if len(out) >= cap:
            break
    return out
