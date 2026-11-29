"""Decide which report files go into the PR commit: summaries and on-page proposals first, then the smallest
remaining files while a byte budget lasts (SEO_PR_COMMIT_BUDGET); SEO_PR_COMMIT_FULL=1 commits everything.

    commit_priority(path)               0 = always committed ... 3 = only if it fits
    commit_plan(files, budget, full)    (committed {path: text}, excluded {path: size})
"""

from collections.abc import Callable
from dataclasses import dataclass

from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule
from seo_agents.utils import config
from seo_agents.utils.config import setting_int, setting_text

COMMIT_BUDGET = config.SEO_PR_COMMIT_BUDGET  # bytes of JSON committed to the client repo by default


KEYWORD_DELIVERABLE_PATHS = {"seo_reports/keywords/keyword_map.json", "seo_reports/keywords/summary.md",
                             "seo_reports/keywords/keyword_research.csv"}
# The off-page ledger carries outreach state between runs (the next run reads it from the clone), so it is always
# committed; the summary, drafts and opportunity table are the reviewer's deliverable.
OFFPAGE_ALWAYS_COMMITTED_PATHS = {"seo_reports/offpage/ledger.json", "seo_reports/offpage/summary.md"}
OFFPAGE_DELIVERABLE_PATHS = {"seo_reports/offpage/opportunities.csv", "seo_reports/offpage/measurement.json"}
# The Web Vitals history is the next run's baseline (before/after comparison of applied fixes), so it is always
# committed, like the off-page ledger; performance.json is the reviewer's Web Vitals deliverable.
PERFORMANCE_HISTORY_PATH = "seo_reports/exploration/performance_history.json"
PERFORMANCE_DELIVERABLE_PATH = "seo_reports/exploration/performance.json"


@dataclass(frozen=True)
class CommitPriorityRule:
    """One rule: matches(path, file name) -> truthy when the report file gets `priority` (0 = always committed)."""

    priority: int
    matches: Callable[[str, str], object]


COMMIT_PRIORITY_RULES_IN_PRIORITY_ORDER = (
    CommitPriorityRule(0, matches=lambda path, name: name in {"manifest.json", "summary.json"}),
    # article drafts are the content deliverable the reviewer reads in the PR
    CommitPriorityRule(0, matches=lambda path, name: path.startswith("seo_reports/onpage/articles/") and name.endswith(".md")),
    CommitPriorityRule(0, matches=lambda path, name: path in OFFPAGE_ALWAYS_COMMITTED_PATHS or path == PERFORMANCE_HISTORY_PATH),
    CommitPriorityRule(1, matches=lambda path, name: path.startswith("seo_reports/onpage/") or path in KEYWORD_DELIVERABLE_PATHS
                       or path == PERFORMANCE_DELIVERABLE_PATH),
    CommitPriorityRule(1, matches=lambda path, name: path.startswith("seo_reports/offpage/outreach/")
                       or path in OFFPAGE_DELIVERABLE_PATHS),
    CommitPriorityRule(2, matches=lambda path, name: name == "index.json"),
)


def commit_priority(path):
    """0 (always committed) .. 3 (only if it fits): the first matching COMMIT_PRIORITY_RULES_IN_PRIORITY_ORDER rule;
    no match -> 3."""
    name = path.rsplit("/", 1)[-1]
    rule = first_matching_rule(COMMIT_PRIORITY_RULES_IN_PRIORITY_ORDER, path, name)
    return rule.priority if rule else 3


def commit_plan(files, budget=None, full=None):
    """(committed, excluded) for {path: text}. Summary/manifest first, then on-page proposals, then the
    smallest remaining files while the byte budget lasts. full=True (SEO_PR_COMMIT_FULL=1) commits all."""
    full = setting_text("SEO_PR_COMMIT_FULL") == "1" if full is None else full
    if full:
        return dict(files), {}
    budget = budget if budget is not None else setting_int("SEO_PR_COMMIT_BUDGET")
    committed, excluded, used = {}, {}, 0
    for path in sorted(files, key=lambda p: (commit_priority(p), len(files[p].encode()), p)):
        size = len(files[path].encode())
        if commit_priority(path) == 0 or used + size <= budget:
            committed[path] = files[path]
            used += size
        else:
            excluded[path] = size
    return committed, excluded
