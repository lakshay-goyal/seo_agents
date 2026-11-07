"""Value attribution: map every served (rendered or raw HTML) page value back to the source location that produces it.

Files in reading order:
    served_value_attributor.py       ServedValueAttributor tool: attribute(page) -> head, headings, links, images, blocks
    attribution_candidate_finder.py  AttributionCandidateFinder: literal / data / i18n / composed / data-src candidates
    attribution_decider.py           AttributionDecider: pick one candidate or queue a gap (never a line-1 placeholder)
    link_attributor.py               LinkAttributor: links by href + anchor + DOM order, loop array entries
    attribution_edit_records.py      element_edit(), data_kind(), parse_src_hint(): the edit records attribution emits
    comparable_values.py             casefolded_unescaped_text_or_empty(), urlsplit_path_without_trailing_slash(), asset_key(): normalise values before comparing them
"""
