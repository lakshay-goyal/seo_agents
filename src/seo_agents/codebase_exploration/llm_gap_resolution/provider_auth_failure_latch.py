"""ProviderAuthFailureLatch: the run-wide fail-fast switch for gap workers after a provider rejects the credentials.

Once a model provider answers with an auth / credit error, every later gap task is answered 'failed' without a model
call (retrying with the same key cannot succeed). PROCESS_PROVIDER_AUTH_FAILURE_LATCH is the process-wide instance.
"""

from __future__ import annotations

import threading


class ProviderAuthFailureLatch:
    """Tripped once, stays tripped until reset(): a threading.Event (safe to set / check from the gap worker threads)
    plus the provider's error text for the 'failed' answers."""

    def __init__(self):
        self.tripped = threading.Event()
        self.reason = None

    def is_tripped(self):
        return self.tripped.is_set()

    def trip(self, reason):
        self.tripped.set()
        self.reason = reason

    def reset(self):
        self.tripped.clear()
        self.reason = None


PROCESS_PROVIDER_AUTH_FAILURE_LATCH = ProviderAuthFailureLatch()   # shared by every gap task in this process
