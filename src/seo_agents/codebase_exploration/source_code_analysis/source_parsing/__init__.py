"""Source parsing: turn template and script files into structured, edit-addressable data.

    element_index/       unified, framework-agnostic element index (tags, text, data flow); start at
                         element_index/element_index_builder.py (ElementIndexBuilder)
    safe_xml_parser.py   SafeXmlParser: parse untrusted XML/SVG without entity expansion or external fetches
"""
