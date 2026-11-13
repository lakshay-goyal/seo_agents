"""Page-centric SEO site model: one complete, edit-ready JSON model of any website.

`explore_site(repo_path, ...)` runs the deterministic orchestrator (doc §11):

  A acquire     snapshot once -> framework fingerprint -> unified element index
  B build/serve site_url | pre-built static HTML | opt-in build + serve | source-only
  C URL manifest adapter routes ∪ static params ∪ content collections ∪ sitemaps ∪ build output ∪ crawl
  D measure     raw HTML + rendered DOM (desktop/mobile) + Lighthouse + link checks (parallel, no LLM)
  E attribute   every rendered value -> file:line:col + edit kind; ambiguous -> gap queue
  F LLM gap resolution  LlmGapResolver: cheap-model answers on small task packets (optional; model_factory = provider)
  G assemble    index.json (planning view) + site.json (site-level facts) + pages/<id>.json; validators

Output files (when `output_dir` is given, written by `exploration_report_writers/site_model_writer.py`): index.json, site.json,
pages/<page_id>.json.
Every head/heading/link/image value carries `{value, method, edit, confidence}` where
`edit.kind` is literal | json | yaml | markdown | i18n | prop | computed | cms | add.

This module holds only the entry point:
    explore_site()      resolve settings (site_model_settings.py) and run SiteModelWorkflow
    SiteModelBuilder    tool wrapper around explore_site()
The helpers the workflow stages call (including site_facts / planning_index for site.json and index.json) live in
site_model_assembly/.
"""

from __future__ import annotations

from seo_agents.codebase_exploration.site_model.site_model_settings import resolve_site_model_settings


def explore_site(repo_path=None, *, site_url=None, render=None, build=None, run_gap_workers=None, output_dir=None,
                 snapshot=None, deterministic=None, measure=None, lighthouse=None, check_links=None,
                 max_pages=None, workers=None, timeout=30, model_factory=None):
    """Explore one repository (any framework) and return {'index', 'site', 'pages'}.

    site_url  measure a deployed site (no build); render: Playwright desktop+mobile DOM;
    build     install+build+serve in the sandbox; measure: True/False forces the runtime lenses
              on/off; None (default) measures pre-built static HTML when present (SEO_MEASURE_PREBUILT=0 disables);
    run_gap_workers: cheap-model gap resolution (default: on when OPENROUTER_API_KEY is set);
    model_factory: the model provider for gap resolution, factory(tier, temperature, label) -> chat model
              (default: the OpenRouter gap-worker models);
    deterministic: the exploration signals, i.e. the SEO signal collectors' results (an ExplorationSignals or a
              {collector name: result} dict); without them the site model discovers the routes itself.
    """
    from seo_agents.codebase_exploration.site_model.site_model_workflow import SiteModelWorkflow
    config = resolve_site_model_settings(repo_path, site_url=site_url, render=render, build=build,
                                         run_gap_workers=run_gap_workers, output_dir=output_dir,
                                         deterministic=deterministic, measure=measure, lighthouse=lighthouse,
                                         check_links=check_links, max_pages=max_pages, workers=workers, timeout=timeout)
    return SiteModelWorkflow(config, model_factory=model_factory).run(snapshot=snapshot)


class SiteModelBuilder:
    """Tool: build the page-centric site model (runs the site-model LangGraph; see site_model_workflow.py)."""

    name = 'site_model_builder'

    def build(self, repo_path=None, **options):
        """{'index', 'site', 'pages'}; options are those of `explore_site` (site_url, render, build, output_dir, ...)."""
        return explore_site(repo_path, **options)
