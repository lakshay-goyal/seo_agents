"""Typed content blocks (p, ul, ol, table, dl, figure, blockquote, section, h3, h4): their visible texts and shape.

Both jobs are keyed by the block's tag, each with its own registry (the same pattern as
article_validator.BLOCK_VALIDATOR_BY_TAG):

    BLOCK_TEXTS_READER_BY_TAG   tag -> reader of the block's visible strings; any other tag: the block's `text`
    BLOCK_SHAPE_CHECK_BY_TAG    tag -> shape check (ul / ol, table, dl, figure); any other tag: the shared text-block
                                check (non-empty text, paragraph word limit)

check_block() validates one block: the tag, its shape, then every text's links, markup and number grounding.
"""

from __future__ import annotations

from seo_agents.seo_optimization.content_validation.answer_shape_checks import text_length
from seo_agents.seo_optimization.content_validation.content_policy import PAGE_CONTENT_LIMITS
from seo_agents.seo_optimization.content_validation.link_and_anchor_checks import check_inline_links_and_markup
from seo_agents.seo_optimization.content_validation.number_grounding import require_numbers_grounded
from seo_agents.seo_optimization.content_validation.text_tokenization import lowercase_words_without_markup

STRUCTURED_CONTENT_BLOCK_TAGS = {'p', 'ul', 'ol', 'table', 'dl', 'figure', 'blockquote', 'section', 'h3', 'h4'}


# ------------------------------------------------------------------ visible texts of one block
def _list_item_texts(block):
    return [i for i in block.get('items') or [] if isinstance(i, str)]


def _table_texts(block):
    rows = [c for row in block.get('rows') or [] for c in row if isinstance(c, str)]
    return [block.get('caption') or ''] + [h for h in block.get('header') or [] if isinstance(h, str)] + rows


def _definition_list_texts(block):
    return [x for item in block.get('items') or [] for x in (item.get('term', ''), item.get('definition', ''))
            if isinstance(item, dict)]


def _figure_texts(block):
    return [block.get('alt') or '', block.get('caption') or '']


def _text_block_texts(block):
    """Every other tag (p, blockquote, section, h3, h4, ...): the block's `text`."""
    return [block.get('text') or '']


BLOCK_TEXTS_READER_BY_TAG = {
    'ul': _list_item_texts,
    'ol': _list_item_texts,
    'table': _table_texts,
    'dl': _definition_list_texts,
    'figure': _figure_texts,
}


def block_texts(block):
    """Every visible string inside one typed block."""
    read_texts = BLOCK_TEXTS_READER_BY_TAG.get(block.get('tag'), _text_block_texts)
    return read_texts(block)


# ------------------------------------------------------------------ shape of one block
def _check_list_block(block, tag, name, assets):
    items = block.get('items')
    if not isinstance(items, list) or len(items) < 2 or not all(isinstance(i, str) and i.strip() for i in items):
        raise ValueError(f'{name}: {tag} needs >= 2 non-empty string items')


def _check_table_block(block, tag, name, assets):
    header, rows = block.get('header'), block.get('rows')
    if not isinstance(header, list) or len(header) < 2 or not isinstance(rows, list) or not rows:
        raise ValueError(f'{name}: table needs header (>=2 columns) and rows')
    if any(not isinstance(r, list) or len(r) != len(header) for r in rows):
        raise ValueError(f'{name}: every table row must have {len(header)} cells')


def _check_definition_list_block(block, tag, name, assets):
    items = block.get('items')
    if not isinstance(items, list) or not items or not all(isinstance(i, dict) and i.get('term') and i.get('definition') for i in items):
        raise ValueError(f'{name}: dl needs items [{{term, definition}}]')


def _check_figure_block(block, tag, name, assets):
    if block.get('src') not in assets:
        raise ValueError(f'{name}: figure src "{block.get("src")}" is not an available asset: {sorted(assets)[:10]}')
    text_length(block.get('alt') or '', 5, 125, name + '.alt')


def _check_text_block(block, tag, name, assets):
    """The shared fallback for every other tag (p, blockquote, section, h3, h4): non-empty text; a paragraph stays
    under the word limit."""
    if not isinstance(block.get('text'), str) or not block['text'].strip():
        raise ValueError(f'{name}: {tag} needs non-empty text')
    elif tag == 'p' and len(lowercase_words_without_markup(block['text'])) > PAGE_CONTENT_LIMITS['PARAGRAPH_MAX_WORDS'][1]:
        raise ValueError(f'{name}: paragraph is {len(lowercase_words_without_markup(block["text"]))} words; split it '
                         f'(max {PAGE_CONTENT_LIMITS["PARAGRAPH_MAX_WORDS"][1]})')


BLOCK_SHAPE_CHECK_BY_TAG = {
    'ul': _check_list_block,
    'ol': _check_list_block,
    'table': _check_table_block,
    'dl': _check_definition_list_block,
    'figure': _check_figure_block,
}


def check_block(block, *, assets, urls, corpus, name, allowed_numbers=()):
    if not isinstance(block, dict):
        raise ValueError(name + ' must be an object')
    tag = block.get('tag')
    if tag not in STRUCTURED_CONTENT_BLOCK_TAGS:
        raise ValueError(f'{name}.tag "{tag}" must be one of ' + ', '.join(sorted(STRUCTURED_CONTENT_BLOCK_TAGS)))
    check_shape = BLOCK_SHAPE_CHECK_BY_TAG.get(tag, _check_text_block)
    check_shape(block, tag, name, assets)
    for index, text in enumerate(block_texts(block)):
        check_inline_links_and_markup(text, urls, f'{name}[{index}]')
        require_numbers_grounded(text, corpus, f'{name}[{index}]', allowed_numbers)
    return block
