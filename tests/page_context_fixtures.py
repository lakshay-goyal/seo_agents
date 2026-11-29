"""Build a page context for a test from small fragments of exploration output, through the real PageContextBuilder.

    page_record(url, title=..., h1=..., paragraphs=..., links=..., **fields)   a minimal site-model page record
    page_context(page, other_pages=(), site=None, prior=None, ...)           -> PageContext (facts + earlier results)

Only the fragments a test cares about are written; everything else is the builder's own default, so a check sees the
same context shape as in a real run (head fields as field records {value, method, edit, confidence}, link ids, heading
records, sections).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from seo_agents.exploration_report_reader.exploration_reports_loader import ExplorationReports
from seo_agents.exploration_report_reader.page_context_builder import PageContextBuilder
from seo_agents.seo_optimization.seo_check_framework.page_context import PageContext
from seo_agents.shared.exploration_contract.page_field_record import EDIT_KIND_LITERAL, FIELD_METHOD_RENDERED, field_record

ORIGIN = 'https://www.example.com'
RUN_DATE = '2026-11-02'


def page_id_for(url):
    return 'p_' + hashlib.sha1(url.encode()).hexdigest()[:10]


def head_field(value, *, file='src/pages/page.html', line=5, verify='grounded'):
    """A head FIELD RECORD as exploration writes it (page_field_record.field_record): the rendered value plus where
    it is edited."""
    edit = {'kind': EDIT_KIND_LITERAL, 'file': file, 'line': line, 'col': 3, 'verify': verify} if file else None
    return field_record(value, FIELD_METHOD_RENDERED, edit, 0.95)


def page_record(url, *, title=None, description=None, h1=None, headings=(), paragraphs=(), links=(), images=(),
                head=None, http=None, main_words=None, **fields):
    """A site-model page record. `headings` are (level, text) or full heading dicts; `paragraphs` are texts;
    `links` are link dicts (href, anchor, kind, ...); `head` entries are merged into the generated head."""
    heading_rows = ([{'level': 1, 'text': h1, 'section': 'main', 'edit': {'kind': 'literal', 'file': 'src/page.html',
                                                                        'line': 10, 'verify': 'grounded'}}] if h1 else [])
    for h in headings:
        heading_rows.append(h if isinstance(h, dict) else {'level': h[0], 'text': h[1], 'section': 'main'})
    record = {
        'id': page_id_for(url), 'url': url, 'route': url, 'kind': 'page',
        'head': {'title': head_field(title), 'description': head_field(description), **(head or {})},
        'headings': heading_rows,
        'content': {'main_words': main_words if main_words is not None else sum(len(p.split()) for p in paragraphs),
                    'blocks': [{'tag': 'p', 'text': p} for p in paragraphs]},
        'links': {'out': [{'visible': True, 'in_main': True, **link} for link in links]},
        'images': list(images),
        'http': http if http is not None else {'http_status': 200, 'headers': {}},
    }
    record.update(fields)
    return record


def exploration_reports(pages, *, site=None, keyword_map=None, repo_context=None, exploration=None):
    """An in-memory ExplorationReports for `pages` (page records)."""
    rows = [{'id': p['id'], 'url': p['url'], 'title': (p.get('head') or {}).get('title', {}).get('value')
             if isinstance((p.get('head') or {}).get('title'), dict) else None} for p in pages]
    root = Path('/nonexistent/seo_reports')
    return ExplorationReports(root=root, site_model_dir=root / 'site_model', index={'pages': rows}, site=site or {},
                              pages={p['id']: p for p in pages}, repo_context=repo_context or {},
                              exploration=exploration or {}, keyword_map=keyword_map or {})


def page_context(page, *, other_pages=(), site=None, prior=None, origin=ORIGIN, run_date=RUN_DATE, keyword_map=None,
                 site_items_owner=None, **extra_facts):
    """The PageContext of `page` built by the real PageContextBuilder; `extra_facts` are set on the facts afterwards
    (what later workflow nodes add, e.g. competitor_insights)."""
    reports = exploration_reports([page, *other_pages], site=site, keyword_map=keyword_map)
    facts = PageContextBuilder().build(reports, page['id'], origin=origin, run_date=run_date)
    if site_items_owner is not None:
        facts['site_items_owner'] = site_items_owner
    facts.update(extra_facts)
    return PageContext(facts, prior or {})


def intent_result(**data):
    """An earlier search-intent check result."""
    return {'status': 'done', 'data': data}
