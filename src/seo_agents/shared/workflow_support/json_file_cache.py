"""On-disk JSON cache with a lifetime, shared by the keyword data providers and the competitor page fetcher.

One file per entry: <directory>/<key[:2]>/<key>.json = {"stored_at": epoch seconds, "endpoint": ..., "data": ...}.
Keys are sha256 hashes of (method, url, params, payload); credentials are never part of a key and never stored.

    JsonFileCache(directory, ttl_days, enabled)   get(key) -> data | None (missing, unreadable or expired)
                                                  set(key, data, endpoint=...) (a failed write is logged, never raised)
    JsonFileCache.key(method, url, params, payload)   the cache key
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import time
from typing import Any

from seo_agents.shared.workflow_support.step_logger import log


class JsonFileCache:
    """JSON entries on disk, each valid for `ttl_days`; `enabled=False` turns every get/set into a no-op."""

    def __init__(self, directory: str | Path, ttl_days: float = 14, enabled: bool = True):
        self.directory = Path(directory)
        self.ttl_seconds = ttl_days * 86400
        self.enabled = enabled

    @staticmethod
    def key(method: str, url: str, params: Any = None, payload: Any = None) -> str:
        blob = json.dumps([method.upper(), url, params, payload], sort_keys=True, default=str)
        return hashlib.sha256(blob.encode('utf-8')).hexdigest()

    def _path(self, key):
        return self.directory / key[:2] / (key + '.json')

    def get(self, key: str):
        if not self.enabled:
            return None
        path = self._path(key)
        try:
            entry = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return None
        if time.time() - entry.get('stored_at', 0) > self.ttl_seconds:
            return None
        return entry.get('data')

    def set(self, key: str, data: Any, *, endpoint: str = ''):
        if not self.enabled:
            return
        path = self._path(key)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix('.tmp')
            tmp.write_text(json.dumps({'stored_at': time.time(), 'endpoint': endpoint, 'data': data}), encoding='utf-8')
            tmp.replace(path)
        except OSError as error:
            log('keyword providers: cache write failed (' + type(error).__name__ + ')')
