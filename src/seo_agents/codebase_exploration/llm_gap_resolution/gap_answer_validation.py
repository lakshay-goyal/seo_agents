"""Gap-worker answers: JSON response schemas (structured outputs) and the validators that accept or reject them.\n\nThe model answers with candidate IDs and enums only; code validates the answer against the task packet."""

from __future__ import annotations

import re

from seo_agents.codebase_exploration.llm_gap_resolution.gap_task_prompts import GAP_TASK_PROMPT_LIMITS
from seo_agents.shared.exploration_contract.page_field_record import EDIT_KIND_ADD, SITE_MODEL_EDIT_KINDS

# Every site-model edit kind except `add` (a gap answer locates an existing value), in SITE_MODEL_EDIT_KINDS order.
GAP_ANSWER_EDIT_KINDS = [kind for kind in SITE_MODEL_EDIT_KINDS if kind != EDIT_KIND_ADD]
GAP_ANSWER_INTENTS = ['informational', 'commercial', 'transactional', 'navigational', 'local', 'unknown']
ORIGINS = ['local', 'runtime', 'unknown']
TRI = ['present', 'absent', 'unclear']
EEAT_KEYS = ('authorship', 'dates', 'trust_pages', 'citations')
ENUM_KEYS = {'intent', 'origin', *EEAT_KEYS}


TOPIC_QUERY_STOPWORDS = set('a an the and or of for to in on at by with from your you our my is are be how what why best vs near'.split())


# ---------------------------------------------------------------- response schemas (structured outputs)
def _obj(properties, required):
    return {'type': 'object', 'properties': properties, 'required': required, 'additionalProperties': False}


REASON = {'type': 'string', 'maxLength': GAP_TASK_PROMPT_LIMITS['REASON_MAX']}
GAP_ANSWER_SCHEMAS = {
    'attribute_value': _obj({'candidate': {'type': 'string'}, 'reason': REASON}, ['candidate', 'reason']),
    'explain_computed': _obj({'line_id': {'type': 'string'}, 'origin': {'type': 'string', 'enum': ORIGINS},
                              'value_source': {'type': 'string', 'maxLength': GAP_TASK_PROMPT_LIMITS['VALUE_SOURCE_MAX']}, 'reason': REASON},
                             ['line_id', 'origin', 'value_source', 'reason']),
    'topic_intent': _obj({'primary_topic': {'type': 'string'}, 'intent': {'type': 'string', 'enum': GAP_ANSWER_INTENTS},
                          'candidate_queries': {'type': 'array', 'items': {'type': 'string'}, 'maxItems': GAP_TASK_PROMPT_LIMITS['MAX_QUERIES']},
                          'reason': REASON}, ['primary_topic', 'intent', 'candidate_queries', 'reason']),
    'eeat_classify': _obj({**{k: {'type': 'string', 'enum': TRI} for k in EEAT_KEYS},
                           'evidence_ids': {'type': 'array', 'items': {'type': 'string'}}, 'reason': REASON},
                          [*EEAT_KEYS, 'evidence_ids', 'reason']),
    'enumerate_instances': _obj({'group': {'type': 'string'}, 'reason': REASON}, ['group', 'reason']),
    'route_adapter': _obj({'framework': {'type': 'string'}, 'rules': {'type': 'array', 'maxItems': GAP_TASK_PROMPT_LIMITS['MAX_RULES'], 'items': _obj({
        'path_regex': {'type': 'string'}, 'url_template': {'type': 'string'}, 'index_names': {'type': 'array', 'items': {'type': 'string'}},
        'dynamic_syntax': {'type': 'string'}}, ['path_regex', 'url_template', 'index_names', 'dynamic_syntax'])},
        'reason': {'type': 'string'}}, ['framework', 'rules', 'reason']),
}


# ---------------------------------------------------------------- validators
def casefolded_word_tokens(text):
    """Casefolded word tokens (a-z/0-9 start; ' + . - allowed inside)."""
    return re.findall(r"[a-z0-9][a-z0-9'+.-]*", str(text or '').casefold())


def grounding_vocabulary(packet):
    parts = [packet.get('url'), packet.get('title'), packet.get('description'), packet.get('copy')] + list(packet.get('headings') or [])
    vocab = set()
    for part in parts:
        for word in casefolded_word_tokens(re.sub(r'[/_\-]+', ' ', str(part or ''))):
            vocab.add(word.strip(".'"))
            vocab.add(word.strip(".'").rstrip('s'))
    return vocab


def _validate_attribute_value(task, answer):
    ids = {c['id'] for c in task['packet']['candidates']} | {'none'}
    if answer.get('candidate') not in ids:
        raise ValueError('candidate must be one of ' + ', '.join(sorted(ids)))


def _validate_explain_computed(task, answer):
    ids = {l['id'] for l in task['packet']['lines']} | {'none'}
    if answer.get('line_id') not in ids:
        raise ValueError('line_id must be one of the given line ids or none')
    answer['origin'] = answer.get('origin') or 'unknown'
    if answer['origin'] not in ORIGINS:
        raise ValueError('origin must be one of ' + ', '.join(ORIGINS))


def _validate_topic_intent(task, answer):
    if answer.get('intent') not in GAP_ANSWER_INTENTS:
        raise ValueError('intent must be one of ' + ', '.join(GAP_ANSWER_INTENTS))
    queries = answer.get('candidate_queries', answer.pop('target_queries', None))
    if queries is None:
        queries = []
    if not isinstance(queries, list) or len(queries) > GAP_TASK_PROMPT_LIMITS['MAX_QUERIES'] or not all(isinstance(q, str) and q.strip() for q in queries):
        raise ValueError(f"candidate_queries must be a list of at most {GAP_TASK_PROMPT_LIMITS['MAX_QUERIES']} non-empty strings")
    vocab = grounding_vocabulary(task.get('packet') or {})
    cleaned = []
    for query in queries:
        tokens = casefolded_word_tokens(query)
        if not GAP_TASK_PROMPT_LIMITS['QUERY_MIN_WORDS'] <= len(tokens) <= GAP_TASK_PROMPT_LIMITS['QUERY_MAX_WORDS']:
            raise ValueError(f"each query must be {GAP_TASK_PROMPT_LIMITS['QUERY_MIN_WORDS']}-{GAP_TASK_PROMPT_LIMITS['QUERY_MAX_WORDS']} words: {query[:60]!r}")
        missing = [t for t in tokens if t not in TOPIC_QUERY_STOPWORDS and t.strip(".'") not in vocab and t.strip(".'").rstrip('s') not in vocab]
        if vocab and missing:
            raise ValueError('query words not found in the page text (do not invent): ' + ', '.join(missing[:5]))
        cleaned.append(' '.join(tokens))
    answer['candidate_queries'] = cleaned
    topic = answer.get('primary_topic')
    if answer['intent'] == 'unknown' and not topic:
        answer['primary_topic'] = ''
    elif not isinstance(topic, str) or not GAP_TASK_PROMPT_LIMITS['TOPIC_MIN_WORDS'] <= len(topic.split()) <= GAP_TASK_PROMPT_LIMITS['TOPIC_MAX_WORDS']:
        raise ValueError(f"primary_topic must be {GAP_TASK_PROMPT_LIMITS['TOPIC_MIN_WORDS']}-{GAP_TASK_PROMPT_LIMITS['TOPIC_MAX_WORDS']} words")


def _validate_eeat(task, answer):
    answer.pop('expertise_evidence', None)
    for key in EEAT_KEYS:
        if answer.get(key) not in TRI:
            raise ValueError(key + ' must be one of present|absent|unclear')
    ids = {c['id'] for c in task['packet']['candidates']}
    if not set(answer.get('evidence_ids') or []) <= ids:
        raise ValueError('evidence_ids must be candidate ids')


def _validate_enumerate(task, answer):
    ids = {g['id'] for g in task['packet']['groups']} | {'none'}
    if answer.get('group') not in ids:
        raise ValueError('group must be one of the given ids or none')


def _validate_route_adapter(task, answer):
    rules = answer.get('rules')
    if (answer.get('framework') or '').casefold() == 'unknown' and rules in (None, []):
        answer['rules'] = []
        return
    if not isinstance(rules, list) or not GAP_TASK_PROMPT_LIMITS['MIN_RULES'] <= len(rules) <= GAP_TASK_PROMPT_LIMITS['MAX_RULES']:
        raise ValueError(f"rules must be a list of {GAP_TASK_PROMPT_LIMITS['MIN_RULES']}-{GAP_TASK_PROMPT_LIMITS['MAX_RULES']} rules "
                         "(or framework 'unknown' with no rules)")
    files = task['packet']['files']
    for rule in rules:
        try:
            regex = re.compile(rule['path_regex'])
        except (re.error, KeyError, TypeError) as error:
            raise ValueError('invalid path_regex: ' + str(error)[:80]) from error
        if 'route' not in regex.groupindex:
            raise ValueError("path_regex needs a named group 'route'")
        matched = [f for f in files if regex.match(f)]
        if not matched:
            raise ValueError('rule matches no listed file: ' + rule['path_regex'][:80])
        if any(re.search(r'(?:^|/)(?:tests?|node_modules|__tests__)/', f) for f in matched):
            raise ValueError('rule matches test or dependency files')


VALIDATORS = {
    'attribute_value': _validate_attribute_value,
    'explain_computed': _validate_explain_computed,
    'topic_intent': _validate_topic_intent,
    'eeat_classify': _validate_eeat,
    'enumerate_instances': _validate_enumerate,
    'route_adapter': _validate_route_adapter,
}


def validate_gap_answer(task, answer):
    """Validate a gap worker's JSON answer for its task kind (raises ValueError) and normalize reason/value_source."""
    kind = task['task']
    if not isinstance(answer, dict):
        raise ValueError('expected a JSON object')
    answer.pop('edit_kind', None)  # code derives the edit kind from the chosen candidate; never the model
    if kind in VALIDATORS:
        VALIDATORS[kind](task, answer)
    for key in ('reason', 'value_source'):
        if answer.get(key) is not None and not isinstance(answer[key], str):
            raise ValueError(key + ' must be a string')
        answer[key] = answer.get(key) or ''
    return answer
