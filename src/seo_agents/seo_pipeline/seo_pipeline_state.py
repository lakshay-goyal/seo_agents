"""SeoPipelineState: the data every pipeline step reads, grouped by the step that fills it in."""

from dataclasses import dataclass, field


@dataclass
class SeoPipelineState:
    # inputs
    github_url: str
    site_url: str | None = None          # deployed site to measure instead of building the repository
    build: bool = False                  # install + build + serve the repository inside the sandbox
    render: bool = False                 # render pages with Playwright and run Lighthouse
    # step 1: clone
    repo_path: str | None = None
    commit_sha: str | None = None
    # step 3: explore
    reports_dir: str | None = None       # <repo>/seo_reports
    site_model_dir: str | None = None
    repo_context_path: str | None = None
    legacy_reports: dict = field(default_factory=dict)
    # step 4: keywords
    keywords_dir: str | None = None
    # step 5: on-page + technical
    onpage_dir: str | None = None
    # step 6: off-page
    offpage_dir: str | None = None
    # step 7: bundle
    bundle_path: str | None = None
    # step 8: evaluate
    evaluation_dir: str | None = None    # <run folder>/evaluation (the evaluation report of this run)
    # failures of the optional steps (4, 5, 6, 8)
    errors: list = field(default_factory=list)
