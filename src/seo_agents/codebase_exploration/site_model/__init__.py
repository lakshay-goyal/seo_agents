"""Site model: the page-centric SEO model of the site (one JSON per page, every value with an edit location).

    site_model_workflow.py   SiteModelWorkflow(config, model_factory): the LangGraph (acquire -> build/serve -> URL
                             manifest -> measure -> crawl -> attribute -> LLM gap resolution -> assemble): every node
                             and edge, Send fan-out, concurrency, served-site lifecycle
    site_model_stages/       one Stage class per graph node
    url_manifest.py          UrlManifestBuilder: adapter routes + static instances + sitemaps + build output + crawl
    source_lens/             SourceLens: what each page declares in source, with an edit location per value
    value_attribution/       ServedValueAttributor: map each measured (served) value back to its source location
    site_model_builder.py    explore_site() entry (settings -> SiteModelWorkflow) + SiteModelBuilder tool wrapper
    site_model_settings.py   resolve_site_model_settings(): explicit argument, else the setting (utils/config.py)
    site_model_assembly/     page assembly, E-E-A-T / keyword profiles, Lighthouse + link checks, link graph, gaps,
                             near duplicates, edit verification, validation, edit scope, hreflang, hosting detection
    issue_ranking.py         IssueRanker: the ranked issue list in exploration/summary.json
"""
