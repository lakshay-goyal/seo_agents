"""PipelineStepOrderEvaluator: did the steps run one after the other, in the designed order, each exactly once?

The pipeline is a straight line (clone -> install -> explore -> keywords -> onpage -> offpage -> bundle). Three things
break that line and each one is a finding:

    repeated       a step has more than one span (the graph looped, or two runs wrote into one log)
    out of order   a step started although a later step of the pipeline had already started
    overlapping    a step started before the previous one finished (or the previous one never finished)

Steps are compared by their POSITION in the log, not by their timestamps: two events can share a millisecond.
A step name the pipeline does not know is reported as well, because nothing else would notice it.
"""

from collections import Counter

from seo_agents.agent_evaluation.evaluation_domain_models import EvaluationCategory
from seo_agents.agent_evaluation.evaluation_framework.base_evaluator import BaseEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.evaluator_helpers import (AGENT_PIPELINE_STEP_NAMES,
                                                                                 NO_PIPELINE_STEPS_REASON,
                                                                                 agent_pipeline_steps, counted)
from seo_agents.shared.observability.agent_run_event import EVENT_FINISHED


class PipelineStepOrderEvaluator(BaseEvaluator):
    name = 'pipeline_step_order'
    category = EvaluationCategory.TRAJECTORY
    description = 'The pipeline steps started in the designed order, each one once, and never two at the same time.'

    def not_applicable_reason(self, run):
        return None if agent_pipeline_steps(run) else NO_PIPELINE_STEPS_REASON

    def evaluate(self, run):
        steps = agent_pipeline_steps(run)
        findings = (self.repeated_step_findings(steps) + self.unknown_step_findings(steps)
                    + self.out_of_order_findings(steps) + self.overlapping_step_findings(run, steps))
        details = {'steps_in_start_order': [step.name for step in steps], 'violations': len(findings)}
        if not findings:
            return self.passed(counted(len(steps), 'pipeline step') + ' ran one at a time, in the designed order',
                               details=details)
        return self.failed(
            counted(len(findings), 'ordering problem') + ' in ' + counted(len(steps), 'pipeline step') + ': '
            + findings[0].message, score=1.0 - len(findings) / len(steps), findings=findings, details=details,
            suggestions=['The pipeline graph in seo_pipeline/seo_pipeline_orchestrator.py is one straight line of '
                         'edges: check that no edge was added or reordered, and that every run writes to its own '
                         'run folder (two runs in one agent_run_log.jsonl look like repeated steps).'])

    def repeated_step_findings(self, steps):
        times_started = Counter(step.name for step in steps)
        return [self.finding('step ' + name + ' ran ' + str(count) + ' times', evidence={'step': name, 'runs': count})
                for name, count in times_started.items() if count > 1]

    def unknown_step_findings(self, steps):
        unknown = sorted({step.name for step in steps if step.name not in AGENT_PIPELINE_STEP_NAMES})
        return [self.finding('step ' + name + ' is not a step of the pipeline', evidence={'step': name})
                for name in unknown]

    def out_of_order_findings(self, steps):
        """Only the first span of each known step is compared, so a repeated step is not reported a second time."""
        findings, seen, latest = [], set(), None
        for step in steps:
            if step.name in seen or step.name not in AGENT_PIPELINE_STEP_NAMES:
                continue
            seen.add(step.name)
            position = AGENT_PIPELINE_STEP_NAMES.index(step.name)
            if latest is not None and position < AGENT_PIPELINE_STEP_NAMES.index(latest):
                findings.append(self.finding('step ' + step.name + ' started after ' + latest
                                             + ', which comes later in the pipeline',
                                             evidence={'step': step.name, 'started_after': latest}))
            else:
                latest = step.name
        return findings

    def overlapping_step_findings(self, run, steps):
        finished_at_position = {event.span_id: position for position, event in enumerate(run.events)
                                if event.event_type == EVENT_FINISHED}
        findings = []
        for previous, following in zip(steps, steps[1:]):
            previous_end = finished_at_position.get(previous.span_id)
            if previous_end is None or previous_end > following.start_sequence:
                findings.append(self.finding(
                    'step ' + following.name + ' started before step ' + previous.name + ' finished',
                    evidence={'step': following.name, 'previous_step': previous.name,
                              'previous_step_status': previous.status}))
        return findings
