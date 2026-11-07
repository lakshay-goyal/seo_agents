"""Optional reporting features a keyword research component may add (small @runtime_checkable Protocols).

Interface Segregation: ResearchToolkit / KeywordGenerator / KeywordJudge (keyword_research_protocols.py) are all the
workflow needs. Each extra value a component MAY report is its own named Protocol, and the workflow asks
`isinstance(component, Feature)` before reading it:

    ReportsGenerationMetadata   generator.last_meta          (GenerateKeywordCandidatesNode: an empty answer + 'failed' -> page error)
    ReportsJevMode              judge.mode                   (summary.json jev_mode)
    ReportsJudgeFilters         judge.filters                (keyword_map.json filters.judge)
    ReportsCosts                toolkit / generator / judge .usage   (summary.json costs)

These are @runtime_checkable, so isinstance() only checks that the attribute exists on the object or its class
(inspect.getattr_static); it does not check the attribute's type or value. A feature that is "an attribute or a
zero-argument method" is read by KeywordResearchWorkflow.read_capability_value().
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, runtime_checkable


@runtime_checkable
class ReportsGenerationMetadata(Protocol):
    """A generator that keeps metadata about its most recent call (LlmKeywordGenerator: attempts, errors, 'failed').
    GenerateKeywordCandidatesNode turns an empty answer with last_meta['failed'] into a page error."""

    last_meta: dict


@runtime_checkable
class ReportsJevMode(Protocol):
    """A judge that says how it judges (JevKeywordJudge: 'jev' or 'heuristic-no-jev'); written to summary.json as
    jev_mode. A plain value or a zero-argument method."""

    mode: str | Callable[[], str]


@runtime_checkable
class ReportsJudgeFilters(Protocol):
    """A judge that reports the filters it applied; written to keyword_map.json filters.judge (only a dict is kept).
    A plain value or a zero-argument method."""

    filters: dict | Callable[[], dict]


@runtime_checkable
class ReportsCosts(Protocol):
    """A component (toolkit, generator or judge) that reports what it spent; written to summary.json costs.
    A plain value or a zero-argument method; an empty value or a raising method is left out."""

    usage: dict | Callable[[], dict]
