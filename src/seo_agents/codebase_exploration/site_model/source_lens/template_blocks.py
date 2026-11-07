"""Find template block overrides (Django/Jinja/Twig/Nunjucks `block`, Blade `@section`, Hugo `define`) along a page's composition."""

from __future__ import annotations

import re

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.element_record_fields import norm_text

BLOCK_DEF = [
    re.compile(r'\{%-?\s*block\s+(\w+)\s*-?%\}(.*?)\{%-?\s*endblock(?:\s+\w+)?\s*-?%\}', re.S),       # Django/Jinja/Twig/Nunjucks
    re.compile(r'''@section\s*\(\s*['"](\w+)['"]\s*,\s*['"]([^'"]*)['"]\s*\)'''),                     # Blade inline
    re.compile(r'''@section\s*\(\s*['"](\w+)['"]\s*\)(.*?)@(?:endsection|show|stop)''', re.S),          # Blade block
    re.compile(r'\{\{-?\s*define\s+"(\w+)"\s*-?\}\}(.*?)\{\{-?\s*end\s*-?\}\}', re.S),                 # Hugo/Go
]
BLOCK_USE = re.compile(r'''\{%-?\s*block\s+(\w+)|@yield\s*\(\s*['"](\w+)['"](?:\s*,\s*['"]([^'"]*)['"])?|\{\{-?\s*block\s+"(\w+)"''')


def template_blocks(files, composition):
    """name -> (literal text or None, file, line). Child templates (earlier in composition) win."""
    blocks = {}
    for file in reversed(composition):  # composition lists the page template before the bases it extends
        source = files.get(file, '')
        for position, regex in enumerate(BLOCK_DEF):
            for match in regex.finditer(source):
                name, body = match.group(1), match.group(2)
                if position == 1:      # Blade inline @section('name', 'value')
                    literal = body
                elif re.search(r'\{\{|\{%|<\?|<[a-zA-Z/]|@\w', body):
                    literal = None     # markup or directives: elements are indexed separately
                else:
                    literal = norm_text(body) or None
                blocks[name] = (literal, file, source.count('\n', 0, match.start(2)) + 1)
    return blocks
