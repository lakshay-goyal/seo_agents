"""JudgeVerdict: what the LLM judge decided about one piece of evidence, and the strict check of its raw answer.

The judge must answer with exactly this JSON object (shared/config/prompts/evals/_principles.md, "Output"):

    {"reasoning": "<what the evidence shows, with examples>",
     "issues": ["<one concrete problem>", ...],
     "suggestions": ["<one concrete change to the agent>", ...],
     "rating": <integer 1..5>}

    JudgeVerdict                  the validated answer plus the rubric, the model, the 0..1 score and passed / failed
    score_for_rating(rating)      1..5 -> 0.0..1.0, so judge scores average with every other evaluator's score
    validate_judge_answer(answer) the parsed JSON -> a clean dict, or ValueError saying exactly what to fix
    rating_from / non_empty_text_from / text_list_from / require_reasoning_before_rating
                                  the field checks (improvement_plan_validation.py reuses them)

Why the checks are strict: a judge that answers in the wrong shape is asked again with the ValueError text as feedback
(the repair turn), so every message here is written for the model to act on.

Why `reasoning` must come BEFORE `rating`: a model writes its answer left to right. When the rating comes first, the
reasoning that follows only defends a number already chosen; when the reasoning comes first, the rating is derived
from it. "Reason first, then score" is the standard order for an LLM judge, so it is enforced here.

A rating is accepted as 4, "4" or 4.0 (the same number in three spellings; a repair turn would cost a model call and
change nothing). 4.5, "good", true and anything outside 1..5 are rejected.
"""

from dataclasses import dataclass, field

RATING_LOWEST = 1
RATING_HIGHEST = 5
ISSUE_LIST_LIMIT = 12         # a judge that lists more than this is rambling; the extra entries are dropped
TEXT_ITEM_CHARS = 600         # longest issue / suggestion kept


@dataclass
class JudgeVerdict:
    """One graded answer of the judge."""

    rubric: str                # the rubric name ('keyword-relevance')
    model: str                 # the model that judged
    rating: int                # RATING_LOWEST..RATING_HIGHEST, as defined by the rubric's scale
    score: float               # score_for_rating(rating)
    passed: bool               # rating >= EvaluationSettings.judge_pass_score
    reasoning: str
    issues: list = field(default_factory=list)        # concrete problems the judge saw
    suggestions: list = field(default_factory=list)   # concrete changes to the agent
    attempts: int = 1          # model answers needed (more than 1 = the first answer had the wrong shape)


def score_for_rating(rating):
    """1 -> 0.0, 2 -> 0.25, 3 -> 0.5, 4 -> 0.75, 5 -> 1.0."""
    return (rating - RATING_LOWEST) / (RATING_HIGHEST - RATING_LOWEST)


def rating_from(answer, key):
    """answer[key] as an integer RATING_LOWEST..RATING_HIGHEST (see the module docstring for the accepted spellings)."""
    value = answer.get(key)
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f'"{key}" must be an integer from {RATING_LOWEST} to {RATING_HIGHEST}, got {value!r}')
    if not RATING_LOWEST <= value <= RATING_HIGHEST:
        raise ValueError(f'"{key}" must be between {RATING_LOWEST} and {RATING_HIGHEST}, got {value}')
    return value


def non_empty_text_from(answer, key):
    """answer[key] as a stripped, non-empty string."""
    value = answer.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'"{key}" must be a non-empty string')
    return value.strip()


def text_list_from(answer, key, limit=ISSUE_LIST_LIMIT):
    """answer[key] as a list of non-empty strings (a missing key is an error: the judge must write [] itself)."""
    value = answer.get(key)
    if not isinstance(value, list):
        raise ValueError(f'"{key}" must be a JSON array of strings (use [] when there is nothing to list)')
    items = []
    for item in value:
        if not isinstance(item, str):
            raise ValueError(f'every entry of "{key}" must be a string, got {type(item).__name__}')
        if item.strip():
            items.append(item.strip()[:TEXT_ITEM_CHARS])
    return items[:limit]


def require_reasoning_before_rating(answer, reasoning_key, rating_key):
    """The reasoning field must be written before the rating field (JSON objects keep the order they were written in)."""
    keys = list(answer)
    if keys.index(reasoning_key) > keys.index(rating_key):
        raise ValueError(f'write "{reasoning_key}" before "{rating_key}": decide the rating from your reasoning, '
                         'not the reverse')


def validate_judge_answer(answer):
    """The judge's parsed JSON -> {'reasoning', 'issues', 'suggestions', 'rating'}; ValueError says what to fix."""
    if not isinstance(answer, dict):
        raise ValueError('the answer must be one JSON object')
    reasoning = non_empty_text_from(answer, 'reasoning')
    issues = text_list_from(answer, 'issues')
    suggestions = text_list_from(answer, 'suggestions')
    rating = rating_from(answer, 'rating')
    require_reasoning_before_rating(answer, 'reasoning', 'rating')
    if rating < RATING_HIGHEST and not issues:
        raise ValueError(f'a rating below {RATING_HIGHEST} needs at least one entry in "issues" that says what was wrong')
    return {'reasoning': reasoning, 'issues': issues, 'suggestions': suggestions, 'rating': rating}
