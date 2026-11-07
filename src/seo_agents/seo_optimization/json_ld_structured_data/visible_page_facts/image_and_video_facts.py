"""Image and video facts: content images (not logos or decoration), the site logo and on-page videos."""

from __future__ import annotations

import re

from seo_agents.exploration_report_reader.brand_and_site_type_detection import LOGOISH
from seo_agents.seo_optimization.json_ld_structured_data.visible_page_facts.page_text_facts import absolute_percent_encoded_url_or_none, clean_label

DECORATIVE = re.compile(r'(?i)(?:\bbg\b|bg[-_]|background|pattern|wave|divider|spacer|placeholder|blur|gradient|'
                        r'shape|decor|ornament|texture|overlay|pixel|tracking|1x1)')
YOUTUBE = re.compile(r'(?:youtube(?:-nocookie)?\.com/(?:embed/|watch\?v=|shorts/)|youtu\.be/)([\w-]{11})')
VIMEO = re.compile(r'player\.vimeo\.com/video/(\d+)|vimeo\.com/(\d+)')


def _pixels(image):
    natural = image.get('natural') or [image.get('width'), image.get('height')]
    try:
        return int(natural[0]) * int(natural[1]), int(natural[0]), int(natural[1])
    except (TypeError, ValueError, IndexError):
        return 0, None, None


def page_images(ctx, *, min_pixels=50_000):
    """Content images (not logos/icons), largest first; each {url, width, height, alt}. Google: >= 50k pixels."""
    out, seen = [], set()
    rows = [i for i in ctx.get('images') or [] if isinstance(i, dict) and isinstance(i.get('src'), str)]
    repeats = {}
    for image in rows:
        repeats[image['src']] = repeats.get(image['src'], 0) + 1
    for image in rows:
        src = image.get('src')
        if repeats[src] >= 3:
            continue  # the same image 3+ times on a page is an icon/UI element
        url = absolute_percent_encoded_url_or_none(ctx, src)
        if not url or url in seen or LOGOISH.search(src) or re.search(r'(?i)\.svg(\?|$)|^data:', src):
            continue
        alt = image.get('alt')
        if (isinstance(alt, str) and not alt.strip()) or DECORATIVE.search(src.split('?')[0] + ' ' + (alt or '')):
            continue  # alt="" marks a decorative image; backgrounds/patterns are not the page's image
        pixels, width, height = _pixels(image)
        if pixels and pixels < min_pixels:
            continue
        if not pixels and len((alt or '').split()) < 2:
            continue  # unknown size: only a descriptively labelled image can be the page image
        seen.add(url)
        out.append({'url': url, 'width': width, 'height': height, 'alt': clean_label(image.get('alt')),
                    'pixels': pixels, 'above_fold': bool(image.get('above_fold'))})
    return sorted(out, key=lambda i: (not i['above_fold'], -i['pixels']))


def logo(ctx):
    for asset in ctx.get('assets') or []:
        src = asset.get('src') or ''
        if re.search(r'(?i)logo', src) and asset.get('type', 'image') == 'image':
            url = absolute_percent_encoded_url_or_none(ctx, src)
            if url:
                _, width, height = _pixels(asset)
                return {'url': url, 'width': width, 'height': height}
    return None


def video_objects_on_page(ctx):
    """Videos on the page: {name, contentUrl|embedUrl, thumbnailUrl?}. Upload dates are never on the page."""
    out, seen = [], set()
    candidates = [(a.get('src'), a.get('alt')) for a in ctx.get('assets') or [] if a.get('type') == 'video' and a.get('on_page')]
    candidates += [(l.get('href'), l.get('accessible_name')) for l in ctx.get('links') or []
                   if isinstance(l.get('href'), str) and (YOUTUBE.search(l['href']) and '/embed/' in l['href'])]
    for src, title in candidates:
        url = absolute_percent_encoded_url_or_none(ctx, src)
        if not url or url in seen:
            continue
        seen.add(url)
        row = {'name': clean_label(title)}
        yt, vimeo = YOUTUBE.search(url), VIMEO.search(url)
        if yt:
            row.update(embedUrl=f'https://www.youtube.com/embed/{yt.group(1)}',
                       thumbnailUrl=f'https://i.ytimg.com/vi/{yt.group(1)}/hqdefault.jpg')
        elif vimeo:
            row['embedUrl'] = f'https://player.vimeo.com/video/{vimeo.group(1) or vimeo.group(2)}'
        else:
            row['contentUrl'] = url
        out.append(row)
    return out
