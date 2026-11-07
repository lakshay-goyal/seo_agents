"""The current UTC time as an ISO-8601 string, to the second, in the two spellings the reports use.

    utc_now_iso_with_z_suffix()   '2026-11-07T10:00:00Z'       provider provenance `retrieved_at` stamps
    utc_now_iso_with_offset()     '2026-11-07T10:00:00+00:00'  keyword research trend provenance and the report's
                                                               `generated_at`
Both formats are part of the written reports, so they stay two functions.
"""

from __future__ import annotations

from datetime import datetime, timezone


def utc_now_iso_with_z_suffix() -> str:
    """Current UTC time, ISO 8601 to the second, with a 'Z' suffix."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def utc_now_iso_with_offset() -> str:
    """Current UTC time, ISO 8601 to the second, with a '+00:00' offset."""
    return datetime.now(timezone.utc).isoformat(timespec='seconds')
