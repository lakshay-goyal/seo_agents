"""Site model: the page-centric SEO model of the site (one JSON per page, every value with an edit location).

    site_model_workflow.py   SiteModelWorkflow: the LangGraph (acquire -> build/serve -> URL manifest -> measure ->
                             crawl -> attribute -> LLM gap resolution -> assemble): edges, Send fan-out, concurrency
    site_model_stages/       one Stage class per graph node + SiteModelStageFactory (stages in run order)
    url_manifest.py          UrlManifestBuilder: adapter routes + static instances + sitemaps + build output + crawl
    source_lens/             SourceLens: what each page declares in source, with an edit location per value
    value_attribution/       ServedValueAttributor: map each measured (served) value back to its source location
    site_model_builder.py    SiteModelBuilder + explore_site() entry, site facts (site.json), planning index (index.json)
    site_model_settings.py   resolve_site_model_settings(): explicit argument, else env var, else default
    site_model_assembly/     page assembly, E-E-A-T / keyword profiles, Lighthouse + link checks, link graph, gaps,
                             near duplicates, edit verification, validation, edit scope, hreflang, hosting detection
    issue_ranking.py         IssueRanker: the ranked issue list in exploration/summary.json
"""
