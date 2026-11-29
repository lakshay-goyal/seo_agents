"""The numeric limits shared by the keyword prompts and the validators, so the two can never disagree.

KeywordSkillWriter renders them into the prompts ({{NAME}} placeholders); business_profile_validation.py and
candidate_validation.py enforce them on the model's answer.
"""

KEYWORD_GENERATION_LIMITS = {
    'LONG_TAIL_MIN_WORDS': 3,          # Tail.LONG = >= 3 words
    'SHORT_TAIL_MAX_WORDS': 2,         # Tail.SHORT = 1-2 words (only when needs['short_tail'] > 0)
    'MAX_WORDS': 10,                   # primary / secondary / question
    'CONVERSATIONAL_MAX_WORDS': 16,    # GEO prompts are full sentences
    'RATIONALE_MAX_CHARS': 240,
    'MAX_INVALID_RATIO': 0.25,
    'OFFERING_MAX_CHARS': 300,
    'PROFILE_LIST_MAX': 12,
}
