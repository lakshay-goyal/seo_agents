"""Template directive masking: blank out `{{ }}`, `{% %}`, `<% %>`, `<?php ?>` and Blade / Razor spans offset-for-offset.

Masked text keeps every newline and character offset, so the HTML parser sees plain markup while element positions
still point into the original source (the directive text survives as `expr` parts). Balanced `{...}` expressions
(Svelte / Astro / Angular) are masked by TemplateBraceMasker (template_brace_masker.py) with the same MASK.
"""

from __future__ import annotations

import re

MASK = ''


# Template directives masked before HTML parsing. Order matters: longest delimiters first.
TEMPLATE_DIRECTIVE_PATTERNS = [
    re.compile(r'\{\{\{.*?\}\}\}', re.S),            # Handlebars raw
    re.compile(r'\{\{-?.*?-?\}\}', re.S),            # Liquid/Jinja/Twig/Vue/Hugo/Handlebars/Blade output
    re.compile(r'\{%-?.*?-?%\}', re.S),              # Liquid/Jinja/Twig/Nunjucks tags
    re.compile(r'\{#.*?#\}', re.S),                  # Jinja/Twig comments
    re.compile(r'\{!!.*?!!\}', re.S),                # Blade raw
    re.compile(r'<%.*?%>', re.S),                    # ERB/EJS/ASP
    re.compile(r'<\?(?:php|=)?.*?(?:\?>|\Z)', re.S),  # PHP
]
BLADE_DIRECTIVE = re.compile(r'(?<![\w@])@(?:if|elseif|else|endif|foreach|endforeach|for|endfor|section|endsection|yield|extends|include|'
                             r'component|endcomponent|slot|endslot|php|endphp|auth|endauth|guest|endguest|isset|endisset|unless|'
                             r'endunless|push|endpush|stack|lang|csrf|method|vite|livewire\w*|props|class|style)\b(?:\s*\((?:[^()]|\([^()]*\))*\))?')
RAZOR_EXPR = re.compile(r'(?<![\w@])@(?:\{[^{}]*\}|\([^()]*\)|[A-Za-z_][\w.]*(?:\([^()]*\))?)')


def mask(text, regex_list):
    """Replace every directive span with MASK chars, keeping newlines and offsets."""
    spans = []
    chars = list(text)
    for regex in regex_list:
        for match in regex.finditer(text):
            start, end = match.span()
            if any(chars[i] == MASK for i in (start, end - 1) if i < len(chars)):
                continue
            spans.append((start, end))
            for i in range(start, end):
                if chars[i] != '\n':
                    chars[i] = MASK
    return ''.join(chars), sorted(spans)
