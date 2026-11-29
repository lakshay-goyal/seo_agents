"""TemplateOutreachDraftWriter: deterministic, per-type drafts built only from the packet (no model, no cost).

Used when no model key is configured, when SEO_OFFPAGE_LLM_OUTREACH=0, and as the fallback when the model's drafts
fail validation. Every template is short, names the specific page, says why the reference would help the
publisher's readers, suggests a natural anchor (the page title) and carries the opt-out sentence.

Each template is personalised by the packet, but it is still a template: the report labels it `writer: template`
so a reviewer knows to read it before approving.
"""

from __future__ import annotations

from seo_agents.off_page_seo.off_page_domain_models import OpportunityType


def page_label(packet):
    publisher = packet['publisher']
    return f'"{publisher["page_title"]}"' if publisher.get('page_title') else publisher['domain']


def resource_line(packet):
    page = packet.get('client_page') or {}
    if not page:
        return ''
    covers = ', '.join(page.get('covers') or [])
    return f'{page.get("title") or page.get("url")} ({page.get("url")})' + (f', which covers {covers}' if covers else '')


TEMPLATES = {
    OpportunityType.BROKEN_LINK.value: (
        'A broken link on {label}',
        ('Hi,\n\nI was reading {label} and noticed that the link "{anchor}" points to {broken_url}, which no longer '
        'loads (it returns an error). Readers who click it currently hit a dead end.\n\n{resource_sentence}'
        'Either way, I thought you would want to know about the dead link.\n\nThanks for maintaining the page,\n'
        '{sender}\n\n{opt_out}')),
    OpportunityType.UNLINKED_BRAND_MENTION.value: (
        'Thanks for mentioning {brand}',
        ('Hi,\n\nThank you for mentioning {brand} in {label}. Readers who want to look it up might find it easier with '
        'a link to the source: {client_url}.\n\nIf you think it is useful for them, adding it would be appreciated; if '
        'not, no problem at all.\n\nBest,\n{sender}\n\n{opt_out}')),
    OpportunityType.RESOURCE_PAGE.value: (
        'A possible addition to {label}',
        ('Hi,\n\nI came across {label} and found the collection useful. {resource_sentence}'
        'If it fits what you list for your readers, you are welcome to consider it; if not, thanks anyway for curating '
        'the page.\n\nBest,\n{sender}\n\n{opt_out}')),
    OpportunityType.COMPETITOR_BACKLINK_GAP.value: (
        'A resource related to {label}',
        ('Hi,\n\nI read {label} on {domain}. {resource_sentence}'
        'If your readers would benefit from it as an additional reference, feel free to use it; I am also happy to '
        'answer questions on the topic.\n\nBest,\n{sender}\n\n{opt_out}')),
    OpportunityType.DIGITAL_PR.value: (
        'A source for your coverage of {topic}',
        ('Hi,\n\nI read {label} on {domain}. {resource_sentence}'
        'If you write about this topic again, it may be useful as a source, and I am happy to answer questions or '
        'provide context.\n\nBest,\n{sender}\n\n{opt_out}')),
    OpportunityType.GUEST_CONTRIBUTION.value: (
        'Article pitch for {domain}',
        ('Hi,\n\nI read your contributor guidelines ({guidelines_url}) and would like to pitch an original article for '
        '{domain} readers. {resource_sentence}'
        'I would write it exclusively for you, follow your guidelines, and leave any attribution to your editorial '
        'judgement.\n\nBest,\n{sender}\n\n{opt_out}')),
    OpportunityType.PARTNERSHIP.value: (
        'Question about {domain} customer or partner pages',
        ('Hi,\n\n{brand} already uses and references {domain} on its own site. Do you feature customers, integrations '
        'or partners anywhere? If there is a programme or a page for that, I would be glad to share details about how '
        'we use it. {resource_sentence}\n\nBest,\n{sender}\n\n{opt_out}')),
}


class TemplateOutreachDraftWriter:
    """Tool: write(packet) -> answer dict {'subject', 'body', 'suggested_resource_url', 'suggested_anchor', 'claims'}."""

    name = 'template'

    def write(self, packet):
        template = TEMPLATES.get(packet['opportunity_type'])
        if template is None:
            raise ValueError('no outreach template for ' + packet['opportunity_type'])
        specifics = packet.get('specifics') or {}
        page = packet.get('client_page') or {}
        sender = packet['sender']
        resource = resource_line(packet)
        if packet['opportunity_type'] == OpportunityType.BROKEN_LINK.value:
            resource_sentence = (f'If you are looking for a replacement, {resource} covers the same subject. '
                                 if resource else '')
        elif packet['opportunity_type'] == OpportunityType.GUEST_CONTRIBUTION.value:
            resource_sentence = (f'For background on my perspective, see {resource}. ' if resource else '')
        else:
            resource_sentence = (f'You may find {resource} useful. ' if resource else '')
        values = {'label': page_label(packet), 'anchor': specifics.get('anchor') or 'the link',
                  'broken_url': specifics.get('broken_url'), 'brand': packet['client'].get('brand') or 'our site',
                  'client_url': page.get('url') or ('https://' + (packet['client'].get('domain') or '')),
                  'domain': packet['publisher']['domain'], 'topic': specifics.get('search_query') or packet['publisher']['domain'],
                  'guidelines_url': specifics.get('guidelines_url') or packet['publisher'].get('page_url'),
                  'resource_sentence': resource_sentence, 'opt_out': packet['opt_out_sentence'],
                  'sender': sender['name'] + (', ' + sender['organization'] if sender.get('organization') else '')}
        subject, body = template
        claims = [{'text': fact['statement'], 'evidence_ids': [fact['id']]} for fact in (packet.get('facts') or [])[:2]]
        return {'subject': subject.format(**values)[:90], 'body': body.format(**values),
                'suggested_resource_url': page.get('url'), 'suggested_anchor': page.get('title') or None, 'claims': claims}
