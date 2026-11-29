"""validate_improvement_plan: the strict check of the improvement advisor's JSON answer.

The advisor (agent_performance_advisor.py) must answer with exactly this object
(shared/config/prompts/evals/improvement-advisor/SKILL.md):

    {"overall_assessment": "<2-4 sentences: how the agent performed>",
     "strengths": ["<what worked, with the evidence>", ...],
     "weaknesses": ["<what did not, with the evidence>", ...],
     "prioritized_improvements": [{"title": "<short name of the change>",
                                   "why": "<which evaluator result or timeline line shows the problem>",
                                   "how": "<the concrete change: a prompt, a tool, the workflow or a setting>",
                                   "expected_impact": "<what gets better, and how it will show in the evaluations>",
                                   "priority": "high" | "medium" | "low"}, ...],
     "needs_human_review": ["<something only a person can decide or check>", ...],
     "performance_rating": <integer 1..5>}

As with a verdict, the assessment is written BEFORE the rating, and a rating below 5 must come with at least one
improvement (a plan that says "not perfect" and proposes nothing is useless to the owner).

    validate_improvement_plan(answer) -> the clean plan dict, or ValueError saying what to fix (the repair feedback)
    validate_improvement(item, position) -> one clean prioritized_improvements entry
"""

from seo_agents.agent_evaluation.llm_judge.judge_verdict import (RATING_HIGHEST, non_empty_text_from, rating_from,
                                                                 require_reasoning_before_rating, text_list_from)

PRIORITIES = ('high', 'medium', 'low')
IMPROVEMENT_TEXT_FIELDS = ('title', 'why', 'how', 'expected_impact')
IMPROVEMENT_LIMIT = 10          # more than this is a wish list, not a plan
FIELD_CHARS = 800


def validate_improvement(item, position):
    """One prioritized_improvements entry -> {'title', 'why', 'how', 'expected_impact', 'priority'}."""
    name = f'prioritized_improvements[{position}]'
    if not isinstance(item, dict):
        raise ValueError(name + ' must be a JSON object with ' + ', '.join(IMPROVEMENT_TEXT_FIELDS) + ' and priority')
    improvement = {}
    for key in IMPROVEMENT_TEXT_FIELDS:
        value = item.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f'{name}.{key} must be a non-empty string')
        improvement[key] = value.strip()[:FIELD_CHARS]
    priority = str(item.get('priority') or '').strip().lower()
    if priority not in PRIORITIES:
        raise ValueError(f'{name}.priority must be one of ' + ' | '.join(PRIORITIES) + f', got {item.get("priority")!r}')
    improvement['priority'] = priority
    return improvement


def validate_improvement_plan(answer):
    """The advisor's parsed JSON -> the clean plan (improvements sorted high -> low priority, order kept within one)."""
    if not isinstance(answer, dict):
        raise ValueError('the answer must be one JSON object')
    assessment = non_empty_text_from(answer, 'overall_assessment')
    strengths = text_list_from(answer, 'strengths')
    weaknesses = text_list_from(answer, 'weaknesses')
    needs_human_review = text_list_from(answer, 'needs_human_review')
    raw_improvements = answer.get('prioritized_improvements')
    if not isinstance(raw_improvements, list):
        raise ValueError('"prioritized_improvements" must be a JSON array of objects '
                         '(use [] when there is nothing to change)')
    improvements = [validate_improvement(item, position) for position, item in enumerate(raw_improvements)]
    rating = rating_from(answer, 'performance_rating')
    require_reasoning_before_rating(answer, 'overall_assessment', 'performance_rating')
    if rating < RATING_HIGHEST and not improvements:
        raise ValueError(f'a performance_rating below {RATING_HIGHEST} needs at least one entry in '
                         '"prioritized_improvements" that says what to change')
    improvements.sort(key=lambda improvement: PRIORITIES.index(improvement['priority']))
    return {'overall_assessment': assessment, 'performance_rating': rating, 'strengths': strengths,
            'weaknesses': weaknesses, 'prioritized_improvements': improvements[:IMPROVEMENT_LIMIT],
            'needs_human_review': needs_human_review}
