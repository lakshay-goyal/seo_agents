"""Article date facts: datePublished / dateModified from article meta tags or a visible, labelled dated line."""

from __future__ import annotations

from datetime import datetime
import re

from seo_agents.seo_optimization.json_ld_structured_data.visible_page_facts.page_text_facts import meta_value

DATE_TEXT = re.compile(r'(?i)\b(?P<kind>(?:last\s+)?(?:published|posted|updated|modified|reviewed)(?:\s+on)?|on)?\s*:?\s*'
                       r'(?P<date>\d{4}-\d{2}-\d{2}|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4}|'
                       r'\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?,?\s+\d{4})')


def _iso(text):
    text = re.sub(r'(?i)\bsept\b', 'sep', text.strip().rstrip('.')).replace(',', '')
    for fmt in ('%Y-%m-%d', '%b %d %Y', '%B %d %Y', '%d %b %Y', '%d %B %Y', '%b. %d %Y'):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def dates(ctx):
    """{'published', 'modified'} ISO dates from article meta tags or a visible dated line; None when absent."""
    published = meta_value(ctx, 'article:published_time', 'datepublished', 'date', 'pubdate', 'publish_date')
    modified = meta_value(ctx, 'article:modified_time', 'og:updated_time', 'datemodified', 'last-modified')
    out = {'published': _meta_date(published), 'modified': _meta_date(modified)}
    for signal in ctx.get('eeat_observed') or []:
        if signal.get('signal') != 'dates' or signal.get('status') != 'observed':
            continue
        for row in signal.get('evidence') or []:
            text = row.get('text') if isinstance(row, dict) else row
            for match in DATE_TEXT.finditer(str(text or '')):
                iso = _iso(match.group('date'))
                if not iso:
                    continue
                kind = (match.group('kind') or '').lower()
                if not kind or kind == 'on':
                    continue  # an unlabeled date ("Offer ends Dec 31") is not a publication date
                key = 'modified' if 'updat' in kind or 'modif' in kind else 'published'
                out[key] = out[key] or iso
    if out['modified'] and out['published'] and out['modified'] < out['published']:
        out['modified'] = None
    return out


def _meta_date(value):
    if not value:
        return None
    match = re.match(r'^\d{4}-\d{2}-\d{2}(?:T[\d:.]+(?:Z|[+-]\d{2}:?\d{2})?)?', value.strip())
    return match.group(0) if match else _iso(value)
