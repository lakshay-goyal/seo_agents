"""KeywordDegradedModeEvaluator: did keyword research have the data and the judge it needs?

Keyword research still "succeeds" without credentials, in two weaker modes that the report records itself:

    no data provider   keywords/summary.json `degraded: true`, `providers_available: []` and a DEGRADED banner in
                       `warnings`: search volume, difficulty, SERP and trends are unknown, so every keyword that needs
                       data becomes `review` instead of accepted
    no Jev judge       `jev_mode: 'heuristic-no-jev'`: intent and relevance were not judged, so nothing is accepted
                       on judgment; a person has to decide

Outcome: FAILED, on purpose, although the agent's logic did nothing wrong. keyword_map.json is the input of the
on-page keyword placement, so a degraded keyword report quietly weakens the next stage too, and a run whose
evaluation says "all passed" would be read as "the keywords can be trusted". The summary and the suggestion say
plainly that this is missing configuration, not a bug, and name the credentials. The score is 1.0 minus 0.5 for each
missing capability, so "providers but no judge" (0.5) reads differently from "neither" (0.0).

Provider and model errors the stage recorded per page (`page_errors`, `generator_failures`) are listed as
information; the trajectory evaluators judge failed calls.

When summary.json is missing the evaluator is skipped: keyword_report_integrity reports the missing file.
"""

from seo_agents.agent_evaluation.report_output_evaluators.base_report_output_evaluator import ReportOutputEvaluator
from seo_agents.agent_evaluation.report_output_evaluators.report_evaluator_helpers import (CheckTally, as_dict, as_list,
                                                                                           counted, read_csv_rows,
                                                                                           read_json_object, short_text,
                                                                                           text_of)
from seo_agents.agent_evaluation.report_output_evaluators.report_file_locations import (JEV_HEURISTIC_MODE,
                                                                                        JEV_JUDGE_CREDENTIAL,
                                                                                        KEYWORD_CSV,
                                                                                        KEYWORD_PROVIDER_CREDENTIALS,
                                                                                        KEYWORD_SUMMARY, KEYWORDS_FOLDER,
                                                                                        STEP_KEYWORDS)

PROVIDER_METRIC_COLUMNS = ('search_volume', 'keyword_difficulty')
REVIEW_DECISION = 'review'


class KeywordDegradedModeEvaluator(ReportOutputEvaluator):
    name = 'keyword_degraded_mode'
    stage = STEP_KEYWORDS
    pipeline_step = STEP_KEYWORDS
    output_folder = KEYWORDS_FOLDER
    how_to_fix = ('Configure the missing credentials in .env and rerun keyword research; the agent itself needs no change.')
    description = ('Keyword research ran with a keyword data provider and the Jev judge, not in a degraded mode where '
                   'metrics are unknown and every keyword is left for review.')

    def not_applicable_reason(self, run):
        reason = super().not_applicable_reason(run)
        if reason:
            return reason
        problem = read_json_object(run, KEYWORD_SUMMARY)[1]
        if problem:
            return KEYWORD_SUMMARY + ' is not usable (' + problem + '); keyword_report_integrity reports the keyword files'
        return None

    def evaluate(self, run):
        tally = CheckTally()
        summary = read_json_object(run, KEYWORD_SUMMARY)[0]
        providers = [name for name in as_list(summary.get('providers_available')) if isinstance(name, str)]
        banner = next((text for text in as_list(summary.get('warnings')) if 'DEGRADED' in text_of(text)), None)
        tally.check(bool(providers) and not summary.get('degraded'),
                    'keyword research ran without any keyword data provider: volumes, difficulty, SERP and trends are unknown',
                    evidence={'file': KEYWORD_SUMMARY, 'degraded': summary.get('degraded'), 'providers_available': providers,
                              'banner': short_text(banner, 240) if banner else None},
                    suggestion='Not an agent bug: no keyword data credentials were configured. Set '
                               + KEYWORD_PROVIDER_CREDENTIALS + ' in .env and rerun keyword research.')
        jev_mode = summary.get('jev_mode')
        tally.check(jev_mode != JEV_HEURISTIC_MODE,
                    'keyword research ran without the Jev judge (jev_mode ' + JEV_HEURISTIC_MODE + '): intent and relevance '
                    'were not judged', evidence={'file': KEYWORD_SUMMARY, 'jev_mode': jev_mode},
                    suggestion='Not an agent bug: ' + JEV_JUDGE_CREDENTIAL + ' was not set. Set it in .env so keywords are '
                               'accepted or rejected on judged intent and relevance instead of being left for review.')
        self.note_recorded_errors(tally, summary)
        details = {'providers_available': providers, 'jev_mode': jev_mode, **self.csv_symptoms(run)}
        missing = [label for label, present in (('data provider', bool(providers) and not summary.get('degraded')),
                                                ('Jev judge', jev_mode != JEV_HEURISTIC_MODE)) if not present]
        return self.verdict(
            tally, details=details,
            passed_summary='keyword research ran with data (' + ', '.join(providers) + ') and the Jev judge',
            failed_summary=('keyword research ran degraded (missing configuration, not an agent bug): no '
                            + ' and no '.join(missing)))

    @staticmethod
    def note_recorded_errors(tally, summary):
        page_errors = as_dict(summary.get('page_errors'))
        if page_errors:
            first_page = next(iter(page_errors))
            tally.note(counted(len(page_errors), 'page') + ' recorded provider or model errors during keyword research',
                       evidence={'file': KEYWORD_SUMMARY, 'page': first_page,
                                 'errors': [short_text(error, 160) for error in as_list(page_errors[first_page])[:3]]})
        if summary.get('generator_failures'):
            tally.note('the keyword generator failed ' + short_text(summary.get('generator_failures'), 10) + ' time(s)',
                       evidence={'file': KEYWORD_SUMMARY, 'generator_failures': summary.get('generator_failures')})

    @staticmethod
    def csv_symptoms(run):
        """What the degraded modes look like in the CSV (numbers for `details`; {} when there is no CSV)."""
        rows = read_csv_rows(run, KEYWORD_CSV)[0]
        if not rows:
            return {}
        without_metrics = sum(1 for row in rows if not any(text_of(row.get(column)) for column in PROVIDER_METRIC_COLUMNS))
        in_review = sum(1 for row in rows if row.get('decision') == REVIEW_DECISION)
        return {'keyword_rows': len(rows), 'rows_without_provider_metrics': without_metrics, 'rows_left_for_review': in_review}
