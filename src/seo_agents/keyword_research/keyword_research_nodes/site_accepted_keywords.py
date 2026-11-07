"""SiteAcceptedKeywords: every page's accepted keyword records so far, shared (thread-safely) by the page loops.

The page loops of different pages run in parallel threads (ResearchLoopNode). JudgeKeywordCandidatesNode registers a page's accepted
records after each iteration; GenerateKeywordCandidatesNode reads them back so the generator sees this page's accepts plus every
other page's accepts so far and avoids proposing their intents again (anti-cannibalization).

This used to be a dict + Lock hidden inside KeywordResearchWorkflow; it is now one object the node factory hands
to exactly the two nodes that use it. KeywordResearchWorkflow.run() clears it at the start of every run.
"""

from __future__ import annotations

from threading import Lock


class SiteAcceptedKeywords:
    """Thread-safe {page_id: accepted KeywordRecords} for the whole site."""

    def __init__(self):
        self._accepted, self._accepted_lock = {}, Lock()

    def clear(self):
        """Forget every page's accepts (called once at the start of a run)."""
        with self._accepted_lock:
            self._accepted = {}

    def register_accepted(self, page_id, records):
        with self._accepted_lock:
            self._accepted[page_id] = list(records)

    def site_accepted(self, page_id, own):
        """This page's accepted records + every other page's accepts so far (the generator avoids their intents)."""
        with self._accepted_lock:
            others = [r for pid, rows in self._accepted.items() if pid != page_id for r in rows]
        return list(own) + others
