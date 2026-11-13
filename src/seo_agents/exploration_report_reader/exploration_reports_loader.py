"""Loads the exploration output (seo_reports/) into one ExplorationReports object.

Steps 4 (keyword research) and 5 (SEO optimization) read the site only through exploration_report_reader/; they
never read client source. Page-record readers are in page_field_accessors.py, whole-report lookups in
exploration_report_lookups.py and page selection in page_selection.py.

Accepted roots: the `seo_reports/` folder (with `site_model/` inside) or a `site_model/` folder itself.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path

from seo_agents.exploration_report_reader.exploration_report_lookups import measured_site_origin
from seo_agents.shared.exploration_contract.exploration_signals import SiteSignalSummary
from seo_agents.shared.precondition_verifiers.input_verifier import InputVerifier


@dataclass
class ExplorationReports:
    """Everything the exploration step wrote: site model index/site/pages, repo context, optional keyword map."""

    root: Path
    site_model_dir: Path
    index: dict
    site: dict
    pages: dict  # page id -> page record
    repo_context: dict = field(default_factory=dict)
    exploration: dict = field(default_factory=dict)  # optional sharded output (seo_reports/exploration/)
    keyword_map: dict = field(default_factory=dict)  # optional keyword research (seo_reports/keywords/keyword_map.json)

    def page_rows(self):
        return self.index.get('pages') or []

    def site_signal_summary(self):
        """The SEO signal collectors' summary in site.json (`deterministic_signals`) as a SiteSignalSummary."""
        return SiteSignalSummary.from_site(self.site)


def load_reports(root) -> ExplorationReports:
    root = Path(root)
    model_dir = root / 'site_model' if (root / 'site_model' / 'index.json').exists() else root
    InputVerifier().verify_site_model_dir(model_dir, root)
    index = json.loads((model_dir / 'index.json').read_text())
    site = json.loads((model_dir / 'site.json').read_text()) if (model_dir / 'site.json').exists() else {}
    pages = {}
    for row in index.get('pages') or []:
        path = model_dir / (row.get('file') or ('pages/' + row['id'] + '.json'))
        if path.exists():
            pages[row['id']] = json.loads(path.read_text())
    base = model_dir.parent if model_dir.name == 'site_model' else model_dir
    context_path = base / 'repo_context.json'
    if not context_path.exists():
        context_path = base / 'exploration' / 'evidence' / 'repo_context.json'
    repo_context = json.loads(context_path.read_text()) if context_path.exists() else {}
    exploration = load_exploration_site_shards(base / 'exploration')
    return ExplorationReports(root=base, site_model_dir=model_dir, index=index, site=site, pages=pages, repo_context=repo_context,
                   exploration=exploration, keyword_map=load_keyword_map(base / 'keywords'))


def _read(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def load_exploration_site_shards(directory):
    """Optional sharded exploration output: only the small planner/site/route shards (evidence stays lazy)."""
    if not directory.is_dir():
        return {}
    out = {}
    for name in ('manifest', 'summary', 'site', 'routes', 'entity', 'images', 'links', 'metadata'):
        data = _read(directory / (name + '.json'))
        if data is not None:
            out[name] = data
    return out


KEYWORD_MAP_FILE = 'keyword_map.json'


def load_keyword_map(directory):
    """Optional keyword research output (keyword_research stage): {schema, market, business, generated_at, filters,
    pages: {page_id: PageKeywordPlan}}. Missing or unreadable -> {} (on-page falls back to model hypotheses)."""
    data = _read(Path(directory) / KEYWORD_MAP_FILE)
    if not isinstance(data, dict) or not isinstance(data.get('pages'), dict):
        return {}
    return {**data, 'path': str(Path(directory) / KEYWORD_MAP_FILE)}


class ExplorationReportsLoader:
    """Tool: load the exploration JSON (seo_reports/site_model + exploration + repo_context.json) for the on-page stage."""

    def load(self, root):
        return load_reports(root)

    def site_origin(self, reports, override=None):
        return measured_site_origin(reports, override)
