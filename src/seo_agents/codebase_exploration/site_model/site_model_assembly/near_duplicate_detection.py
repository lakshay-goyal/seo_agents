"""Near-duplicate pages: SimHash over word 3-grams of each page's main content, clustered by Hamming distance."""

from __future__ import annotations

from collections import Counter
import hashlib
import re


def simhash(text, bits=64):
    """SimHash of the text's word 3-grams (None under 8 words); a 3-gram that repeats is hashed once and counted
    as many times as it occurs."""
    tokens = re.findall(r'\w+', (text or '').casefold())
    if len(tokens) < 8:
        return None
    vector = [0] * bits
    for gram, count in Counter(' '.join(gram) for gram in zip(tokens, tokens[1:], tokens[2:])).items():
        digest = int(hashlib.md5(gram.encode()).hexdigest()[:16], 16)
        for bit in range(bits):
            vector[bit] += count if digest >> bit & 1 else -count
    return sum(1 << bit for bit in range(bits) if vector[bit] > 0)


def near_duplicates(pages, threshold=3):
    hashes = [(p['id'], p['url'], p['_simhash']) for p in pages if p.get('_simhash') is not None]
    clusters, used = [], set()
    for index, (pid, url, value) in enumerate(hashes):
        if pid in used:
            continue
        group = [(pid, url)]
        for other_id, other_url, other in hashes[index + 1:]:
            if other_id not in used and bin(value ^ other).count('1') <= threshold:
                group.append((other_id, other_url))
                used.add(other_id)
        if len(group) > 1:
            used.add(pid)
            clusters.append({'page_ids': [g[0] for g in group], 'urls': [g[1] for g in group],
                             'method': 'SimHash over word 3-grams of main content (Hamming <= %d of 64)' % threshold})
    return clusters
