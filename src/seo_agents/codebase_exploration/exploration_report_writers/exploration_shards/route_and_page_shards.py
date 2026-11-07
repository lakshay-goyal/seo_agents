"""routes.json and pages/<route_id>.json: one row per route, one page shard per route (head FACTs, headings, outline)."""

from __future__ import annotations

from seo_agents.codebase_exploration.exploration_report_writers.report_schema_validation import EXPLORATION_SCHEMA_VERSION


class RouteAndPageShardsMixin:
    """ExplorationShardBuilder shards for routes.json and pages/<route_id>.json."""

    def routes(self):
        modes = {}
        for row in ((self.site.get('deterministic_signals') or {}).get('rendering_strategy') or {}).get('route_modes') or []:
            modes[row.get('route')] = row.get('modes') or []
        renderer = (self.site.get('framework') or {}).get('renderer')
        rows = []
        for page in sorted(self.pages, key=lambda p: p['url']):
            rendering = page.get('rendering') or {}
            route_modes = [m.lower() for m in modes.get(page.get('route'), [])]
            render = ('csr' if rendering.get('js_dependent') else next((m for m in ('ssg', 'isr', 'ssr', 'csr') if m in route_modes), None)
                      or {'csr': 'csr', 'ssr': 'ssr', 'ssg': 'ssg', 'static': 'static', 'hybrid': 'hybrid'}.get(renderer or '', 'unknown'))
            rows.append({'route_id': self.rid[page['id']], 'url': page['url'], 'route': page.get('route') if page.get('route') != page['url'] else None,
                         'template': page.get('template'), 'kind': page.get('kind'), 'instance_status': page.get('instance_status'),
                         'discovered_by': page.get('discovered_by'), 'render': render, 'head_scope': page.get('head_scope'),
                         'lens': page.get('lens'), 'http_status': (page.get('http') or {}).get('http_status'),
                         'click_depth': page['links'].get('click_depth'), 'in_count': page['links'].get('in_count'),
                         'orphan': page['links'].get('orphan_candidate') or None, 'file': 'pages/' + self.rid[page['id']] + '.json'})
        return {'schema': EXPLORATION_SCHEMA_VERSION, 'routes': rows}

    def page(self, page, link_ids, image_ids):
        head = page['head']
        facts, absent = {}, []
        for key in ('title', 'description', 'canonical', 'robots', 'lang', 'viewport'):
            fact = self.fact(head.get(key))
            if fact:
                facts[key] = fact
            else:
                absent.append(key)
        outline = []
        for block in (page['content'].get('blocks') or [])[:80]:
            if block.get('tag', '').startswith('h') and block.get('tag')[1:].isdigit():
                continue
            outline.append({'tag': block.get('tag'), 'text': (block.get('text') or '')[:200], 'section': block.get('section'),
                            'edit': self.edit(block.get('edit'))})
        rendering = page.get('rendering') or {}
        return {'schema': EXPLORATION_SCHEMA_VERSION, 'route_id': self.rid[page['id']], 'url': page['url'], 'template': page.get('template'),
                'composition': page.get('composition'), 'head_scope': page.get('head_scope'), 'head': facts, 'absent': absent,
                'h1_count': sum(h.get('level') == 1 for h in page['headings']),
                'word_count': rendering.get('rendered_words') or page['content'].get('main_words'),
                'raw_html_words': rendering.get('raw_html_words'),
                'headings': [{'level': h_['level'], 'text': h_.get('text'), 'method': self.method(h_.get('method')),
                              'edit': self.edit(h_.get('edit'), h_.get('candidates')), 'grounding': h_.get('grounding')}
                             for h_ in page['headings']],
                'outline': outline, 'link_ids': link_ids, 'image_ids': image_ids,
                'rendering': {k: rendering.get(k) for k in ('method', 'js_dependent', 'title_requires_js', 'links_only_after_js')},
                'http': {k: (page.get('http') or {}).get(k) for k in ('http_status', 'final_url')},
                'eeat': {s['signal']: s['status'] for s in page.get('eeat') or []},
                'landmarks': page.get('landmarks'), 'eeat_assessment': page.get('eeat_assessment'), 'mobile_parity': page.get('mobile_parity'),
                'content_source': page.get('content_source'), 'limitations': page.get('limitations')}
