"""Gap-worker model calls: validation ladder (small -> small + feedback -> mid), self-consistency votes, transport
backoff, fail-fast on auth/credit errors (ProviderAuthFailureLatch), and a result cache keyed by packet + repo snapshot +
code version."""

from __future__ import annotations

from collections import Counter
import hashlib
import inspect
import json
from pathlib import Path
import re

from seo_agents.shared.config.llm_model_settings import gap_worker_max_tokens
from seo_agents.shared.config.prompts.system_prompts import gap_worker_retry_feedback
from seo_agents.shared.errors.error_reporting import describe_error, labelled_error
from seo_agents.external_service_clients.openrouter_llm.model_reply_json_parsing import parse_json_object
from seo_agents.shared.observability.agent_run_event import PointKind
from seo_agents.shared.observability.agent_run_logger import get_agent_run_logger
from seo_agents.shared.workflow_support.step_logger import log
from seo_agents.codebase_exploration.llm_gap_resolution.gap_answer_validation import ENUM_KEYS, GAP_ANSWER_SCHEMAS, validate_gap_answer
from seo_agents.codebase_exploration.llm_gap_resolution.gap_task_prompts import TASK_SKILL, load_gap_task_skill
from seo_agents.codebase_exploration.llm_gap_resolution.provider_auth_failure_latch import PROCESS_PROVIDER_AUTH_FAILURE_LATCH
from seo_agents.codebase_exploration.source_code_analysis.route_discovery.framework_route_adapters.route_rows_and_file_routing import substitute
from seo_agents.utils.config import setting_default, setting_text

GAP_CODE_VERSION = '2.0.0'  # bump when packets, validators or apply() change: invalidates both caches


# ---------------------------------------------------------------- model calls
def create_gap_worker_chat_model(tier, temperature=0, label=None, escalation=False):
    """Chat model for a gap worker tier, capped at the gap-worker max tokens for that tier."""
    from seo_agents.external_service_clients.openrouter_llm.chat_model_factory import get_chat_model
    return get_chat_model(tier, max_tokens=gap_worker_max_tokens(tier), label=label, temperature=temperature,
                          escalation=escalation)


def create_chat_model_for_tier(factory, tier, temperature, label, escalation):
    try:
        accepts = 'escalation' in inspect.signature(factory).parameters
    except (TypeError, ValueError):
        accepts = False
    return factory(tier, temperature, label, escalation=escalation) if accepts else factory(tier, temperature, label)


def ask_model_for_answer(model, system, packet, feedback=None, schema=None, name='answer'):
    """One validated-shape call. Transport errors back off; a provider that rejects response_format
    falls back to prompt-only JSON (brace scan)."""
    from langchain_core.messages import HumanMessage
    from seo_agents.external_service_clients.openrouter_llm.model_call_retry import call_with_backoff
    from seo_agents.external_service_clients.openrouter_llm.prompt_cache_and_json_schema import cached_system_message, with_json_schema
    content = json.dumps(packet, ensure_ascii=False)
    if feedback:
        content += gap_worker_retry_feedback(feedback)
    messages = [cached_system_message(system, model), HumanMessage(content=content)]
    bound = with_json_schema(model, schema, name) if schema else model
    try:
        response = call_with_backoff(lambda: bound.invoke(messages), label=name)
    except Exception as error:  # noqa: BLE001 - only a response_format rejection is retried here
        if bound is model or not re.search(r'response_format|json_schema|structured', str(error), re.I):
            raise
        response = call_with_backoff(lambda: model.invoke(messages), label=name)
    return parse_json_object(response.content)


# The configured cache folder unless the setting is overridden with a folder of its own ('' or '0' keep the default).
GAP_CACHE = Path(setting_text('SEO_GAP_CACHE') if setting_text('SEO_GAP_CACHE') not in {None, '', '0'}
                 else setting_default('SEO_GAP_CACHE'))


def cache_key(task, skill):
    from seo_agents.external_service_clients.openrouter_llm.model_tier_selection import model_for_tier
    payload = json.dumps([GAP_CODE_VERSION, task['task'], task['packet'], task.get('scope'), skill,
                          model_for_tier('small'), model_for_tier('haiku'), model_for_tier('mid')],
                         sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


def solve(task, family=None, *, model_factory=None, auth_failure_latch=None):
    """Validated answer for one task; resolved answers are cached by packet + repo/snapshot + code version.
    auth_failure_latch: the fail-fast switch (default: PROCESS_PROVIDER_AUTH_FAILURE_LATCH)."""
    if auth_failure_latch is None:
        auth_failure_latch = PROCESS_PROVIDER_AUTH_FAILURE_LATCH
    if auth_failure_latch.is_tripped():
        return {'status': 'failed', 'answer': None, 'tier': None, 'attempts': 0,
                'errors': ['auth: ' + str(auth_failure_latch.reason or 'provider rejected credentials')[:200]]}
    skill, _ = load_gap_task_skill(TASK_SKILL[task['task']], family)
    use_cache = model_factory is None and setting_text('SEO_GAP_CACHE') != '0'
    path = GAP_CACHE / (cache_key(task, skill) + '.json') if use_cache else None
    if path is not None and path.exists():
        try:
            cached = json.loads(path.read_text())
            return {**cached, 'cached': True}
        except ValueError:
            pass
    result = solve_uncached(task, family, model_factory=model_factory, auth_failure_latch=auth_failure_latch)
    if path is not None and result['status'] == 'resolved':
        try:
            GAP_CACHE.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(result))
        except OSError:
            pass
    return result


def _provider_failure(error, errors, tier, attempt, auth_failure_latch):
    from seo_agents.external_service_clients.openrouter_llm.model_call_retry import AuthError, TransportError, classify_error
    kind = 'auth' if isinstance(error, AuthError) else 'transport' if isinstance(error, TransportError) else classify_error(error)
    if kind is None:
        return None
    message = labelled_error(kind, error, 200)
    errors.append(message)
    if kind == 'auth':
        auth_failure_latch.trip(str(error)[:200])
        log('gap workers: provider auth/credit failure; skipping remaining model calls: ' + str(error)[:160])
    return {'status': 'failed', 'answer': None, 'tier': tier, 'attempts': attempt, 'errors': errors, 'failure': kind}


def record_rejected_gap_answer(task, tier, attempt, feedback):
    """Add a 'validation_rejected' point to the agent run log: the validator refused this answer (a no-op when no
    run is being logged)."""
    skill = TASK_SKILL[task['task']]
    get_agent_run_logger().point(PointKind.VALIDATION_REJECTED, 'gap_worker:' + skill, message=feedback,
                                 attributes={'writer': 'gap_worker', 'skill': skill, 'attempt': attempt, 'tier': tier,
                                             'feedback': feedback})


def solve_uncached(task, family=None, *, model_factory=None, auth_failure_latch=None):
    """Validation ladder (default small -> small+feedback -> mid). Provider failures stop the task (an auth / credit
    failure also trips auth_failure_latch, default PROCESS_PROVIDER_AUTH_FAILURE_LATCH)."""
    if auth_failure_latch is None:
        auth_failure_latch = PROCESS_PROVIDER_AUTH_FAILURE_LATCH
    from seo_agents.external_service_clients.openrouter_llm.model_tier_selection import ladder_for_skill
    factory = model_factory or create_gap_worker_chat_model
    skill, meta = load_gap_task_skill(TASK_SKILL[task['task']], family)
    tiers = ladder_for_skill(meta)
    votes = int(meta.get('votes', '1'))
    schema = GAP_ANSWER_SCHEMAS.get(task['task'])
    errors = []
    if votes > 1:
        answers = []
        for index in range(votes):
            if index == 2 and len(answers) == 2 and all(answers[0].get(k) == answers[1].get(k) for k in ENUM_KEYS if k in answers[0]):
                break  # two agreeing votes: a third cannot change the majority
            try:
                model = create_chat_model_for_tier(factory, tiers[0], 0.5 if index else 0, task['task'], False)
                answers.append(validate_gap_answer(task, ask_model_for_answer(model, skill, task['packet'], schema=schema, name=task['task'])))
            except Exception as error:  # noqa: BLE001 - each vote is independent; failures are counted
                failure = _provider_failure(error, errors, tiers[0], index + 1, auth_failure_latch)
                if failure is not None:
                    return failure
                errors.append(describe_error(error, 160))
                record_rejected_gap_answer(task, tiers[0], index + 1, errors[-1])
        if answers:
            merged, agreement = majority_vote_per_enum_field(answers)
            return attach_suggested_instances(task, {'status': 'resolved', 'answer': merged, 'tier': tiers[0], 'votes': len(answers),
                                 'agreement': agreement, 'errors': errors})
        tiers = tiers[-1:]
    feedback = None
    for attempt, tier in enumerate(tiers, 1):
        try:
            model = create_chat_model_for_tier(factory, tier, 0, task['task'], attempt > 1 and tier != tiers[0])
            answer = validate_gap_answer(task, ask_model_for_answer(model, skill, task['packet'], feedback, schema=schema, name=task['task']))
            return attach_suggested_instances(task, {'status': 'resolved', 'answer': answer, 'tier': tier, 'attempts': attempt, 'errors': errors})
        except Exception as error:  # noqa: BLE001 - invalid answers are retried with the validator error, never applied
            failure = _provider_failure(error, errors, tier, attempt, auth_failure_latch)
            if failure is not None:
                return failure
            feedback = describe_error(error, 200)
            errors.append(feedback)
            record_rejected_gap_answer(task, tier, attempt, feedback)
    return {'status': 'unresolved', 'answer': None, 'tier': tiers[-1], 'attempts': len(tiers), 'errors': errors}


def attach_suggested_instances(task, result):
    """Attach derived outputs (instances_suggested) so the orchestrator can feed them back to the manifest."""
    if task['task'] == 'enumerate_instances' and result['answer'].get('group') not in {None, 'none'}:
        group = next((g for g in task.get('_groups') or [] if g['id'] == result['answer']['group']), None)
        if group:
            result['instances_suggested'] = suggested_urls(task['packet']['route'], group)
    return result


def suggested_urls(route, group):
    """Concrete URLs for a route pattern from an enumerated group's values (first 500)."""
    return [substitute(route, str(v)) for v in group['values'][:500]]


def majority_vote_per_enum_field(answers, enum_keys=None):
    """Majority per ENUM field; agreement = mean fraction of votes agreeing on each enum field.
    Free-text fields come from the first vote that matches the majority enums."""
    keys = [k for k in answers[0] if k in (enum_keys or ENUM_KEYS)]
    merged, agreement = {}, []
    for key in keys:
        value, count = Counter(json.dumps(a.get(key), sort_keys=True) for a in answers).most_common(1)[0]
        merged[key] = json.loads(value)
        agreement.append(count / len(answers))
    representative = max(answers, key=lambda a: sum(a.get(k) == merged[k] for k in keys))
    for key, value in representative.items():
        merged.setdefault(key, value)
    return merged, round(sum(agreement) / len(agreement), 2) if agreement else 1.0
