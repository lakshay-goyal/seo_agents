"""Draw a placeholder SVG card for an article image the client app does not have yet (used by article_publisher).

The card shows the caption (or the article H1), the alt text and up to four tag chips on one of PALETTES; the alt text
is also the SVG title and aria-label. Replace it with a real image when one is ready.

    placeholder_illustration_svg(image, article, index)   the SVG document text
    wrap_words_to_lines(text, width)                      the greedy word wrap the card text uses
"""

from __future__ import annotations

import html

# (background, accent, ink) colours; the image index picks one so neighbouring cards differ.
PALETTES = (('#eef2ff', '#6366f1', '#1e1b4b'), ('#ecfdf5', '#10b981', '#064e3b'), ('#fff7ed', '#f97316', '#431407'),
            ('#f0f9ff', '#0ea5e9', '#0c4a6e'), ('#fdf2f8', '#ec4899', '#500724'))


def wrap_words_to_lines(text, width):
    """Greedy word wrap: lines of at most `width` characters (a longer single word gets its own line); [''] for no text."""
    lines = ['']
    for word in str(text or '').split():
        if len(lines[-1]) + len(word) + 1 > width and lines[-1]:
            lines.append(word)
        else:
            lines[-1] = (lines[-1] + ' ' + word).strip()
    return lines


def placeholder_illustration_svg(image, article, index=0):
    """A designed SVG card for an image the article needs: topic, caption and the alt text (also the aria-label)."""
    bg, accent, ink = PALETTES[index % len(PALETTES)]
    title = wrap_words_to_lines(image.get('caption') or article.get('h1'), 30)[:3]
    alt = wrap_words_to_lines(image.get('alt'), 58)[:2]
    tags = (article.get('tags') or [])[:4]
    rows = ''.join(f'<text x="96" y="{250 + i * 64}" font-size="52" font-weight="600" fill="{ink}">{html.escape(t)}</text>'
                   for i, t in enumerate(title))
    sub = ''.join(f'<text x="96" y="{250 + len(title) * 64 + 40 + i * 38}" font-size="28" fill="{ink}" opacity=".7">'
                  f'{html.escape(t)}</text>' for i, t in enumerate(alt))
    chips, x = '', 96
    for tag in tags:
        w = 24 + len(tag) * 15
        chips += (f'<rect x="{x}" y="560" width="{w}" height="44" rx="22" fill="{accent}" opacity=".15"/>'
                  f'<text x="{x + w / 2}" y="590" font-size="22" text-anchor="middle" fill="{ink}">#{html.escape(tag)}</text>')
        x += w + 14
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 675" role="img" aria-label="{html.escape(image["alt"])}">'
            f'<title>{html.escape(image["alt"])}</title><rect width="1200" height="675" fill="{bg}"/>'
            f'<circle cx="1040" cy="120" r="220" fill="{accent}" opacity=".12"/><circle cx="1110" cy="560" r="140" fill="{accent}" opacity=".18"/>'
            f'<rect x="96" y="120" width="96" height="10" rx="5" fill="{accent}"/>'
            f'<g font-family="Inter,system-ui,-apple-system,sans-serif">{rows}{sub}{chips}</g></svg>\n')
