"""Find where a served value could come from: exact literals, data rows, i18n entries, composed templates, data-src hints.

AttributionCandidateFinder indexes the element index once (literal text, literal attributes, data records,
i18n values, mixed literal/expression templates) and answers candidate questions for one observed value.
"""

from __future__ import annotations

from collections import defaultdict
import re

from seo_agents.codebase_exploration.site_model.source_lens.value_field_records import value_field_record
from seo_agents.codebase_exploration.site_model.value_attribution.attribution_edit_records import data_kind, element_edit, parse_src_hint
from seo_agents.codebase_exploration.site_model.value_attribution.comparable_values import asset_key, casefolded_unescaped_text_or_empty

NON_COPY_ATTRS = {'id', 'class', 'classname', 'key', 'href', 'src', 'srcset', 'type', 'rel', 'role', 'for', 'htmlfor', 'style',
                  'target', 'name', 'variant', 'size', 'color', 'as', 'ref', 'slot', 'lang', 'loading', 'width', 'height', 'to'}
HEAD_CONTAINER_COMPONENT_TAGS = {'head', 'title', 'meta', 'helmet', 'head-component', 'svelte:head', 'nuxt-head', 'seo', 'nextseo', 'metadata'}


class AttributionCandidateFinder:
    """Candidate edit locations for one observed value, ranked page files first."""

    def __init__(self, ctx):
        self.ctx = ctx
        self.text = defaultdict(list)
        self.attrs = defaultdict(list)
        for element in ctx.index['elements']:
            if element.get('text_literal'):
                self.text[casefolded_unescaped_text_or_empty(element['text_literal'])].append(element)
            for name, value in element['attrs'].items():
                if 'literal' in value and value['literal']:
                    self.attrs[casefolded_unescaped_text_or_empty(value['literal'])].append((element, name))
        self.data = defaultdict(list)
        self.assets = defaultdict(list)
        self.data_values = []
        for record in ctx.index['data']:
            if record['kind'] == 'asset-ref':
                self.assets[asset_key(record['value'])].append(record)
                continue
            self.data[casefolded_unescaped_text_or_empty(record['value'])].append(record)
            if 3 <= len(record['value']) <= 300:
                self.data_values.append((casefolded_unescaped_text_or_empty(record['value']), record))
        # Elements whose text/attribute mixes literals and expressions: candidate templates for composed values.
        self.templates = []
        for element in ctx.index['elements']:
            for name, value in [(None, {'parts': element.get('text', [])})] + list(element['attrs'].items()):
                parts = value['parts'] if name is None else [value]
                exprs = [p for p in parts if 'expr' in p]
                if not exprs:
                    continue
                fragments = [casefolded_unescaped_text_or_empty(p['literal']) for p in parts if 'literal' in p] + \
                            [casefolded_unescaped_text_or_empty(f) for p in exprs for f in p.get('fragments', [])]
                refs = {r.casefold() for p in exprs for r in p.get('refs', [])}
                self.templates.append((element, name, [f for f in fragments if f], refs))
        self.i18n = defaultdict(list)
        for key, entries in ctx.index['i18n'].items():
            for entry in entries:
                self.i18n[casefolded_unescaped_text_or_empty(entry['value'])].append((key, entry))

    def snippet(self, file, line):
        lines = self.ctx.files.get(file, '').splitlines()
        return lines[line - 1].strip()[:200] if 0 < line <= len(lines) else ''

    def search(self, value, composition, page_files, *, attr_names=None, element_filter=None, hint_file=None):
        """Exact candidates for an observed value, best tier first.

        element_filter: optional predicate restricting element candidates (e.g. links may only be
        attributed to href-bearing elements, never to a heading that happens to share the label).
        hint_file: file named by instrumentation; its candidates rank first.
        """
        key = casefolded_unescaped_text_or_empty(value)
        if not key or len(key) < 2:
            return []
        found = []
        for element in self.text.get(key, []):
            if element_filter is None or element_filter(element):
                found.append({**element_edit(element, 'literal'), 'el': element['id']})
        for element, name in self.attrs.get(key, []):
            if element_filter is not None and not element_filter(element):
                continue
            if (attr_names is None and name.lower() not in NON_COPY_ATTRS and not name.lower().startswith(('data-', 'on', 'aria-hidden'))) \
                    or (attr_names is not None and name in attr_names):
                found.append({**element_edit(element, 'prop' if element['kind'] == 'component' else 'literal'),
                              'el': element['id'], 'attr': name})
        for record in self.data.get(key, []):
            suffix = record['file'].rsplit('.', 1)[-1].lower()
            kind = 'markdown' if record['kind'] == 'front-matter' else 'json' if suffix == 'json' else 'yaml' if suffix in {'yml', 'yaml'} else 'toml' if suffix == 'toml' else 'json'
            found.append({'kind': kind, 'file': record['file'], 'line': record['line'], 'pointer': record['pointer']})
        for i18n_key, entry in self.i18n.get(key, []):
            found.append({'kind': 'i18n', 'file': entry['file'], 'line': entry['line'], 'i18n_key': i18n_key, 'pointer': entry.get('pointer')})

        def tier(candidate):
            if hint_file and candidate['file'] == hint_file:
                return -1
            if candidate['file'] in page_files:
                return 0
            if candidate['file'] in composition:
                return 1
            if candidate['kind'] in {'i18n', 'json', 'yaml', 'markdown', 'toml'}:
                return 2
            return 3
        # An ancestor whose descendant text equals the value (e.g. <html> of an empty SPA shell
        # containing only <title>) is not the location; keep the innermost element.
        ids = {c['el'] for c in found if c.get('el')}
        ancestors = set()
        for element_id in ids:
            parent = self.ctx.by_id.get(element_id, {}).get('parent')
            while parent:
                ancestors.add(parent)
                parent = self.ctx.by_id.get(parent, {}).get('parent')
        found = [c for c in found if not c.get('el') or c['el'] not in ancestors or c.get('attr')]
        found.sort(key=lambda c: (tier(c), c['file'], c['line']))
        unique, seen = [], set()
        for candidate in found:
            identity = (candidate['file'], candidate['line'], candidate.get('pointer'), candidate.get('attr'))
            if identity not in seen:
                seen.add(identity)
                candidate['tier'] = tier(candidate)
                unique.append(candidate)
        return unique[:10]

    def composed(self, value, composition, page_files, attr=None):
        """Values assembled from data rows and a template (e.g. `{exp.role} at {exp.company}`)."""
        key = casefolded_unescaped_text_or_empty(value)
        if len(key) < 4:
            return None
        groups = defaultdict(list)
        for text, record in self.data_values:
            if text in key and len(text) >= 3:
                parent = record['pointer'].rsplit('/', 1)[0]
                groups[(record['file'], parent)].append(record)
        best = None
        for (file, parent), records in groups.items():
            covered = sum(len(casefolded_unescaped_text_or_empty(r['value'])) for r in records)
            if best is None or covered > best[0]:
                best = (covered, file, parent, records)
        letters = len(re.sub(r'\W', '', key))
        data_part = None
        if best and best[0] >= 0.5 * letters:
            covered, file, parent, records = best
            data_part = {'kind': data_kind(records[0]), 'file': file, 'line': min(r['line'] for r in records if r.get('line')) if any(r.get('line') for r in records) else None,
                         'pointer': parent, 'composed_from': sorted(r['pointer'] for r in records), 'scope': 'data', 'verify': 'grounded'}
            keys = {r['pointer'].rsplit('/', 1)[-1].casefold() for r in records}
        else:
            keys = set()
        template = None
        for element, name, fragments, refs in self.templates:
            if attr is not None and name not in (attr if isinstance(attr, set) else {attr}):
                continue
            if attr is None and name is not None:
                continue
            if not all(fragment in key for fragment in fragments):
                continue
            score = sum(len(f) for f in fragments) + 5 * len(keys & refs) + (3 if element['file'] in composition else 0)
            if (fragments or keys & refs) and (template is None or score > template[0]):
                template = (score, element)
        if data_part is None and template is None:
            return None
        if data_part is not None:
            edit = data_part
            if template:
                edit['template'] = {'file': template[1]['file'], 'line': template[1]['line'], 'col': template[1]['col']}
            return value_field_record(value, 'rendered', edit, 0.75 if template else 0.65, composed=True)
        element = template[1]
        return value_field_record(value, 'rendered', element_edit(element, 'computed', via='template with expressions; literal parts match',
                                                                  verify='heuristic'), 0.55, composed=True)

    def call_sites(self, file, limit=3):
        """Where a component file is used (call-site chain for gap packets)."""
        sites = []
        for usage in self.ctx.usages.get(file, [])[:limit]:
            sites.append({'file': usage['file'], 'line': usage['line'], 'snippet': self.snippet(usage['file'], usage['line'])})
        return sites

    def in_head(self, element):
        current, hops = element, 0
        while current and hops < 12:
            if (current.get('tag') or '').casefold() in HEAD_CONTAINER_COMPONENT_TAGS:
                return True
            current, hops = self.ctx.by_id.get(current.get('parent') or ''), hops + 1
        return False

    def expression_candidates(self, composition, page_files, attr=None, limit=10, head=False):
        """Elements printing an expression in this page's files: candidates when no literal matched.
        Head fields only consider head elements (title/meta/Helmet/svelte:head...), never body text."""
        found = []
        for element, name, _fragments, _refs in self.templates:
            if element['file'] not in page_files and element['file'] not in composition:
                continue
            if head != self.in_head(element):
                continue
            if (attr is None and name is not None) or (attr is not None and name not in (attr if isinstance(attr, set) else {attr})):
                continue
            found.append({**element_edit(element, 'computed'), 'el': element['id'], 'tier': 0 if element['file'] in page_files else 1,
                          **({'attr': name} if name else {})})
        found.sort(key=lambda c: (c['tier'], c['file'], c['line']))
        return found[:limit]


    def hinted(self, hint, value, attr_names=None):
        """Edit from build instrumentation (`data-src`), when the hinted element really produces the value."""
        parsed = parse_src_hint(hint)
        if not parsed:
            return None, None
        file, line, col = parsed
        if file not in self.ctx.files:
            return None, None
        elements = [e for e in self.ctx.by_file.get(file, []) if e['line'] == line]
        if col is not None:
            elements.sort(key=lambda e: abs((e.get('col') or 0) - col))
        key = casefolded_unescaped_text_or_empty(value)
        for element in elements:
            if attr_names is None and element.get('text_literal') and casefolded_unescaped_text_or_empty(element['text_literal']) == key:
                return element_edit(element, 'literal', verify='grounded', via='data-src'), element['id']
            for name, attr in element['attrs'].items():
                if (attr_names is None or name in attr_names) and casefolded_unescaped_text_or_empty(attr.get('literal')) == key and key:
                    kind = 'prop' if element['kind'] == 'component' else 'literal'
                    return element_edit(element, kind, attr=name, verify='grounded', via='data-src'), element['id']
        return None, file  # element known, value not literal there: rank that file's candidates first
