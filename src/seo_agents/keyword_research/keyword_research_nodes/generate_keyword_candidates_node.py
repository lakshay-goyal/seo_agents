"""GenerateKeywordCandidatesNode ('generate'): page loop step 1, ask the generator for keyword candidates that fill
the remaining needs.

The generator receives the accept/reject feedback of earlier iterations: the rejected records (with codes and
reasons) and the accepted records of this page plus every other page so far (SiteAcceptedKeywords).

Two optional generator features, each a named Protocol (keyword_research_protocols.py / keyword_report_metadata_types.py):
  * KeywordGeneratorWithResearchContext: `components.generator_extras()` passes the optional `competitor_evidence` /
    `site_pages` arguments only when the generator lists them in `optional_generate_arguments`, so a plain
    keyword_research_protocols.KeywordGenerator (like the test generators) keeps working without them.
  * ReportsGenerationMetadata: LlmKeywordGenerator keeps the last call's attempts/errors in `last_meta`; an empty
    answer with last_meta['failed'] becomes a page error. A generator without last_meta never adds that error.
"""

from __future__ import annotations

from seo_agents.keyword_research.keyword_domain_models import Decision
from seo_agents.keyword_research.keyword_report_metadata_types import ReportsGenerationMetadata
from seo_agents.keyword_research.keyword_page_assignment.keyword_record_accessors import slot_of
from seo_agents.keyword_research.keyword_research_nodes.page_candidate_pool import admit
from seo_agents.keyword_research.keyword_research_state import needs_for
from seo_agents.shared.errors.error_reporting import describe_error, labelled_error
from seo_agents.shared.workflow_support.step_logger import log


class GenerateKeywordCandidatesNode:
    """Page loop: ask the generator for candidates that fill the remaining needs, with accept/reject feedback."""

    def __init__(self, components, site_accepted_keywords):
        """components: KeywordResearchComponents, gives the (lazily built) generator and generator_extras();
        site_accepted_keywords: the accepts shared by every page loop."""
        self.components = components
        self.site_accepted_keywords = site_accepted_keywords

    def __call__(self, state):
        page, targets, records = state['page'], state['targets'], state.get('records') or []
        iteration = state.get('iteration', 0) + 1
        needs = needs_for(targets, records)
        accepted = self.site_accepted_keywords.site_accepted(page.page_id, [r for r in records if slot_of(r)])
        rejected = [r for r in records if r.verdict is not None and r.verdict.decision == Decision.REJECT]
        seen, errors = set(state.get('seen') or ()), list(state.get('errors') or [])
        competitor_keywords = (state.get('competitor_keywords') or [])[:60]
        evidence = state.get('evidence') or {}
        extra = self.components.generator_extras(
            competitor_evidence={c.keyword: evidence[c.keyword] for c in competitor_keywords if c.keyword in evidence},
            site_pages=state.get('site_pages') or [])
        generator = self.components.generator
        try:
            generated = generator.generate(page, state['business'], needs=needs, competitor_keywords=competitor_keywords,
                                           accepted=accepted, rejected=rejected, iteration=iteration,
                                           limit=targets.candidates_per_iteration, **extra)
            meta = generator.last_meta if isinstance(generator, ReportsGenerationMetadata) else None
            if not generated and isinstance(meta, dict) and meta.get('failed'):
                errors.append(f'generate#{iteration}: generator failed: ' + '; '.join(map(str, meta.get('errors') or []))[:300])
        except Exception as error:  # noqa: BLE001 - a failed generation still lets provider expansions run
            log(f'keyword {page.page_id} generate #{iteration}: {describe_error(error)}')
            errors.append(labelled_error(f'generate#{iteration}', error, 200))
            generated = []
        batch = admit(generated, page.page_id, seen, iteration=iteration)
        return {'iteration': iteration, 'needs': needs, 'batch': batch, 'seen': seen, 'errors': errors}
