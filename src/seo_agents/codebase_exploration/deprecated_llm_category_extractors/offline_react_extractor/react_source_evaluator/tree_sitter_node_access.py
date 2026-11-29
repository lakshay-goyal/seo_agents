"""Tree-sitter node access for the React source evaluator: node_source_text(), child_node_by_field_name(), walk().

Part of the DEPRECATED opt-in path (offline mode='static' of deprecated_llm_category_extractors/).
"""


def node_source_text(node):
    """The UTF-8 source text of a tree-sitter node ('' when `node` is None)."""
    return node.text.decode('utf-8') if node else ''


def child_node_by_field_name(node, name):
    """The tree-sitter child of `node` named `name`, or None when `node` is None."""
    return node.child_by_field_name(name) if node else None


def walk(node):
    yield node
    for child in node.named_children:
        yield from walk(child)
