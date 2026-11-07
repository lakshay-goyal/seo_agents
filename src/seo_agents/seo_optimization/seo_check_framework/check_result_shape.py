"""The dict every SEO check returns (check_result) and a reader for the text inside a proposed change value.

    check_result(status, data, changes, errors, meta, advice, client_inputs, site_changes)
        {status, data, changes, advice, client_inputs, site_changes, errors, meta}: missing parts become {} / []
    strings_in(value, skip)   every string inside a JSON-like change value (skipping keys in `skip`)
"""

from __future__ import annotations


def check_result(status='done', data=None, changes=None, errors=None, meta=None, advice=None, client_inputs=None, site_changes=None):
    return {'status': status, 'data': data or {}, 'changes': changes or [], 'advice': advice or [],
            'client_inputs': client_inputs or [], 'site_changes': site_changes or [], 'errors': errors or [], 'meta': meta or {}}


def strings_in(obj, skip=frozenset()):
    """Every string in a JSON-like value, skipping dict entries whose key is in `skip`."""
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for key, item in obj.items():
            if key not in skip:
                yield from strings_in(item, skip)
    elif isinstance(obj, list):
        for item in obj:
            yield from strings_in(item, skip)
