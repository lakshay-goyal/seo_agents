"""Report publishing: bundle the pipeline's reports (analyze phase) and open the reports pull request (publish phase).

Files, in reading order:
    report_bundle_writer.py           pipeline step 6: collect seo_reports/** into one bundle JSON
    report_path_scrubber.py           remove machine-local paths (checkout folder, /tmp) from committed text
    commit_budget_planner.py          which files fit in the PR commit (summaries first, then a byte budget)
    pull_request_body_renderer.py     the PR title and Markdown body
    github_pull_request_publisher.py  GitHubPullRequestPublisher: fork, branch, commit, push, open the PR
"""
