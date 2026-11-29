"""OutreachDraftPreparer: drafts for the best ready-for-outreach opportunities, and checklists for manual tasks.

For each READY_FOR_OUTREACH opportunity, highest priority first, up to SEO_OFFPAGE_MAX_OUTREACH_DRAFTS:
    1. skip the publisher when it opted out or is still in its contact cooldown (the ledger knows)
    2. one draft per publisher domain per run (the best opportunity on that domain wins; the others say why they wait)
    3. find a PUBLIC contact route; none -> the opportunity moves to requires_additional_verification
    4. build the packet; if the ledger already holds a draft built from the same packet, keep it (no new model call)
    5. write with the model (when configured) and validate; on failure fall back to the template writer
Business citations and community distribution get a manual checklist instead of a message.

Nothing is sent here. Every draft has requires_approval=True and enters the ledger as `outreach_prepared`.
"""

from __future__ import annotations

from seo_agents.off_page_seo.off_page_domain_models import ActionCategory, OpportunityType, OutreachDraft
from seo_agents.off_page_seo.outreach_preparation.outreach_draft_validator import OutreachDraftValidator
from seo_agents.off_page_seo.outreach_preparation.outreach_packet_builder import OutreachPacketBuilder
from seo_agents.off_page_seo.outreach_preparation.template_outreach_draft_writer import TemplateOutreachDraftWriter
from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.workflow_support.step_logger import log

MANUAL_TASK_TYPES = {OpportunityType.BUSINESS_CITATION, OpportunityType.COMMUNITY_DISTRIBUTION}


def manual_checklist(opportunity):
    if opportunity.type == OpportunityType.BUSINESS_CITATION:
        steps = ['Search the platform for an existing listing of the business (claim it instead of creating a duplicate).',
                 'Confirm the business is eligible (real location or real product as the platform defines it).',
                 'Use exactly the same name, address and phone number as the website.',
                 'Complete the platform\'s own owner verification yourself; never automate or bypass it.']
    else:
        steps = ['Read the community rules on self-promotion and links.',
                 'Share only where the resource answers a real question; add your own context.',
                 'Expect ugc/nofollow links: measure referral visits, not rankings.',
                 'Do not post the same message in several places.']
    return OutreachDraft(opportunity_id=opportunity.id, channel='manual_task', contact_route=opportunity.prospect_url,
                         subject=None, body='\n'.join(f'{i + 1}. {s}' for i, s in enumerate(steps)),
                         suggested_resource_url=opportunity.match.page_url if opportunity.match else None,
                         suggested_anchor=None, rationale=opportunity.rationale, writer='checklist')


class OutreachDraftPreparer:
    """Tool: prepare(opportunities, profile, context, ledger, settings) -> number of drafts written."""

    def __init__(self, contact_finder, llm_writer=None, template_writer=None, packet_builder=None, validator=None):
        self.contact_finder = contact_finder
        self.llm_writer = llm_writer
        self.template_writer = template_writer or TemplateOutreachDraftWriter()
        self.packet_builder = packet_builder or OutreachPacketBuilder()
        self.validator = validator or OutreachDraftValidator()
        self.failures = []

    def prepare(self, opportunities, profile, context, ledger, settings):
        for opportunity in opportunities:
            if opportunity.type in MANUAL_TASK_TYPES and opportunity.action != ActionCategory.REJECTED:
                opportunity.outreach = manual_checklist(opportunity)
        ready = sorted((o for o in opportunities if o.action == ActionCategory.READY_FOR_OUTREACH),
                       key=lambda o: (-o.priority, o.id))
        drafted, domains = 0, set()
        for opportunity in ready:
            blocked = ledger.contact_block_reason(opportunity.prospect_domain, settings) if ledger else None
            if blocked:
                opportunity.action_reasons.append('not drafted: ' + blocked)
                continue
            if opportunity.prospect_domain in domains:
                opportunity.action_reasons.append('waiting: another opportunity on this publisher is contacted first')
                continue
            if drafted >= settings.max_outreach_drafts:
                opportunity.action_reasons.append(f'waiting: draft budget of {settings.max_outreach_drafts} used up this run')
                continue
            contact = self.contact_finder.find(opportunity, context)
            opportunity.contact = contact
            if not contact:
                opportunity.action = ActionCategory.REQUIRES_ADDITIONAL_VERIFICATION
                opportunity.action_reasons.append('no public contact route found (contact page, published role address)')
                continue
            if ledger and ledger.is_suppressed_address(contact.get('route')):
                opportunity.action_reasons.append('not drafted: this address opted out')
                continue
            packet, packet_hash = self.packet_builder.build(opportunity, profile, contact)
            existing = ledger.existing_draft(opportunity.id, packet_hash) if ledger else None
            opportunity.outreach = existing or self.write(opportunity, packet, packet_hash)
            if opportunity.outreach is not None:
                domains.add(opportunity.prospect_domain)
                drafted += 1
        return drafted

    def write(self, opportunity, packet, packet_hash):
        answer, writer_name = None, None
        if self.llm_writer is not None:
            try:
                answer = self.llm_writer.write(packet)
                writer_name = self.llm_writer.name
            except Exception as error:  # noqa: BLE001 - fall back to the template, record why
                self.failures.append(opportunity.id + ': ' + describe_error(error, 200))
                log('off-page: model draft rejected for ' + opportunity.id + '; using the template')
        if answer is None:
            try:
                answer = self.validator.validate(self.template_writer.write(packet), packet)
                writer_name = self.template_writer.name
            except Exception as error:  # noqa: BLE001 - record the failure, keep the run going
                self.failures.append(opportunity.id + ': template: ' + describe_error(error, 200))
                opportunity.action_reasons.append('draft could not be prepared: ' + describe_error(error, 120))
                return None
        return OutreachDraft(opportunity_id=opportunity.id, channel=packet['channel'], contact_route=packet['contact_route'],
                             subject=answer.get('subject'), body=answer['body'],
                             suggested_resource_url=answer.get('suggested_resource_url'),
                             suggested_anchor=answer.get('suggested_anchor'), claims=list(answer.get('claims') or []),
                             rationale=opportunity.rationale, writer=writer_name, packet_hash=packet_hash)
