"""OutreachPacketBuilder: the ONLY facts an outreach draft may use, as one JSON packet.

The packet is what both writers (template and model) see, and what the validator checks the draft against:

    client          brand, domain, one-line offering (from the keyword business profile)
    client_page     the matched page: title, URL, its main headings (what it actually covers)
    publisher       domain, page title, page URL
    specifics       per type: the dead URL and its anchor, the mention text, the guidelines URL, the competitors it
                    links to, the asset to share ...
    facts           every Evidence statement with its id: the only claims the draft may make (cite them in `claims`)
    personalisation strings the body must reference (validator R2)
    sender          SEO_OFFPAGE_SENDER_NAME / SEO_OFFPAGE_SENDER_ORGANIZATION, else visible placeholders
    opt_out_sentence  must appear verbatim in the body (validator R7)

`packet_hash` lets a re-run keep an existing draft when nothing it depends on changed (no repeated model cost, no
churn in the ledger).
"""

from __future__ import annotations

import hashlib
import json

from seo_agents.utils.config import setting_text

OPT_OUT_SENTENCE = "If you'd prefer not to hear from me again, just reply and I won't contact you again."
SENDER_NAME_PLACEHOLDER = '[Your name]'
SENDER_ORGANIZATION_PLACEHOLDER = '[Your organization]'


def specifics_for(opportunity):
    keys = ('broken_url', 'anchor', 'broken_status', 'mention_text', 'guidelines_url', 'links_to_competitors',
            'competitor_anchor', 'search_query', 'asset_url', 'platform_rule', 'content_idea', 'client_pages_linking')
    return {k: opportunity.details[k] for k in keys if opportunity.details.get(k) not in (None, '', [])}


class OutreachPacketBuilder:
    """Tool: build(opportunity, profile, contact) -> (packet, packet_hash)."""

    def build(self, opportunity, profile, contact):
        page = next((p for p in profile.pages if opportunity.match and p.page_id == opportunity.match.page_id), None)
        specifics = specifics_for(opportunity)
        personalisation = [opportunity.title, specifics.get('broken_url'),
                           (specifics.get('mention_text') or '')[:60] or None, opportunity.prospect_domain]
        packet = {
            'opportunity_type': opportunity.type.value,
            'channel': contact.get('channel') or 'manual_task',
            'contact_route': contact.get('route'),
            'client': {'brand': profile.brand, 'domain': profile.domain, 'offering': profile.offering},
            'client_page': {'title': page.title, 'url': page.url, 'covers': page.headings[:6]} if page else {},
            'publisher': {'domain': opportunity.prospect_domain, 'page_title': opportunity.title,
                          'page_url': opportunity.prospect_url},
            'specifics': specifics,
            'facts': [{'id': e.id, 'statement': e.statement, 'url': e.url} for e in opportunity.evidence[:8]],
            'personalisation': [p for p in personalisation if p],
            'sender': {'name': setting_text('SEO_OFFPAGE_SENDER_NAME') or SENDER_NAME_PLACEHOLDER,
                       'organization': setting_text('SEO_OFFPAGE_SENDER_ORGANIZATION') or profile.brand
                       or SENDER_ORGANIZATION_PLACEHOLDER},
            'opt_out_sentence': OPT_OUT_SENTENCE,
        }
        blob = json.dumps(packet, sort_keys=True, ensure_ascii=False, default=str)
        return packet, hashlib.sha256(blob.encode('utf-8')).hexdigest()[:16]
