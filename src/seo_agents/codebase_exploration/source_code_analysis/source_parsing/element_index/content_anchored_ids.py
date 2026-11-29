"""Content-anchored element IDs: IDs that survive inserted lines, computed from each element's tag path and fingerprint."""

from __future__ import annotations

from collections import defaultdict
import hashlib


FINGERPRINT_ATTRS = ('id', 'name', 'property', 'rel', 'itemprop', 'type', 'key', 'hreflang', 'http-equiv', 'slot')


def _fingerprint(element, with_text):
    attrs = element.get('attrs') or {}
    parts = [f'{name}={attrs[name].get("literal")}' for name in FINGERPRINT_ATTRS
             if name in attrs and isinstance(attrs[name].get('literal'), str)]
    if with_text and element.get('text_literal'):
        parts.append('t=' + element['text_literal'][:24])
    return '&'.join(parts)


def anchor_ids(elements):
    """Content-anchored element IDs for one file's records (in place).

    id = sha1(file | element path), where each path step is `tag{fingerprint}[n]` and n counts only
    earlier siblings with the same tag AND fingerprint. Inserting lines (or unrelated siblings) above
    an element no longer changes its ID; `line`/`col` keep the current location.
    """
    if not elements:
        return
    by_old = {e['id']: e for e in elements}
    ordered = sorted(elements, key=lambda e: (e['line'], e.get('col', 0)))
    counters = defaultdict(int)
    steps = {}
    for element in ordered:
        step = element['tag'] + '{' + _fingerprint(element, False) + '}'
        key = (element.get('parent'), step, _fingerprint(element, True))
        steps[element['id']] = f'{step}[{counters[key]}]'
        counters[key] += 1
    paths = {}

    def path_of(old):
        if old in paths:
            return paths[old]
        chain, current, guard = [], old, 0
        while current in by_old and guard < 200:
            chain.append(steps[current])
            current = by_old[current].get('parent')
            guard += 1
        paths[old] = '/'.join(reversed(chain))
        return paths[old]

    mapping, used = {}, set()
    for element in ordered:
        text_fp = _fingerprint(element, True)
        base = 'e_' + hashlib.sha1(f'{element["file"]}|{path_of(element["id"])}|{text_fp}'.encode()).hexdigest()[:12]
        new, n = base, 1
        while new in used:
            new, n = f'{base}~{n}', n + 1
        used.add(new)
        mapping[element['id']] = new
    for element in elements:
        element['id'] = mapping[element['id']]
        if element.get('parent') in mapping:
            element['parent'] = mapping[element['parent']]
