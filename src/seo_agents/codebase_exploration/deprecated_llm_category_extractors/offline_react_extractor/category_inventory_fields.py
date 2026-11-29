"""The fields each report category adds to a page row: CATEGORY_INVENTORY_RULES_IN_PRIORITY_ORDER.

content, page_structure, internal_links, metadata, media, eeat, urls: inventory() applies the rule whose category
matches (an unknown category raises there). Each rule's apply(row, repo, page, parsers, blocks, links) fills `row`.
Part of the DEPRECATED opt-in path (offline mode='static' of deprecated_llm_category_extractors/).
"""

from collections.abc import Callable
from dataclasses import dataclass
import re

from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.media_item_details import media_details


def _content_fields(row, repo, page, parsers, blocks, links):
    row['sections'] = [section for p in parsers for section in getattr(p, 'sections', [])]
    row.update(blocks=blocks, word_count=sum(len(b['text'].split()) for b in blocks), link_refs=[{'source_id': l['source_id'], 'report': 'internal_links.json'} for l in links], media_refs=[{'source_id': m['source_id'], 'report': 'media.json'} for p in parsers for m in p.media])


def _page_structure_fields(row, repo, page, parsers, blocks, links):
    headings = [h for p in parsers for h in p.headings]
    row.update(headings=headings, landmarks=[{'file': p.file, 'landmarks': p.landmarks, 'sections': getattr(p, 'sections', [])} for p in parsers])


def _internal_links_fields(row, repo, page, parsers, blocks, links):
    row['links'] = links


def _metadata_fields(row, repo, page, parsers, blocks, links):
    row['declarations'] = [m for p in parsers for m in p.metadata]
    row['inheritance_note'] = 'Declarations include ancestor layouts; effective metadata merging is not evaluated.'


def _media_fields(row, repo, page, parsers, blocks, links):
    row['items'] = [media_details(repo, m) for p in parsers for m in p.media]


def _eeat_fields(row, repo, page, parsers, blocks, links):
    signals = []
    patterns = {'authorship': r'\b(written by|reviewed by|author|byline)\b', 'experience': r'\b(work experience|selected work|how i got here|our experience|we tested|case study|first.hand)\b', 'expertise': r'\b(skills|certified|qualification|credential|phd|licensed)\b', 'trust': r'\b(privacy policy|terms of service|contact us|editorial policy|correction)\b', 'reviews': r'\b(testimonial|verified review|customer review)\b', 'dates': r'\b(published|updated|modified)\b'}
    for signal, pattern in patterns.items():
        evidence = [b for b in blocks if re.search(pattern, b.get('section_heading', '') + ' ' + b['text'], re.I)]
        signals.append({'signal': signal, 'status': 'candidate_evidence' if evidence else 'not_observed_in_static_content', 'evidence': evidence})
    row.update(signals=signals, trust_links=[l for l in links if re.search(r'about|contact|privacy|terms|editorial|author|mailto:|linkedin|github.com/[^/]+/?$', l['href'] + ' ' + l.get('accessible_name', l['anchor_text']), re.I)], citations=[l for l in links if l['kind'] == 'absolute-unclassified'], interpretation='Candidate evidence does not verify experience, credentials, reputation, or review authenticity. Absence is not proof of absence at runtime.')


def _urls_fields(row, repo, page, parsers, blocks, links):
    row.update(depth=len([p for p in page['url'].split('/') if p]), query_links=[l for l in links if '?' in l['href']])


@dataclass(frozen=True)
class CategoryInventoryRule:
    """One report category: the fields it adds to every page row.

    matches(category) -> truthy for the covered category; apply(row, repo, page, parsers, blocks, links) fills row."""

    name: str
    matches: Callable[[str], object]
    apply: Callable[[dict, object, dict, list, list, list], None]


CATEGORY_INVENTORY_RULES_IN_PRIORITY_ORDER = (
    CategoryInventoryRule('content', matches=lambda category: category == 'content', apply=_content_fields),
    CategoryInventoryRule('page_structure', matches=lambda category: category == 'page_structure', apply=_page_structure_fields),
    CategoryInventoryRule('internal_links', matches=lambda category: category == 'internal_links', apply=_internal_links_fields),
    CategoryInventoryRule('metadata', matches=lambda category: category == 'metadata', apply=_metadata_fields),
    CategoryInventoryRule('media', matches=lambda category: category == 'media', apply=_media_fields),
    CategoryInventoryRule('eeat', matches=lambda category: category == 'eeat', apply=_eeat_fields),
    CategoryInventoryRule('urls', matches=lambda category: category == 'urls', apply=_urls_fields),
)
