"""Apply approved articles to a client app whose blog is static Markdown (opt-in, run by a human after review).

    python -m seo_agents.seo_optimization.new_article_generation.article_publisher <seo_reports/onpage/articles> <app checkout>
           [--blog-dir public/blog] [--public-dir public] [--index blog.json]

For every article whose status is `done` and fact check is `pass`:
    <blog-dir>/<slug>.md        the rendered article (frontmatter, body, tags, sources)
    <blog-dir>/<slug>.ld.json   JSON-LD (BlogPosting, FAQPage, BreadcrumbList) for the page head
    <blog-dir>/<index>          {"<category>": [{title, link, date, description, tags, linkFrom}]} - the blog index,
                                tag pages (/blog/tags/<tag>) and "related articles" links on existing pages read it
    <public-dir>/<image>.svg    an illustration for every image the article references that the app does not have yet
                                (title, caption and alt drawn as a designed card; replace with a real image when ready)

The on-page workflow itself never edits the client (proposals only); this tool is the explicit apply step.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from seo_agents.seo_optimization.new_article_generation.article_placeholder_illustration_renderer import placeholder_illustration_svg
from seo_agents.seo_optimization.new_article_generation.article_renderer import human_date

def copy_articles_into_app(articles_dir, app_dir, *, blog_dir='public/blog', public_dir='public', index='blog.json'):
    """Copy approved articles (done + fact-check pass) and their images into the app's blog folder and index."""
    articles, app = Path(articles_dir), Path(app_dir)
    blog, public = app / blog_dir, app / public_dir
    blog.mkdir(parents=True, exist_ok=True)
    index_path = blog / index
    catalog = json.loads(index_path.read_text()) if index_path.exists() else {}
    report = {'applied': [], 'skipped': [], 'images': []}
    for f in sorted(articles.glob('*.json')):
        if f.name == 'index.json':
            continue
        record = json.loads(f.read_text())
        verdict = (record.get('fact_check') or {}).get('verdict')
        if record.get('status') != 'done' or verdict != 'pass':
            report['skipped'].append({'slug': f.stem, 'status': record.get('status'), 'fact_check': verdict})
            continue
        article = record['article']
        md = (articles / (f.stem + '.md')).read_text()
        for n, image in enumerate(article.get('images') or []):
            src = image['src']
            if (public / src.lstrip('/')).exists() and not image.get('new'):
                continue                                   # the app already has this file
            svg = src.rsplit('.', 1)[0] + '.svg'
            target = public / svg.lstrip('/')
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(placeholder_illustration_svg(image, article, n))
            md = md.replace(src, svg)
            report['images'].append(svg)
        (blog / (f.stem + '.md')).write_text(md)
        (blog / (f.stem + '.ld.json')).write_text(json.dumps(record['json_ld'], indent=2, ensure_ascii=False) + '\n')
        entry = {'title': article['title'], 'link': article['url'], 'date': human_date(article['last_updated']),
                 'description': article['meta_description'], 'tags': article['tags'],
                 'linkFrom': [r for r in article.get('link_from') or [] if r['url'] != article['url'].rsplit('/', 1)[0]]}
        for items in catalog.values():
            items[:] = [i for i in items if i.get('link') != article['url']]
        catalog.setdefault(article['category'], []).append(entry)
        report['applied'].append(article['url'])
    index_path.write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + '\n')
    return report


class ArticlePublisher:
    """Tool: apply approved (done + fact-check pass) articles to a static-Markdown blog in the client app."""

    copy_articles_into_app = staticmethod(copy_articles_into_app)


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m seo_agents.seo_optimization.new_article_generation.article_publisher')
    parser.add_argument('articles_dir')
    parser.add_argument('app_dir')
    parser.add_argument('--blog-dir', default='public/blog')
    parser.add_argument('--public-dir', default='public')
    parser.add_argument('--index', default='blog.json')
    args = parser.parse_args(argv)
    print(json.dumps(copy_articles_into_app(args.articles_dir, args.app_dir, blog_dir=args.blog_dir, public_dir=args.public_dir,
                                            index=args.index), indent=2))


if __name__ == '__main__':
    main()
