"""project_composed_tree_to_inventory(): project the composed React element tree into the page inventory (blocks, links, media, headings, metadata).

Helpers: flatten() yields the rendered values, visible_element_text() joins their visible text;
ComposedTreeInventoryVisitor walks the tree and attach_section_headings() labels items with their section.
Part of the DEPRECATED opt-in path (offline mode='static' of deprecated_llm_category_extractors/).
"""

import re

from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.evaluated_values import EvaluatedJsxElement, UnknownEvaluatedValue


def flatten(value):
    if isinstance(value, list):
        for item in value:
            yield from flatten(item)
    elif value is not None and not isinstance(value, (UnknownEvaluatedValue, bool)):
        yield value


def visible_element_text(value):
    """Visible text of an evaluated element tree (svg/script/style/head and aria-hidden skipped), whitespace collapsed."""
    parts = []
    for item in flatten(value):
        if isinstance(item, EvaluatedJsxElement):
            if item.tag not in {'svg', 'script', 'style', 'head'} and item.attrs.get('aria-hidden') not in {'true', True}:
                parts.append(visible_element_text(item.children))
        elif isinstance(item, (str, int, float)):
            parts.append(str(item))
    return re.sub(r'\s+', ' ', ' '.join(parts)).strip()


LANDMARK_TAGS = {'main', 'article', 'section', 'nav', 'header', 'footer', 'aside'}
MEDIA_TAGS = {'img', 'image', 'video', 'audio', 'source', 'track', 'iframe'}
FORM_CONTROL_TAGS = {'input', 'button', 'textarea', 'select'}


def project_composed_tree_to_inventory(value):
    """Project the composed source tree into the category-independent inventory.

    Steps: ComposedTreeInventoryVisitor walks the tree into the inventory lists, then attach_section_headings()
    labels every block, link, heading and media item with its nearest labelled section."""
    from types import SimpleNamespace
    result = SimpleNamespace(file='composed-react-tree', blocks=[], links=[], media=[], headings=[], metadata=[], landmarks={}, sections=[])
    ComposedTreeInventoryVisitor(result).visit(value)
    attach_section_headings(result)
    return result


class ComposedTreeInventoryVisitor:
    """Walks evaluated elements depth-first, appending headings, links, media, metadata, blocks and sections to `result`.

    A landmark element (main, nav, ...) becomes the section of itself, its descendants and its later siblings
    (the original walk keeps the section variable for the rest of the sibling loop)."""

    def __init__(self, result):
        self.result = result

    def visit(self, value, section='body', section_id=None, heading=None):
        result = self.result
        for element in flatten(value):
            if not isinstance(element, EvaluatedJsxElement):
                continue
            tag, attrs = element.tag.lower(), element.attrs
            if attrs.get('hidden') in {True, 'true'} or attrs.get('aria-hidden') in {True, 'true'}:
                continue
            if tag in {'svg', 'script', 'style'}:
                continue
            if tag in LANDMARK_TAGS:
                section, section_id = self.open_landmark(element, tag, attrs, section_id)
            evidence = {'source_id': element.key, 'file': element.file, 'line': element.line,
                        'section': section, 'section_id': section_id, 'ui_state': element.state,
                        'data_bindings': element.bindings}
            body = visible_element_text(element.children)
            self.record_element(element, tag, attrs, evidence, body)
            if tag in {'head', 'meta', 'link', 'title'}:
                continue
            if tag in FORM_CONTROL_TAGS:
                for key in ('placeholder', 'aria-label', 'title'):
                    if isinstance(attrs.get(key), str):
                        result.blocks.append({**evidence, 'tag': tag, 'text': attrs[key], 'text_source': key})
            for child in flatten(element.children):
                if isinstance(child, (str, int, float)) and str(child).strip():
                    result.blocks.append({**evidence, 'tag': tag, 'text': re.sub(r'\s+', ' ', str(child)).strip(), 'context_text': body})
                elif isinstance(child, EvaluatedJsxElement):
                    self.visit(child, section, section_id, heading)

    def open_landmark(self, element, tag, attrs, parent_section_id):
        """Count the landmark, record its section row; (new section, new section id)."""
        result = self.result
        result.landmarks[tag] = result.landmarks.get(tag, 0) + 1
        result.sections.append({'parent_section_id': parent_section_id, 'source_id': element.key, 'tag': tag, 'id': attrs.get('id'), 'labelledby': attrs.get('aria-labelledby'), 'label': attrs.get('aria-label')})
        return tag, element.key

    def record_element(self, element, tag, attrs, evidence, body):
        """Heading, link, media and metadata / title records of one element (an element can be several)."""
        result = self.result
        if re.fullmatch(r'h[1-6]', tag):
            result.headings.append({**evidence, 'level': int(tag[1]), 'text': body, 'id': attrs.get('id')})
        if tag in {'a', 'link'} and attrs.get('href') and isinstance(attrs['href'], str) and tag == 'a':
            image_labels = [v.attrs.get('alt', '') for v in flatten(element.children) if isinstance(v, EvaluatedJsxElement) and v.tag in {'img', 'Image'}]
            result.links.append({**evidence, 'href': attrs['href'], 'anchor_text': body, 'accessible_name': attrs.get('aria-label') or body or ' '.join(image_labels), 'rel': attrs.get('rel'), 'target': attrs.get('target')})
        if tag in MEDIA_TAGS:
            result.media.append({**evidence, 'kind': 'next-image' if element.tag == 'Image' else tag, **{k: str(v).lower() if isinstance(v, bool) else str(v) if isinstance(v, (int, float)) else v for k, v in attrs.items()}})
        if tag in {'meta', 'link'}:
            result.metadata.append({**evidence, **attrs})
        if tag == 'title':
            result.metadata.append({**evidence, 'title': body})


def attach_section_headings(result):
    """Give each block, link, heading and media item the label of its nearest labelled section (aria-labelledby / aria-label)."""
    headings_by_id = {h['id']: h['text'] for h in result.headings if h.get('id')}
    sections_by_id = {s['source_id']: s for s in result.sections}
    for kind in ('blocks', 'links', 'headings', 'media'):
        for item in getattr(result, kind):
            source = sections_by_id.get(item.get('section_id'))
            visited = set()
            while source and source['source_id'] not in visited:
                visited.add(source['source_id'])
                label = headings_by_id.get(source.get('labelledby')) or source.get('label')
                if label:
                    item['section_heading'] = label
                    break
                source = sections_by_id.get(source.get('parent_section_id'))
