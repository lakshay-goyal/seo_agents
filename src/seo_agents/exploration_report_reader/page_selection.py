"""Which pages steps 4 and 5 work on: real, reachable pages only, filtered and capped the same way for every stage."""

from __future__ import annotations


def selectable(page):
    """Real pages only: no route templates, no non-page rows, no 4xx/5xx responses (same rule for every stage)."""
    status = (page.get('http') or {}).get('http_status')
    return page.get('instance_status') != 'template' and page.get('kind', 'page') == 'page' \
        and not (isinstance(status, int) and status >= 400)


def select_page_ids(reports, only, limit):
    """Selectable page ids in page_rows() order, filtered to `only` (ids or URLs; empty = all), capped at `limit`."""
    return [r['id'] for r in reports.page_rows() if r['id'] in reports.pages and selectable(reports.pages[r['id']])
            and (not only or r['id'] in only or r.get('url') in only)][:limit]
