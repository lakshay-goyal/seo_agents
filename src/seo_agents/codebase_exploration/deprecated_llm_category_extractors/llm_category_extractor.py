"""One fresh agent and domain skill per on-page exploration category.

Harness design (see docs/seo-agents-analysis.html §8):
- prompt order is cache-friendly: static role → common contract → category skill/schema →
  allowed methods; the per-run manifest and budgets go in the user message;
- the script is built in a virtual file (`write_file` / `edit_file`) and checked with
  `test_script` during discovery, so a draft is tested before an attempt is spent;
- each repair attempt starts a FRESH, compact conversation (task, current draft, exact
  validator errors, pinned evidence) with its own small tool budget, instead of resending
  the whole transcript with no tools.
"""

from dataclasses import dataclass
import hashlib
import json
import time

from langchain.agents import create_agent
from langchain.agents.middleware import wrap_model_call
from langchain.agents.structured_output import ToolStrategy
from langchain_core.messages import AIMessage

from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.repository_snapshot import snapshot_repository
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.source_context import build_source_context
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.prior_report_handoff import handoff_summary
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.cross_report_references import validate_content_references
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.sandboxed_script.script_policy import ALLOWED_METHOD_NAMES, entry_arity, validate_script
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.langchain_repository_tools.repository_summary import repository_summary
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.langchain_repository_tools.repository_toolset import RepositoryToolset
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.category_report_verification import validate_observations, verify_and_extract
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.sandboxed_script.compact_element_index_payload import compact_index
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.sandboxed_script.extraction_script_sandbox_runner import execute_script
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.report_contracts import PAGE_FIELDS
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.legacy_report_file_names import REPORT_FILES
from seo_agents.external_service_clients.openrouter_llm.chat_model_factory import get_chat_model
from seo_agents.shared.config.llm_model_settings import agent_model
from seo_agents.shared.config.prompts import LEGACY_EXTRACTOR_PROMPTS_DIR
from seo_agents.shared.config.agent_tool_registry import LEGACY_EXTRACTOR_TOOLS
from seo_agents.shared.config.prompts.system_prompts import (legacy_extractor_common_contract, legacy_extractor_missing_plan_error,
                                                   legacy_extractor_no_plan_nudge, legacy_extractor_repair_brief,
                                                   legacy_extractor_system_prompt, legacy_extractor_task)
from seo_agents.shared.workflow_support.step_logger import log, progress
from seo_agents.shared.precondition_verifiers.environment_verifier import EnvironmentVerifier
from seo_agents.shared.precondition_verifiers.input_verifier import InputVerifier

SKILLS = LEGACY_EXTRACTOR_PROMPTS_DIR
DRAFT = 'extractor.py'


@dataclass
class ExtractionPlan:
    """Final answer. `source` may be empty: the draft extractor.py written with write_file/edit_file is then used."""

    framework: str
    notes: str
    source: str = ''


class ExtractionFailed(RuntimeError):
    """Retain the rejected program and repair history for the partial checkpoint."""
    def __init__(self, category, run):
        self.category, self.run = category, run
        super().__init__(category + ' extraction failed verification after 3 attempts: ' + run['previous_errors'][-1])


def system_prompt(category):
    """Static per category, so provider prefix caching applies across runs and repairs."""
    skill = (SKILLS / category / 'SKILL.md').read_text()
    common = (SKILLS / 'contract-common.md').read_text()
    common = legacy_extractor_common_contract(common, ALLOWED_METHOD_NAMES)
    prompt = legacy_extractor_system_prompt(category, common, skill, PAGE_FIELDS[category])
    return prompt, skill, common


def route_mismatch(report, routes):
    actual = {(p['url'], p['template']) for p in report['pages']}
    expected = {(p['url'], p['template']) for p in routes}
    if actual == expected:
        return None
    return ('Report routes must match the verified_route_catalog from list_routes; missing pairs: ' +
            json.dumps(sorted(expected - actual)[:6]) + '; unexpected pairs: ' + json.dumps(sorted(actual - expected)[:6]) +
            '. Iterate the `routes` argument instead of rediscovering pages; keep extra route candidates in '
            'extraction limitations, not the page catalog.')

NO_LLM_MESSAGE = 'Agent exploration requires a model; unset SEO_NO_LLM or explicitly use SEO_EXPLORATION_MODE=static'


def run_exploration_agent(category, repo_path=None, *, snapshot=None, routes=None, context=None, element_index=None,
                          route_candidates=None, model=None, agent_factory=None, max_discovery_rounds=None,
                          repair_rounds=None, handoff=None):
    """Run one category's agent: discovery, then up to three generate/verify attempts of its extractor script.

    The entry point (tests patch it by this name); ExplorationAttemptLoop holds the steps. Raises ExtractionFailed
    after three rejected attempts."""
    loop = ExplorationAttemptLoop(category, repo_path, snapshot=snapshot, routes=routes, context=context,
                                  element_index=element_index, route_candidates=route_candidates, model=model,
                                  agent_factory=agent_factory, max_discovery_rounds=max_discovery_rounds,
                                  repair_rounds=repair_rounds, handoff=handoff)
    return loop.run()


class ExplorationAttemptLoop:
    """One category's exploration run, step by step.

    Steps: check inputs and budgets -> capture snapshot / context (constructor) -> build_agent (tools, model-call
    budget middleware) and the run manifest -> run_attempt per attempt: invoke, account tokens, take the
    ExtractionPlan, verify and extract (ExtractionScriptChecker); handle_missing_plan continues the conversation,
    handle_rejection briefs a fresh repair conversation. run() returns the first verified report or raises
    ExtractionFailed after MAX_ATTEMPTS.

    Collaborators are constructor parameters (Dependency Inversion), each defaulting to today's class:
    environment_verifier (EnvironmentVerifier()), input_verifier (InputVerifier()), script_checker_factory
    (ExtractionScriptChecker, called with the checker arguments) and toolset_factory (RepositoryToolset, called
    with the snapshot and tool options)."""

    MAX_ATTEMPTS = 3

    def __init__(self, category, repo_path=None, *, snapshot=None, routes=None, context=None, element_index=None,
                 route_candidates=None, model=None, agent_factory=None, max_discovery_rounds=None,
                 repair_rounds=None, handoff=None, environment_verifier=None, input_verifier=None,
                 script_checker_factory=None, toolset_factory=None):
        environment = environment_verifier or EnvironmentVerifier()
        input_verifier = input_verifier or InputVerifier()
        self.toolset_factory = toolset_factory or RepositoryToolset
        input_verifier.verify_choice(category, REPORT_FILES, 'Unknown exploration category: ' + category, error=ValueError)
        environment.forbid_flag('SEO_NO_LLM', NO_LLM_MESSAGE, error=RuntimeError)
        self.max_discovery_rounds = environment.bounded_int('SEO_MAX_DISCOVERY_ROUNDS', max_discovery_rounds, 12, 1, 100)
        self.repair_rounds = environment.bounded_int('SEO_REPAIR_ROUNDS', repair_rounds, 4, 0, 50)
        self.max_tool_calls = environment.bounded_int('SEO_MAX_TOOL_CALLS', None, 60, 1, 1000)
        self.snapshot = snapshot if snapshot is not None else snapshot_repository(repo_path)
        input_verifier.verify_source_captured(self.snapshot)
        self.context = context if context is not None else build_source_context(self.snapshot)
        self.category, self.routes, self.route_candidates, self.element_index = category, routes, route_candidates, element_index
        self.model, self.agent_factory = model, agent_factory
        self.handoff = handoff or {}
        self.prompt, self.skill, self.common = system_prompt(category)
        self.script_routes = routes if routes is not None else list(route_candidates or [])
        self.inspected = set()
        self.draft = {DRAFT: ''}
        self.metrics = {'max_discovery_rounds': self.max_discovery_rounds, 'repair_rounds_per_attempt': self.repair_rounds,
                        'max_tool_calls_per_attempt': self.max_tool_calls, 'discovery_model_calls': 0, 'repair_model_calls': 0,
                        'finalization_model_calls': 0, 'discovery_budget_reached': False, 'tool_budget_reached': False}
        self.checker = (script_checker_factory or ExtractionScriptChecker)(category, self.snapshot, routes, self.script_routes,
                                                                          self.handoff, element_index, self.metrics)
        self.phase = {'attempt': 1, 'rounds': 0, 'limit': self.max_discovery_rounds, 'tool_start': 0}
        self.agent = None
        self.messages = []
        self.errors, self.seen_messages, self.rejected = [], set(), {}
        self.last_plan, self.last_source = None, None
        self.begun = None

    def run(self):
        """Build the agent, then attempt up to MAX_ATTEMPTS times; the first verified attempt's result wins."""
        self.build_agent()
        manifest = run_manifest(self.category, self.snapshot, self.context, self.routes, self.route_candidates, self.handoff)
        task = legacy_extractor_task(self.max_discovery_rounds, self.max_tool_calls, self.repair_rounds)
        self.messages = [{'role': 'user', 'content': task + json.dumps(manifest)}]
        self.metrics.update(model_calls=0, input_tokens=None, output_tokens=None, token_usage_available=False,
                            peak_recorded_conversation_bytes=0, per_call_tokens=[])
        self.begun = time.perf_counter()
        for attempt in range(1, self.MAX_ATTEMPTS + 1):
            result = self.run_attempt(attempt)
            if result is not None:
                return result
        self.metrics['wall_seconds'] = round(time.perf_counter() - self.begun, 4)
        raise self.extraction_failure()

    def build_agent(self):
        """The LangChain agent: repository tools (with the draft file and test_script) and the model-call budget."""
        category = self.category
        bounded = model_call_budget_middleware(category, self.phase, self.metrics, self.max_tool_calls)
        tools = self.toolset_factory(self.snapshot, self.inspected, context=self.context, routes=self.script_routes,
                                     metrics=self.metrics, on_progress=self.log_tool_progress, handoff=self.handoff,
                                     element_index=self.element_index, draft=self.draft,
                                     tester=self.checker.test_script).as_langchain_tools()
        self.agent = (self.agent_factory or create_agent)(
            model=self.model if self.model is not None else get_chat_model(agent_model('legacy_extractor').tier),
            tools=tools, system_prompt=self.prompt, response_format=ToolStrategy(ExtractionPlan),
            middleware=[bounded], name='explore_' + category,
        )
        return self.agent

    def log_tool_progress(self, name, details):
        log('agent ' + self.category + ': completed ' + name + ' ' + json.dumps(details, ensure_ascii=True))

    def run_attempt(self, attempt):
        """One generate/verify attempt: the run result when verified, else None (the next attempt is prepared)."""
        category, metrics = self.category, self.metrics
        self.phase.update(attempt=attempt, rounds=0, limit=self.max_discovery_rounds if attempt == 1 else self.repair_rounds,
                          tool_start=metrics.get('tool_calls', 0))
        log('agent ' + category + ': generate/verify attempt ' + str(attempt))
        response = self.agent.invoke({'messages': self.messages}, config={'recursion_limit': 2 * (self.phase['limit'] + 4) + 8,
                                                                          'max_concurrency': 1})
        response_messages = response.get('messages') or []
        record_model_call_usage(category, attempt, response_messages, self.seen_messages, metrics)
        conversation = [m.model_dump() if hasattr(m, 'model_dump') else m for m in response_messages or self.messages]
        metrics['peak_recorded_conversation_bytes'] = max(metrics['peak_recorded_conversation_bytes'],
            len(self.prompt.encode()) + len(json.dumps(conversation, default=str, ensure_ascii=False).encode()))
        plan = response.get('structured_response')
        if not isinstance(plan, ExtractionPlan):
            self.handle_missing_plan(attempt, plan, response_messages)
            return None
        self.last_plan = plan
        source = plan.source or self.draft[DRAFT]
        self.last_source = source or None
        try:
            report = self.verify_and_extract(source)
        except (ValueError, SyntaxError, TypeError, KeyError, RecursionError) as error:
            self.handle_rejection(attempt, error, source)
            return None
        return self.verified_result(attempt, plan, source, report)

    def handle_missing_plan(self, attempt, plan, response_messages):
        """No ExtractionPlan: no program to repair, so continue the same conversation (gathered evidence is kept)."""
        diagnostic = missing_plan_diagnostic(plan, response_messages)
        self.metrics['last_response_diagnostic'] = diagnostic
        self.errors.append(legacy_extractor_missing_plan_error(diagnostic))
        log('agent ' + self.category + ': response rejected attempt ' + str(attempt) + ': ' + self.errors[-1])
        self.messages = list(response_messages or self.messages)
        self.messages.append({'role': 'user', 'content': legacy_extractor_no_plan_nudge(self.errors[-1])})

    def verify_and_extract(self, source):
        """Reject a script submitted before any source was read, an empty one or an unchanged rejected one; else verify."""
        if not self.inspected:
            raise ValueError('Read relevant repository source with read (or read_source) before submitting a script')
        if not source:
            raise ValueError('ExtractionPlan had no source and extractor.py is empty; write_file extractor.py first')
        if source in self.rejected:
            raise ValueError('Unchanged rejected script; change the code producing the invalid observations. ' + self.rejected[source])
        with progress('agent ' + self.category + ': verify and extract'):
            return self.checker.verify_and_extract(source)

    def handle_rejection(self, attempt, error, source):
        """A rejected script: remember why, keep it as the draft, and brief a FRESH compact repair conversation."""
        errors = self.errors
        errors.append(rejection_detail(error, source)[:2000])
        if self.inspected and source:
            self.rejected.setdefault(source, errors[-1])
        log('agent ' + self.category + ': verification rejected attempt ' + str(attempt) + ': ' + json.dumps(errors[-1]))
        self.draft[DRAFT] = source
        self.messages = [{'role': 'user', 'content': legacy_extractor_repair_brief(self.category, errors[-1], source, self.inspected,
                                                                                   self.script_routes, self.handoff,
                                                                                   self.repair_rounds)}]

    def verified_result(self, attempt, plan, source, report):
        """{'report', 'run'} for a verified script (the report stamped with its provenance)."""
        metrics = self.metrics
        stamp_extraction_report(report, plan, self.skill, self.common, self.max_discovery_rounds, metrics)
        metrics['wall_seconds'] = round(time.perf_counter() - self.begun, 4)
        return {'report': report, 'run': {'category': self.category, 'framework': plan.framework,
                'notes': plan.notes, 'script': source, 'script_from_draft': not plan.source, 'attempts': attempt,
                'verification': 'passed', 'inspected_files': sorted(self.inspected),
                'metrics': metrics, 'previous_errors': self.errors}}

    def extraction_failure(self):
        """ExtractionFailed carrying the last plan, the last script and every attempt's error."""
        last_plan = self.last_plan
        return ExtractionFailed(self.category, {'category': self.category, 'framework': last_plan.framework if last_plan else None,
            'notes': last_plan.notes if last_plan else None, 'script': self.last_source,
            'attempts': 3, 'verification': 'failed',
            'inspected_files': sorted(self.inspected), 'metrics': self.metrics, 'previous_errors': self.errors})


class ExtractionScriptChecker:
    """Runs and checks one category's extractor script: the bounded test_script REPL and the final verify_and_extract.

    The element index (and its compact form) is built on first need and shared by both; a script that takes four
    arguments receives the compact index. check() adds the route-catalog and content cross-reference rules."""

    def __init__(self, category, snapshot, routes, script_routes, handoff, element_index, metrics):
        self.category, self.snapshot, self.routes, self.script_routes = category, snapshot, routes, script_routes
        self.handoff, self.metrics = handoff, metrics
        self.element_index = element_index   # built on first need
        self.compact = None                  # compact_index(element_index), built on first need

    def index(self):
        if self.element_index is None:
            from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.element_index_builder import build_element_index
            self.element_index = build_element_index(self.snapshot)
        return self.element_index

    def compact_index(self):
        if self.compact is None:
            self.compact = compact_index(self.index())
        return self.compact

    @staticmethod
    def uses_index(source):
        """True when the script's entry function takes the index (four arguments)."""
        try:
            return entry_arity(validate_script(source)) == 4
        except (ValueError, SyntaxError, StopIteration):
            return False

    def check(self, report):
        """Report pages must match the verified route catalog; content references must resolve in prior reports."""
        if self.routes is not None:
            problem = route_mismatch(report, self.routes)
            if problem:
                raise ValueError(problem)
        if self.category == 'content':
            validate_content_references(report, {key: entry['report'] for key, entry in self.handoff.items()})

    def test_script(self, source):
        """One bounded trial run for the draft REPL; never consumes an attempt."""
        metrics, category = self.metrics, self.category
        try:
            index_arg = self.compact_index() if self.uses_index(source) else None
            report = execute_script(source, self.snapshot, routes=self.script_routes, index=index_arg)
            validate_observations(category, report, self.snapshot, index=self.element_index)
            self.check(report)
        except (ValueError, SyntaxError, TypeError, KeyError, RecursionError) as error:
            metrics['test_script_failures'] = metrics.get('test_script_failures', 0) + 1
            return {'status': 'failed', 'error': str(error)[:2000]}
        metrics['test_script_passes'] = metrics.get('test_script_passes', 0) + 1
        counts = {field: sum(len(p[field]) for p in report['pages'] if isinstance(p.get(field), list))
                  for field in PAGE_FIELDS[category] if field not in {'word_count', 'depth', 'interpretation', 'inheritance_note'}}
        return {'status': 'passed', 'pages': len(report['pages']), 'observations': counts,
                'next': 'Submit ExtractionPlan (source may be empty to use extractor.py).'}

    def verify_and_extract(self, source):
        """The verified report of a submitted script (raises on any rejected observation or catalog mismatch)."""
        report = verify_and_extract(self.category, source, self.snapshot, routes=self.script_routes,
                                    index=self.index() if self.uses_index(source) else self.element_index,
                                    compact=self.compact_index() if self.uses_index(source) else None)
        self.check(report)
        return report


def model_call_budget_middleware(category, phase, metrics, max_tool_calls):
    """Agent middleware: count discovery / repair model rounds against the phase budget (and the tool-call budget);
    past the budget the model is called without tools so it must submit the ExtractionPlan (finalization).

    phase is the live {attempt, rounds, limit, tool_start} dict the attempt loop updates."""
    @wrap_model_call
    def bounded(request, handler):
        repairing = phase['attempt'] > 1
        tools_used = metrics.get('tool_calls', 0) - phase['tool_start']
        if phase['rounds'] < phase['limit'] and tools_used < max_tool_calls:
            phase['rounds'] += 1
            key = 'repair_model_calls' if repairing else 'discovery_model_calls'
            metrics[key] += 1
            label = ('repair ' if repairing else 'discovery ') + str(phase['rounds']) + '/' + str(phase['limit'])
        else:
            if tools_used >= max_tool_calls:
                metrics['tool_budget_reached'] = True
            if not repairing and not metrics['discovery_budget_reached']:
                metrics['discovery_budget_reached'] = True
                log('agent ' + category + ': discovery budget reached; requesting final ExtractionPlan')
            metrics['finalization_model_calls'] += 1
            # The structured-response tool remains available independently.
            request = request.override(tools=[])
            label = 'finalization ' + str(metrics['finalization_model_calls'])
        with progress('agent ' + category + ': model ' + label):
            return handler(request)
    return bounded


def run_manifest(category, snapshot, context, routes, route_candidates, handoff):
    """The per-run manifest in the first user message: repository summary, route counts / candidates, prior work."""
    manifest = repository_summary(snapshot, context)
    manifest['verified_route_count'] = len(routes) if routes is not None else None
    if routes is None and route_candidates:
        manifest['route_candidates'] = {'count': len(route_candidates), 'preview': route_candidates[:40],
            'note': 'Deterministic file-convention/router candidates; verify against source. Your script receives them as `routes`.'}
    manifest['prior_work'] = handoff_summary(handoff)
    if handoff:
        manifest['tools'] += ', query_prior_report, read_prior_report'
        log('agent ' + category + ': relevant prior context available from ' + ', '.join(handoff))
    return manifest


def record_model_call_usage(category, attempt, response_messages, seen_messages, metrics):
    """Count each new AI message once and add its token usage to metrics (logged per call)."""
    for message in response_messages:
        if not isinstance(message, AIMessage):
            continue
        identifier = message.id or id(message)
        if identifier in seen_messages:
            continue
        seen_messages.add(identifier)
        metrics['model_calls'] += 1
        usage = message.usage_metadata or {}
        for key in ('input_tokens', 'output_tokens'):
            if key in usage:
                metrics[key] = (metrics[key] or 0) + usage[key]
                metrics['token_usage_available'] = True
        if usage:
            call = {'attempt': attempt, 'input_tokens': usage.get('input_tokens'), 'output_tokens': usage.get('output_tokens'),
                    'cached_input_tokens': (usage.get('input_token_details') or {}).get('cache_read')}
            metrics['per_call_tokens'].append(call)
            log('agent ' + category + ': model call ' + str(metrics['model_calls']) + ' tokens ' + json.dumps(call))


def missing_plan_diagnostic(plan, response_messages):
    """Why a response carried no ExtractionPlan: response type, finish reason, invalid tool calls, token counts."""
    final_message = next((m for m in reversed(response_messages) if isinstance(m, AIMessage)), None)
    return {'structured_response_type': type(plan).__name__,
        'finish_reason': (final_message.response_metadata or {}).get('finish_reason') if final_message else None,
        'invalid_tool_calls': len(final_message.invalid_tool_calls) if final_message else 0,
        'output_tokens': (final_message.usage_metadata or {}).get('output_tokens') if final_message else None,
        'reasoning_tokens': (final_message.usage_metadata or {}).get('output_token_details', {}).get('reasoning') if final_message else None}


def rejection_detail(error, source):
    """The error text for the repair brief; a SyntaxError adds the generated source lines around it."""
    detail = str(error)
    if isinstance(error, SyntaxError) and error.lineno:
        lines = source.splitlines()
        detail += '\nGenerated-source context: ' + json.dumps([
            {'line': index + 1, 'code': lines[index][:200]}
            for index in range(max(0, error.lineno - 2), min(len(lines), error.lineno + 1))])
    return detail


def stamp_extraction_report(report, plan, skill, common, max_discovery_rounds, metrics):
    """Record framework, skill hash and discovery budget on the verified report (+ a limitation when the budget ran out)."""
    report['extraction'].update(framework=plan.framework,
                                skill_sha256=hashlib.sha256((skill + common).encode()).hexdigest(),
                                discovery_budget={'max_model_rounds': max_discovery_rounds,
                                                  'reached': metrics['discovery_budget_reached']})
    if metrics['discovery_budget_reached']:
        for page in report['pages']:
            page['coverage']['limitations'].append('Model discovery budget reached; remaining semantic investigation is unresolved. The extractor still receives the full captured snapshot.')


class LlmCategoryExtractor:
    """Agent (LLM, legacy): writes and verifies a repository-specific extractor script for one SEO category.

    category        one of urls, page_structure, internal_links, media, content, metadata, eeat
    model_settings  shared/config/llm_model_settings.py AGENT_MODELS['legacy_extractor']
    tools           shared/config/agent_tool_registry.py LEGACY_EXTRACTOR_TOOLS (LangChain tools, in prompt order)
    prompt          shared/config/prompts/legacy_extractors/<category>/SKILL.md + contract-common.md
    """

    def __init__(self, category):
        self.category = category

    @property
    def model_settings(self):
        return agent_model('legacy_extractor')

    @property
    def tools(self):
        return LEGACY_EXTRACTOR_TOOLS

    def system_prompt(self):
        return system_prompt(self.category)[0]

    def run(self, **options):
        """{'report': ..., 'run': ...}; raises ExtractionFailed after three rejected attempts.

        Options are those of `run_exploration_agent` (repo_path, snapshot, routes, context, element_index, ...)."""
        return run_exploration_agent(self.category, **options)
