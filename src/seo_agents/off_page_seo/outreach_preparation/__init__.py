"""Approval-gated outreach drafts (nothing here sends anything).

    contact_route_finder.py            ContactRouteFinder: public role-based routes (+ optional Hunter)
    outreach_packet_builder.py         OutreachPacketBuilder: the only facts a draft may use
    outreach_draft_validator.py        OutreachDraftValidator: R1-R9 (no invented numbers, no manipulation, opt-out ...)
    template_outreach_draft_writer.py  TemplateOutreachDraftWriter: deterministic per-type drafts
    llm_outreach_draft_writer.py       LlmOutreachDraftWriter (+ OffPageSkillWriter): model drafts, validated
    outreach_draft_preparer.py         OutreachDraftPreparer: which opportunities get drafts, dedup per publisher
"""
