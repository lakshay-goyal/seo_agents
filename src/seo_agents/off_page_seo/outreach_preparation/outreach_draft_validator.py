"""OutreachDraftValidator: deterministic checks every outreach draft must pass (template or model written).

    validate(answer, packet) -> answer      raises OutreachDraftRejected(reason) on the first broken rule

Rules (the model's repair loop receives the reason and tries again; a template that fails is a bug):
    R1 shape           subject (email only) <= 90 chars, body 200..1800 chars
    R2 personalised    the body names something specific to THIS publisher page (its title, the broken URL, the
                       mention, or its domain): no copy-paste pitch to unrelated sites
    R3 no new numbers  every number in the body must appear in the packet (no invented traffic, rankings,
                       statistics, years of experience or prices)
    R4 no manipulation phrases   no "dofollow", "link juice", "PageRank", "SEO value", payment / link-exchange offers,
                       ranking guarantees
    R5 no fabricated relationship or authority  no "long-time reader", "as we discussed", "award-winning",
                       "industry-leading", "trusted by thousands" ... unless the exact phrase is in the packet
    R6 natural anchor  suggested_anchor is empty, the brand, the page title or the URL / domain: never a keyword-rich
                       anchor (Google names keyword-rich anchors in guest posts and advertorials as link spam)
    R7 opt-out         the body contains the packet's opt-out sentence
    R8 claims cite evidence   every claim lists evidence ids that exist in the packet
    R9 the suggested resource is the matched client page from the packet (no other URL is invented)
"""

from __future__ import annotations

import json
import re

NUMBER = re.compile(r'(?<![\w/.-])\d[\d,.]*%?')
MANIPULATION_PHRASES = ('dofollow', 'do-follow', 'do follow', 'link juice', 'pagerank', 'seo value', 'domain authority',
                        'domain rating', 'boost your rank', 'improve your ranking', 'guaranteed rank', 'guarantee',
                        'we will pay', 'we can pay', 'happy to pay', 'payment', 'sponsored post', 'link exchange',
                        'exchange links', 'reciprocal link', 'link back to us', 'backlink')
FABRICATION_PHRASES = ('long-time reader', 'longtime reader', 'big fan', 'as we discussed', 'as discussed',
                       'our conversation', 'we met', 'following up on our call', 'award-winning', 'award winning',
                       'industry-leading', 'industry leading', "world's leading", 'world-class', 'trusted by',
                       'renowned', 'leading expert', 'number one', '#1')


class OutreachDraftRejected(ValueError):
    """A draft broke one of the rules above (ValueError so the skill writer's repair loop handles it)."""


def normalized(text):
    return re.sub(r'\s+', ' ', (text or '').strip().lower())


def allowed_anchors(packet):
    client = packet.get('client') or {}
    page = packet.get('client_page') or {}
    values = [client.get('brand'), client.get('domain'), page.get('title'), page.get('url')]
    return {normalized(v) for v in values if v} | {normalized((page.get('url') or '').split('://', 1)[-1])}


class OutreachDraftValidator:
    """Tool: validate(answer, packet) -> answer (see the module docstring for the rules)."""

    def validate(self, answer, packet):
        if not isinstance(answer, dict):
            raise OutreachDraftRejected('answer must be a JSON object')
        body = answer.get('body') or ''
        subject = answer.get('subject')
        channel = packet.get('channel') or 'email'
        packet_text = normalized(json.dumps(packet, ensure_ascii=False))
        lowered = normalized(body)
        # R1
        if channel == 'email' and (not isinstance(subject, str) or not subject.strip() or len(subject) > 90):
            raise OutreachDraftRejected('R1: email subject must be 1..90 characters')
        if not 200 <= len(body) <= 1800:
            raise OutreachDraftRejected(f'R1: body must be 200..1800 characters (got {len(body)})')
        # R2
        specifics = [s for s in (packet.get('personalisation') or []) if s]
        if specifics and not any(normalized(s)[:60] in lowered for s in specifics):
            raise OutreachDraftRejected('R2: the body must name one of these publisher specifics: ' + ' | '.join(specifics[:4]))
        # R3
        packet_numbers = {n.rstrip('.,') for n in NUMBER.findall(packet_text)}   # whole numbers, not substrings
        for number in NUMBER.findall(body + ' ' + (subject or '')):
            bare = number.rstrip('.,')
            if bare and bare not in packet_numbers:
                raise OutreachDraftRejected(f'R3: the number "{bare}" is not in the packet (do not invent figures)')
        # R4 / R5
        for phrase in MANIPULATION_PHRASES:
            if phrase in lowered or phrase in normalized(subject):
                raise OutreachDraftRejected(f'R4: remove "{phrase}" (ask for a reference that helps readers, never for ranking value)')
        for phrase in FABRICATION_PHRASES:
            if phrase in lowered and phrase not in packet_text:
                raise OutreachDraftRejected(f'R5: remove "{phrase}" (no unsupported relationship or authority claims)')
        # R6
        anchor = answer.get('suggested_anchor')
        if anchor and normalized(anchor) not in allowed_anchors(packet):
            raise OutreachDraftRejected('R6: suggested_anchor must be empty, the brand, the page title or the URL')
        # R7
        opt_out = packet.get('opt_out_sentence')
        if opt_out and normalized(opt_out) not in lowered:
            raise OutreachDraftRejected('R7: include the opt-out sentence exactly: ' + opt_out)
        # R8
        known_ids = {fact.get('id') for fact in packet.get('facts') or []}
        claims = answer.get('claims') or []
        if not isinstance(claims, list):
            raise OutreachDraftRejected('R8: claims must be a list')
        for claim in claims:
            ids = claim.get('evidence_ids') if isinstance(claim, dict) else None
            if not ids or not set(ids) <= known_ids:
                raise OutreachDraftRejected('R8: every claim needs evidence_ids from packet.facts')
        # R9
        resource = answer.get('suggested_resource_url')
        expected = (packet.get('client_page') or {}).get('url')
        if resource and resource != expected:
            raise OutreachDraftRejected('R9: suggested_resource_url must be the packet client_page.url (or empty)')
        return answer
