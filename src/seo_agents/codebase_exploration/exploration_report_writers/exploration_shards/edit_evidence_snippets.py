"""EditEvidenceSnippets: source snippets behind each EDIT, written lazily to evidence/<ev_id>.json (never loaded by default)."""

from __future__ import annotations

import hashlib

from seo_agents.codebase_exploration.exploration_report_writers.exploration_shards.shard_json_formatting import short_content_hash

MAX_EVIDENCE = 3000


class EditEvidenceSnippets:
    """Snippets for EDITs, deduplicated by file:line:pointer; ids are content hashes."""

    def __init__(self, files):
        self.files = files or {}
        self.records = {}

    def add(self, edit, alternatives=None):
        file, line = edit.get('file'), edit.get('line')
        if file not in self.files or not isinstance(line, int):
            return None
        ev = 'ev_' + short_content_hash(f"{file}:{line}:{edit.get('pointer') or ''}")
        if ev not in self.records:
            if len(self.records) >= MAX_EVIDENCE:
                return None
            lines = self.files[file].splitlines()
            start = max(1, line - 3)
            self.records[ev] = {'ev_id': ev, 'file': file, 'line': line, 'start_line': start,
                                'snippet': [text[:300] for text in lines[start - 1:line + 3]],
                                'sha256': hashlib.sha256(self.files[file].encode()).hexdigest()[:16]}
        if alternatives:
            self.records[ev].setdefault('alternatives', alternatives[:10])
        return ev
