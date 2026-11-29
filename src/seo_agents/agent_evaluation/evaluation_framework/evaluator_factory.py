"""EvaluatorFactory: build every evaluator of a run, in the order they run (Factory pattern).

The three evaluator packages each expose a tuple of classes; this factory is the only place that knows all three:

    1. trajectory_evaluators.TRAJECTORY_EVALUATOR_CLASSES          deterministic, read the run LOG
    2. report_output_evaluators.REPORT_OUTPUT_EVALUATOR_CLASSES    deterministic, read the REPORTS
    3. llm_judge_evaluators.LLM_JUDGE_EVALUATOR_CLASSES            a model grades evidence against a rubric

Cheap and exact first, the model last: when a deterministic evaluator already shows the run crashed, that is known
before a cent is spent on the judge.

How each class is built:
    deterministic   cls(settings=settings)
    LLM judge       cls(judge=judge, settings=settings); all of them share ONE LlmJudge, created only when a judge
                    evaluator is really going to be built and none was passed in

With SEO_EVAL_LLM_JUDGE=0 the judge evaluators are STILL created: each one reports itself `skipped` with the reason,
so the report always shows what did not run and why (an evaluator that silently disappears looks like a pass).

SEO_EVAL_ONLY (settings.only_evaluators) keeps only the named evaluators; unknown_requested_names() returns the names
that match no evaluator, so the caller can say so instead of quietly running nothing.

Two evaluators with the same name are refused (DuplicateEvaluatorNameError): the name is the key of the result in
the report and the name of the Langfuse score, so the second would overwrite the first.

    EvaluatorFactory(settings).create_all_in_run_order()   -> [evaluator, ...]
    EvaluatorFactory(settings).describe_all()              -> [{'name', 'category', 'stage', 'method', 'description'}]
"""

from collections import Counter

from seo_agents.agent_evaluation.evaluation_settings import EvaluationSettings
from seo_agents.agent_evaluation.llm_judge_evaluators import LLM_JUDGE_EVALUATOR_CLASSES
from seo_agents.agent_evaluation.report_output_evaluators import REPORT_OUTPUT_EVALUATOR_CLASSES
from seo_agents.agent_evaluation.trajectory_evaluators import TRAJECTORY_EVALUATOR_CLASSES


class DuplicateEvaluatorNameError(ValueError):
    """Two evaluator classes share one `name` (or a class has no name at all)."""


class EvaluatorFactory:
    """Creates the evaluators. The class tuples can be replaced (tests, or evaluating another agent with the same
    framework); by default they are the three tuples of this package."""

    def __init__(self, settings=None, judge=None, *, trajectory_evaluator_classes=None,
                 report_output_evaluator_classes=None, llm_judge_evaluator_classes=None):
        self.settings = settings or EvaluationSettings.from_environment()
        self.judge = judge
        self.deterministic_evaluator_classes = (
            tuple(TRAJECTORY_EVALUATOR_CLASSES if trajectory_evaluator_classes is None else trajectory_evaluator_classes)
            + tuple(REPORT_OUTPUT_EVALUATOR_CLASSES if report_output_evaluator_classes is None
                    else report_output_evaluator_classes))
        self.llm_judge_evaluator_classes = tuple(
            LLM_JUDGE_EVALUATOR_CLASSES if llm_judge_evaluator_classes is None else llm_judge_evaluator_classes)

    # ------------------------------------------------------------------ the evaluator classes
    def all_evaluator_classes_in_run_order(self):
        """Every evaluator class (before the SEO_EVAL_ONLY filter); raises when two share a name."""
        classes = list(self.deterministic_evaluator_classes + self.llm_judge_evaluator_classes)
        nameless = [cls.__name__ for cls in classes if not cls.name]
        if nameless:
            raise DuplicateEvaluatorNameError('evaluator class without a name: ' + ', '.join(nameless)
                                              + ' (set the class attribute `name`)')
        times_used = Counter(cls.name for cls in classes)
        duplicates = {name: [cls.__name__ for cls in classes if cls.name == name]
                      for name, count in times_used.items() if count > 1}
        if duplicates:
            raise DuplicateEvaluatorNameError(
                'evaluator names must be unique (a name is the report key and the Langfuse score name): '
                + '; '.join(name + ' is used by ' + ', '.join(users) for name, users in duplicates.items()))
        return classes

    def selected_evaluator_classes(self):
        """The classes that will run: all of them, or only the ones named in settings.only_evaluators."""
        classes = self.all_evaluator_classes_in_run_order()
        wanted = set(self.settings.only_evaluators)
        return [cls for cls in classes if cls.name in wanted] if wanted else classes

    def unknown_requested_names(self):
        """Names in settings.only_evaluators that are not the name of any evaluator, in the order they were given."""
        known = {cls.name for cls in self.all_evaluator_classes_in_run_order()}
        return [name for name in self.settings.only_evaluators if name not in known]

    # ------------------------------------------------------------------ building the evaluators
    def create_all_in_run_order(self):
        """One instance of every selected evaluator: trajectory, then report output, then LLM judge."""
        evaluators = []
        for evaluator_class in self.selected_evaluator_classes():
            if evaluator_class in self.llm_judge_evaluator_classes:
                evaluators.append(evaluator_class(judge=self.shared_judge(), settings=self.settings))
            else:
                evaluators.append(evaluator_class(settings=self.settings))
        return evaluators

    def shared_judge(self):
        """The LlmJudge every judge evaluator uses; built on first use, so a run without judge evaluators (or with
        an injected judge) never touches the model client."""
        if self.judge is None:
            from seo_agents.agent_evaluation.llm_judge.llm_judge import LlmJudge
            self.judge = LlmJudge(settings=self.settings)
        return self.judge

    # ------------------------------------------------------------------ describing them (command line --list)
    def describe_all(self):
        """What every evaluator is, read from the class attributes (nothing is instantiated, no judge is needed)."""
        return [{'name': cls.name, 'category': cls.category, 'stage': cls.stage, 'method': cls.method,
                 'description': cls.description} for cls in self.all_evaluator_classes_in_run_order()]
