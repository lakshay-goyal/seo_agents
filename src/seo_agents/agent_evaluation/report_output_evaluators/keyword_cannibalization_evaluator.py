"""KeywordCannibalizationEvaluator: does any keyword target two pages of the same site?

When two pages target the same search, they compete with each other and search engines pick one at random
(keyword cannibalization). The keyword stage resolves this while it maps keywords to pages
(keyword_page_assignment/cannibalization_resolver.py and primary_keyword_selector.py): the weaker page loses the
keyword, and the move is recorded in keywords/pages/<id>.json `cannibalization[]`. So in a correct keyword_map.json:

    no two pages share a primary keyword                         (compared lowercase, single-spaced)
    no keyword appears in the plans of two pages, in any slot    (identical keywords are the same intent by definition)
    a keyword recorded as moved away from a page is really gone from that page's plan   (the report says "resolved":
                                                                                         this checks it is)

One item is counted per page plan and per recorded move; the score is the share that hold. Pages WITHOUT a primary
keyword are listed as information: that is missing output, not cannibalization, and keyword_report_integrity fails
when no page at all has one.

Skipped when keyword_map.json is unusable: keyword_report_integrity reports that.
"""

from seo_agents.agent_evaluation.report_output_evaluators.base_report_output_evaluator import ReportOutputEvaluator
from seo_agents.agent_evaluation.report_output_evaluators.report_content_readers import keyword_plans
from seo_agents.agent_evaluation.report_output_evaluators.report_evaluator_helpers import (CheckTally, as_dict, as_list,
                                                                                           counted, normalised_keyword,
                                                                                           read_json_object, text_of)
from seo_agents.agent_evaluation.report_output_evaluators.report_file_locations import (KEYWORD_MAP,
                                                                                        KEYWORD_PAGE_AUDITS_GLOB,
                                                                                        KEYWORD_PLAN_SLOTS,
                                                                                        KEYWORDS_FOLDER, STEP_KEYWORDS)

RESOLVE_SUGGESTION = ('Two pages target the same search. Keep the keyword on the page that serves the intent best and '
                      'give the other page a different, more specific keyword; check why CannibalizationResolver / '
                      'PrimaryKeywordSelector let the duplicate through (was keyword_map.json edited or merged by hand?).')


class KeywordCannibalizationEvaluator(ReportOutputEvaluator):
    name = 'keyword_cannibalization'
    stage = STEP_KEYWORDS
    pipeline_step = STEP_KEYWORDS
    output_folder = KEYWORDS_FOLDER
    how_to_fix = RESOLVE_SUGGESTION
    description = ('No keyword targets two pages: primary keywords are unique across the site, no keyword is in two '
                   'page plans, and every recorded cannibalization move really removed the keyword from the losing page.')

    def not_applicable_reason(self, run):
        reason = super().not_applicable_reason(run)
        if reason:
            return reason
        plans, problem = keyword_plans(run)
        if problem or not plans:
            return 'no page plans to compare in ' + KEYWORD_MAP + ' (keyword_report_integrity reports it)'
        return None

    def evaluate(self, run):
        tally = CheckTally()
        plans = keyword_plans(run)[0]
        keywords_by_page = {page_id: self.plan_keywords(plan) for page_id, plan in plans.items()}
        primary_by_page = {page_id: normalised_keyword(plan.get('primary')) for page_id, plan in plans.items()}
        for page_id, plan in plans.items():
            self.check_page_shares_no_keyword(tally, page_id, plan, primary_by_page, keywords_by_page)
        moves = self.check_recorded_moves_are_resolved(run, tally, keywords_by_page)
        without_primary = sorted(page_id for page_id, primary in primary_by_page.items() if not primary)
        if without_primary:
            tally.note(counted(len(without_primary), 'page') + ' without a primary keyword: ' + ', '.join(without_primary[:10]),
                       evidence={'file': KEYWORD_MAP, 'pages': without_primary[:25]},
                       suggestion='Pages without a primary keyword get model-guessed keywords in the on-page stage; see '
                                  'keywords/pages/<id>.json (`loop`, `records`) for why none was accepted.')
        details = {'page_plans': len(plans), 'pages_without_primary': without_primary, 'recorded_moves': moves}
        return self.verdict(
            tally, details=details,
            passed_summary=('no keyword targets two pages (' + counted(len(plans), 'page plan') + ', '
                            + counted(moves, 'resolved move') + ' recorded)'),
            failed_summary=counted(tally.failed, 'cannibalization problem') + ' over ' + counted(len(plans), 'page plan'))

    @staticmethod
    def plan_keywords(plan):
        """Every keyword of one plan (primary and all slots), normalised."""
        keywords = {normalised_keyword(plan.get('primary'))}
        for slot in KEYWORD_PLAN_SLOTS:
            keywords |= {normalised_keyword(value) for value in as_list(plan.get(slot))}
        return keywords - {''}

    @staticmethod
    def check_page_shares_no_keyword(tally, page_id, plan, primary_by_page, keywords_by_page):
        """One item per page: its primary is nobody else's primary, and none of its keywords is on another page."""
        primary = primary_by_page[page_id]
        same_primary = sorted(other for other, other_primary in primary_by_page.items()
                              if other != page_id and primary and other_primary == primary)
        shared = sorted({keyword for other, keywords in keywords_by_page.items() if other != page_id
                         for keyword in keywords & keywords_by_page[page_id]} - {primary if same_primary else ''})
        problems = []
        if same_primary:
            problems.append('shares its primary keyword "' + primary + '" with ' + ', '.join(same_primary))
        if shared:
            problems.append('shares ' + ', '.join('"' + keyword + '"' for keyword in shared[:5]) + ' with another page')
        tally.check(not problems, 'page ' + page_id + ' (' + text_of(plan.get('url')) + ') ' + '; '.join(problems),
                    evidence={'file': KEYWORD_MAP, 'page': page_id, 'primary': primary, 'pages_with_same_primary': same_primary,
                              'shared_keywords': shared[:10]}, suggestion=RESOLVE_SUGGESTION)

    @staticmethod
    def check_recorded_moves_are_resolved(run, tally, keywords_by_page):
        """One item per recorded move {keyword, page_id (the loser), winner_page_id}: the loser no longer plans the
        keyword. Returns how many moves the audits record (each is written in the loser's and the winner's file)."""
        moves = {}
        for relative_path in run.report_files(KEYWORD_PAGE_AUDITS_GLOB):
            audit = as_dict(read_json_object(run, relative_path)[0])
            for move in as_list(audit.get('cannibalization')):
                move = as_dict(move)
                key = (text_of(move.get('page_id')), normalised_keyword(move.get('keyword')))
                if all(key):
                    moves[key] = text_of(move.get('winner_page_id'))
        for (loser, keyword), winner in moves.items():
            tally.check(keyword not in keywords_by_page.get(loser, set()),
                        'keyword "' + keyword + '" was recorded as moved from page ' + loser + ' to ' + winner
                        + ' but is still in the plan of ' + loser,
                        evidence={'keyword': keyword, 'loser': loser, 'winner': winner}, suggestion=RESOLVE_SUGGESTION)
        return len(moves)
