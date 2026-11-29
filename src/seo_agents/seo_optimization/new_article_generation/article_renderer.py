"""Render a validated article as Markdown (frontmatter + body) and JSON-LD (BlogPosting, FAQPage, BreadcrumbList).

Formatting is produced here, never by the model: bullets are always "- item", numbered steps "1. item", tables are
pipe tables with a header separator, diagrams are fenced ```mermaid blocks, images are ![alt](src "caption"), and
[S#] citations become numbered links to the Sources list. Each block tag has its own renderer in
BLOCK_MARKDOWN_RENDERER_BY_TAG.
"""

from __future__ import annotations

from datetime import date
import json
import re

from seo_agents.seo_optimization.new_article_generation.article_rules import CITATION
from seo_agents.seo_optimization.json_ld_structured_data.visible_page_facts import how_to_and_faq_facts
from seo_agents.seo_optimization.json_ld_structured_data import json_ld_node_builders
from seo_agents.seo_optimization.json_ld_structured_data import json_ld_vocabulary
from seo_agents.seo_optimization.json_ld_structured_data import json_ld_validation_rules
from seo_agents.seo_optimization.content_validation.link_and_anchor_checks import INLINE_LINK


def inline_html_to_markdown_with_citations(text, numbering, sources):
    """Inline HTML -> Markdown links/emphasis/code, with source ids turned into numbered citations."""
    text = INLINE_LINK.sub(lambda m: f'[{m.group(2).strip()}]({m.group(1)})', text or '')
    text = re.sub(r'</?strong>', '**', text)
    text = re.sub(r'</?em>', '*', text)
    text = re.sub(r'</?code>', '`', text)

    def cite(match):
        url = sources.get(match.group(1), {}).get('url', '#sources')   # one number per source URL, not per passage
        if url not in numbering:
            numbering[url] = len(numbering) + 1
        return f'[[{numbering[url]}]]({url})'
    return CITATION.sub(cite, text).strip()


def human_date(iso):
    d = date.fromisoformat(iso[:10])
    return d.strftime('%B ') + str(d.day) + d.strftime(', %Y')


def _paragraph_md(b, numbering, sources):
    return inline_html_to_markdown_with_citations(b['text'], numbering, sources)


def _blockquote_md(b, numbering, sources):
    return '> ' + inline_html_to_markdown_with_citations(b['text'], numbering, sources)


def _subheading_md(b, numbering, sources):
    return '### ' + b['text']


def _bulleted_list_md(b, numbering, sources):
    return '\n'.join('- ' + inline_html_to_markdown_with_citations(i, numbering, sources) for i in b['items'])


def _numbered_list_md(b, numbering, sources):
    return '\n'.join(f'{n}. ' + inline_html_to_markdown_with_citations(i, numbering, sources) for n, i in enumerate(b['items'], 1))


def _table_md(b, numbering, sources):
    head = '| ' + ' | '.join(inline_html_to_markdown_with_citations(h, numbering, sources) for h in b['header']) + ' |'
    sep = '| ' + ' | '.join('---' for _ in b['header']) + ' |'
    rows = ['| ' + ' | '.join(inline_html_to_markdown_with_citations(c, numbering, sources) for c in row) + ' |' for row in b['rows']]
    return '\n'.join([f'*{inline_html_to_markdown_with_citations(b["caption"], numbering, sources)}*', '', head, sep] + rows)


def _figure_md(b, numbering, sources):
    return f'![{b["alt"]}]({b["src"]} "{b["caption"]}")\n*{inline_html_to_markdown_with_citations(b["caption"], numbering, sources)}*'


def _image_brief_md(b, numbering, sources):
    return (f'<!-- IMAGE TO CREATE: /images/{b["filename"]} - {b["prompt"]} -->\n'
            f'![{b["alt"]}](/images/{b["filename"]} "{b["caption"]}")\n*{inline_html_to_markdown_with_citations(b["caption"], numbering, sources)}*')


def _diagram_md(b, numbering, sources):
    return f'```mermaid\n{b["code"]}\n```\n*{inline_html_to_markdown_with_citations(b["caption"], numbering, sources)}* <!-- alt: {b["alt"]} -->'


# One Markdown renderer per block tag (same keys as article_validator.BLOCK_VALIDATOR_BY_TAG); any other tag renders ''.
BLOCK_MARKDOWN_RENDERER_BY_TAG = {
    'p': _paragraph_md,
    'blockquote': _blockquote_md,
    'h3': _subheading_md,
    'ul': _bulleted_list_md,
    'ol': _numbered_list_md,
    'table': _table_md,
    'figure': _figure_md,
    'image_brief': _image_brief_md,
    'diagram': _diagram_md,
}


def block_md(b, numbering, sources):
    """One validated block -> Markdown, by BLOCK_MARKDOWN_RENDERER_BY_TAG ('' for a tag without a renderer)."""
    render = BLOCK_MARKDOWN_RENDERER_BY_TAG.get(b['tag'])
    return render(b, numbering, sources) if render else ''


def yaml_value(value):
    return json.dumps(value, ensure_ascii=False)


def to_markdown(article, sources, *, run_date, brand=None):
    by_id = {s['id']: s for s in sources}
    numbering = {}
    body = [f'# {article["h1"]}', '', f'*Last updated: {human_date(run_date)}*', '',
            inline_html_to_markdown_with_citations(article['intro'], numbering, by_id), '', '**Key takeaways**', '']
    body += ['- ' + inline_html_to_markdown_with_citations(i, numbering, by_id) for i in article['key_takeaways']]
    for s in article['sections']:
        body += ['', '## ' + s['heading'], '']
        for b in s['blocks']:
            body += [block_md(b, numbering, by_id), '']
    if article.get('faq'):
        body += ['', '## Frequently asked questions', '']
        for q in article['faq']:
            body += ['### ' + q['question'], '', inline_html_to_markdown_with_citations(q['answer'], numbering, by_id), '']
    if article.get('tag_links'):
        body += ['', '**Tags:** ' + ' · '.join(f'[{t["tag"]}]({t["url"]})' for t in article['tag_links'])]
    if numbering:
        body += ['', '## Sources', '']
        by_url = {}
        for item in sources:
            by_url.setdefault(item['url'], item)
        for url, n in sorted(numbering.items(), key=lambda kv: kv[1]):
            s = by_url.get(url) or {'url': url}
            dated = f', published/updated {s["date"]}' if s.get('date') else ''
            body += [f'{n}. [{s.get("title") or s.get("url")}]({s.get("url")}){dated}, accessed {run_date}']
    front = {'title': article['title'], 'description': article['meta_description'], 'slug': article['slug'],
             'url': article['url'], 'h1': article['h1'], 'category': article['category'], 'tags': article['tags'],
             'primary_keyword': article.get('primary_keyword'), 'author': brand, 'date_published': run_date,
             'date_modified': run_date,
             'images': [{'src': i['src'], 'alt': i['alt']} for i in article.get('images') or []]}
    head = ['---'] + [f'{k}: {yaml_value(v)}' for k, v in front.items() if v is not None] + ['---', '']
    return '\n'.join(head + body).rstrip() + '\n'


def article_visible_text(article):
    """Normalized text the rendered article shows (FAQ/HowTo markup must mirror it)."""
    rows = [article.get('h1'), article.get('title'), article.get('intro')] + list(article.get('key_takeaways') or [])
    for s in article.get('sections') or []:
        rows.append(s.get('heading'))
        for b in s.get('blocks') or []:
            rows += [b.get('text'), b.get('caption')] + list(b.get('items') or [])
    for q in article.get('faq') or []:
        rows += [q.get('question'), q.get('answer')]
    return ' \n '.join(json_ld_vocabulary.lowercase_unicode_words_without_tags(json_ld_vocabulary.plain_text(r)) for r in rows if isinstance(r, str) and r)


def article_json_ld_graph(article, *, origin, run_date, brand=None, site_type=None, lang=None):
    """Strict @id graph for a new article: WebPage, BlogPosting, WebSite, Person/Organization publisher, ImageObjects,
    BreadcrumbList, FAQPage (mirrors the visible FAQ) and HowTo (when a step-by-step ordered list is shown).
    Invalid optional nodes are pruned (see `json_ld_validation_rules`)."""
    origin = (origin or '').rstrip('/')
    url = origin + article['url']
    entity_type = 'Person' if site_type == 'personal' else 'Organization'
    id_of = json_ld_node_builders.ids(origin, url, entity_type)
    image_nodes = [json_ld_node_builders.image_object(f'{url}#image-{n}', {'url': origin + i['src']}, caption=i.get('alt'))
                   for n, i in enumerate((i for i in article.get('images') or [] if i['src'].startswith('/')), 1)]
    graph = [
        json_ld_node_builders.web_page('WebPage', id_of['webpage'], url=url, name=article.get('title') or article['h1'],
                       description=json_ld_vocabulary.plain_text(article['meta_description']), website_id=id_of['website'], lang=lang,
                       breadcrumb_id=id_of['breadcrumb'], image_id=image_nodes[0]['@id'] if image_nodes else None,
                       main_entity=json_ld_node_builders.ref(id_of['article']), published=run_date, modified=run_date),
        json_ld_node_builders.article('BlogPosting', id_of['article'], url=url, webpage_id=id_of['webpage'], title=article['h1'],
                      description=json_ld_vocabulary.plain_text(article['meta_description']), author=json_ld_node_builders.ref(id_of['entity']) if brand else None,
                      publisher_id=id_of['entity'] if brand else None, lang=lang,
                      image_ids=[n['@id'] for n in image_nodes], published=run_date, modified=run_date,
                      word_count=article.get('word_count'), section=article.get('category'),
                      keywords=', '.join(article.get('tags') or []) or None),
    ]
    if brand:
        graph.append(json_ld_node_builders.website(id_of['website'], origin=origin, name=brand, publisher_id=id_of['entity'], lang=lang))
        graph.append(json_ld_node_builders.entity(entity_type, id_of['entity'], name=brand, url=origin + '/'))
    else:  # no publisher name: keep the page in a WebSite without inventing one
        graph[0].pop('isPartOf', None)
    graph += image_nodes
    if article.get('faq'):
        graph.append(json_ld_node_builders.faq_page(id_of['faq'], url=url, questions=article['faq'], website_id=id_of['website'], lang=lang))
        if not brand:
            graph[-1].pop('isPartOf', None)
    how = how_to_and_faq_facts.steps({}, {'sections': article.get('sections') or []},
                      how_to=bool(re.search(r'(?i)\bhow to\b|step[- ]by[- ]step', (article.get('title') or '') + ' ' + article['h1'])))
    if how:
        graph.append(json_ld_node_builders.how_to(id_of['howto'], name=how['name'] or article['h1'], url=url, steps=how['steps'], lang=lang,
                                  image_id=image_nodes[0]['@id'] if image_nodes else None))
    parts = [p for p in article['url'].strip('/').split('/') if p]
    crumbs, path = [('Home', origin + '/')], ''
    for i, part in enumerate(parts, 1):
        path += '/' + part
        crumbs.append((article['h1'] if i == len(parts) else part.replace('-', ' ').title(), origin + path))
    graph.append(json_ld_node_builders.breadcrumbs(id_of['breadcrumb'], crumbs))
    data, _issues, _dropped = json_ld_validation_rules.prune_invalid_nodes({'@context': json_ld_vocabulary.CONTEXT, '@graph': graph},
                                          visible=article_visible_text(article),
                                          keep={id_of['webpage'], id_of['article'], id_of['breadcrumb']})
    return data


class ArticleRenderer:
    """Tool: validated article -> Markdown file text + JSON-LD."""

    to_markdown = staticmethod(to_markdown)
    article_json_ld_graph = staticmethod(article_json_ld_graph)
