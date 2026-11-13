"""Edit scope: does changing an EDIT affect one route or many? shell | layout | template | data | literal, plus head_scope.

    EDIT_SCOPE_RULES_IN_PRIORITY_ORDER  data | shell | template | layout, first matching rule wins (else literal)
    annotate_scope()   scope + shared_by (+ template_n) on every EDIT, head_scope on every page
    renders_on_every_route()  a file whose output renders on every route (SPA index.html, root layout, header partial)
    head_scope_for()   'shared-shell' | 'shared-layout' | 'per-route' from where a page's title is edited
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
import re

from seo_agents.codebase_exploration.site_model.site_model_assembly.page_edit_pointers import page_edits
from seo_agents.shared.exploration_contract.page_field_record import DATA_FILE_EDIT_KINDS
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule

APP_SHELL_OR_ROOT_LAYOUT_FILE = re.compile(r'(?:^|/)(?:index\.html?|app\.html|_document\.[jt]sx?|_app\.[jt]sx?|app\.vue|theme\.liquid|'
                                           r'header\.php|footer\.php|baseof\.html|_layouts/default\.html|layouts/default\.(?:vue|html|njk|hbs)|'
                                           r'default\.hbs|base\.html|layout\.(?:html|njk|liquid|pug|ejs)|_layout\.cshtml|application\.html\.erb|'
                                           r'app\.blade\.php|\+layout\.svelte|layout\.[jt]sx?|root\.[jt]sx?|Layout\.astro|BaseLayout\.astro|Base\.astro)$')


def is_spa(fingerprint):
    fingerprint = fingerprint or {}
    return fingerprint.get('renderer') == 'csr' or str(fingerprint.get('primary') or '').endswith('-spa') \
        or fingerprint.get('primary') in {'angular', 'static-spa'}


def renders_on_every_route(file, pages, fingerprint=None):
    """A file whose output renders on every route: SPA index.html, root layout, theme layout, header partial."""
    if not file:
        return False
    real = [p for p in pages if p.get('instance_status') != 'template'] or pages
    composed = [set(p.get('composition') or []) for p in real]
    in_all = len(composed) > 1 and all(file in c for c in composed)
    own_template = sum(p.get('template') == file for p in real)
    if APP_SHELL_OR_ROOT_LAYOUT_FILE.search(file):
        if re.search(r'(?:^|/)(?:layout\.[jt]sx?|\+layout\.svelte)$', file) and \
                file.count('/') > (2 if file.startswith('src/') else 1):
            return False  # nested layouts (app/blog/layout.tsx) are layouts, not the shell
        if re.search(r'(?:^|/)index\.html?$', file):
            # Static sites: about/index.html is a page. Only the SPA entry document is the shell.
            return is_spa(fingerprint) and file.count('/') <= 1 or in_all and own_template < len(real)
        return own_template < len(real) or in_all
    return in_all and own_template < len(real)


def _no_extra_details(edit, repeats):
    return None


def _record_template_instance_count(edit, repeats):
    edit['template_n'] = edit.get('template_n') or repeats


@dataclass(frozen=True)
class EditScopeRule:
    """One edit scope: when it applies to an EDIT, and any extra field it records on the edit.

    matches(edit, page, shared_by, repeats, file_renders_on_every_route) -> truthy when the edit has this scope;
    record_details(edit, repeats) writes extra fields (template_n) before `scope` is set."""

    name: str
    matches: Callable[[dict, dict, list, int, bool], object]
    record_details: Callable[[dict, int], None] = _no_extra_details


EDIT_SCOPE_RULES_IN_PRIORITY_ORDER = (
    EditScopeRule(
        'data',  # a pointer into a data file: safe to change per instance
        matches=lambda edit, page, shared, repeats, file_renders_on_every_route:
            edit.get('kind') in DATA_FILE_EDIT_KINDS and edit.get('pointer')),
    EditScopeRule(
        'shell',  # the file renders on every route
        matches=lambda edit, page, shared, repeats, file_renders_on_every_route: file_renders_on_every_route),
    EditScopeRule(
        'template',  # one source line renders N instances: change once, affects all
        matches=lambda edit, page, shared, repeats, file_renders_on_every_route:
            edit.get('in_loop') or edit.get('template_n') or repeats > 1,
        record_details=_record_template_instance_count),
    EditScopeRule(
        'layout',  # shared by more than one route, and not the page's own template
        matches=lambda edit, page, shared, repeats, file_renders_on_every_route:
            (len(shared) > 1 or edit.get('shared')) and edit['file'] != page.get('template')),
)


def edit_key(edit):
    return (edit.get('file'), edit.get('line'), edit.get('pointer'), edit.get('i18n_key'))


def annotate_scope(pages, fingerprint=None):
    """scope + shared_by (+ template_n) on every EDIT, and head_scope per page.

    scope: shell (renders on every route) | layout (shared by >1 route) | template (one source line renders
    N instances: change once, affects all) | data (pointer into a data file: safe per instance) | literal.
    """
    fingerprint = fingerprint or {}
    sharing, per_page_count = {}, Counter()
    for page in pages:
        for _, item, _, key in page_edits(page):
            edit = item.get(key)
            if isinstance(edit, dict) and edit.get('file'):
                k = edit_key(edit)
                sharing.setdefault(k, set()).add(page['id'])
                if key in {'edit'}:
                    per_page_count[(page['id'], k)] += 1
    shell_cache = {}
    for page in pages:
        for pointer, item, _, key in page_edits(page):
            edit = item.get(key)
            if not isinstance(edit, dict) or not edit.get('file'):
                continue
            k = edit_key(edit)
            file = edit['file']
            if file not in shell_cache:
                shell_cache[file] = renders_on_every_route(file, pages, fingerprint)
            shared = sorted(sharing.get(k, {page['id']}) | {p for p in edit.get('used_by_pages') or [] if isinstance(p, str)})
            edit['shared_by'] = shared
            repeats = per_page_count[(page['id'], k)]
            rule = first_matching_rule(EDIT_SCOPE_RULES_IN_PRIORITY_ORDER, edit, page, shared, repeats, shell_cache[file])
            if rule:
                rule.record_details(edit, repeats)
                edit['scope'] = rule.name
            else:
                edit['scope'] = 'literal'
        page['head_scope'] = head_scope_for(page, fingerprint)


def head_scope_for(page, fingerprint):
    """'shared-shell' | 'shared-layout' | 'per-route' for one page, from where its title is edited.

    Deliberately not config.framework_head_recipes.head_scope: that one decides from the framework alone and can
    answer 'mixed', which the routes schema does not allow."""
    title_edit = (page['head'].get('title') or {}).get('edit') or page['head'].get('add_target') or {}
    spa = is_spa(fingerprint)
    if title_edit.get('scope') == 'shell' and (spa or len(title_edit.get('shared_by') or []) > 1):
        return 'shared-shell'
    if title_edit.get('scope') in {'layout', 'template'} and len(title_edit.get('shared_by') or []) > 1:
        return 'shared-layout'
    return 'per-route'
