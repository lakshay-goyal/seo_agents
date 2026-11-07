"""The data types every off-page module codes against (enums and dataclasses, no behaviour beyond small helpers).

Read this file first: it is the vocabulary of the stage.

    Evidence                  one externally observed fact with its source, URL and retrieval time (provenance)
    OpportunityType           the nine discovery strategies (competitor gap, broken link, unlinked mention, ...)
    CompetitorKind            search competitor vs business competitor vs link-profile competitor
    Competitor                one competitor domain and why it is one
    TargetPage                one page of the client site that an opportunity could point to
    TargetSiteProfile         what the stage knows about the client site (brand, origin, pages, topics, assets)
    Opportunity               one discovered prospect: who, where, why, plus the evidence that supports it
    FactorScore               one credibility factor (value 0..1 or None = unknown) with its evidence and notes
    RiskLevel / RiskFinding / RiskAssessment   the spam / compliance risk, kept separate from the score
    CredibilityEvaluation     weighted opportunity score + confidence + risk + missing data + reasons
    PageMatch                 the best client page for an opportunity and how well it fits
    ActionCategory            ready_for_outreach | requires_content_improvement | ... | rejected
    OutreachDraft             a prepared (never sent) message, its claims and the evidence each claim rests on
    OutreachStatus            prospect_discovered -> outreach_prepared -> ... -> placement_verified / changed / lost
    LinkObservation           what a live check of a linking page saw (status, link present, rel, anchor, ...)

Observed facts and estimates are kept apart on purpose: `Evidence.kind` says whether a value was observed on a
public page ('observed'), reported by a third-party data provider ('third_party_estimate'), measured in the
client's own analytics ('first_party_measurement') or produced by a model ('model_suggestion', never a fact).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import hashlib


# ---------------------------------------------------------------- provenance
class EvidenceKind(str, Enum):
    OBSERVED = 'observed'                                  # seen on a public page we fetched
    THIRD_PARTY_ESTIMATE = 'third_party_estimate'          # DataForSEO / Ahrefs-like provider metric
    FIRST_PARTY_MEASUREMENT = 'first_party_measurement'    # Search Console / GA4 of the client's own property
    CLIENT_SITE_FACT = 'client_site_fact'                  # from the exploration reports of the client site
    CURATED_REFERENCE = 'curated_reference'                # a hand-maintained list in this repository
    MODEL_SUGGESTION = 'model_suggestion'                  # LLM output: a suggestion, never a verified fact


@dataclass
class Evidence:
    """One fact and where it came from. `id` is stable so outreach claims can cite it."""

    source: str                       # 'dataforseo_backlinks', 'web_search', 'page_fetch', 'exploration', ...
    kind: EvidenceKind
    statement: str                    # human-readable fact, e.g. "links to competitor.com/guide (dofollow)"
    url: str | None = None
    retrieved_at: str | None = None
    data: dict = field(default_factory=dict)

    @property
    def id(self):
        blob = '|'.join([self.source, self.kind.value, self.statement, self.url or ''])
        return 'ev_' + hashlib.sha1(blob.encode('utf-8')).hexdigest()[:10]

    def as_dict(self):
        return {'id': self.id, 'source': self.source, 'kind': self.kind.value, 'statement': self.statement,
                'url': self.url, 'retrieved_at': self.retrieved_at, 'data': self.data}


# ---------------------------------------------------------------- the client site
class CompetitorKind(str, Enum):
    SEARCH = 'search_competitor'          # ranks for the same queries (from SERPs / keyword research)
    BUSINESS = 'business_competitor'      # sells the same thing (named by the client or the business profile)
    LINK_PROFILE = 'link_profile_competitor'  # shares referring domains (backlink provider)


@dataclass
class Competitor:
    domain: str
    kinds: list[CompetitorKind]
    evidence: list[Evidence] = field(default_factory=list)


@dataclass
class TargetPage:
    """A client page an external site could link to."""

    page_id: str
    url: str                          # absolute when the origin is known
    title: str | None
    headings: list[str] = field(default_factory=list)
    primary_keyword: str | None = None
    secondary_keywords: list[str] = field(default_factory=list)
    intent: str | None = None
    word_count: int = 0
    is_linkable_asset: bool = False   # original data, tool, guide, research: something worth citing
    asset_reasons: list[str] = field(default_factory=list)

    def topic_text(self):
        parts = [self.title or '', self.primary_keyword or ''] + self.headings[:8] + self.secondary_keywords[:6]
        return ' '.join(p for p in parts if p)


@dataclass
class TargetSiteProfile:
    origin: str | None                # https://www.example.com
    domain: str | None                # example.com (no www)
    brand: str | None
    brand_variants: list[str]
    site_type: str
    offering: str | None
    audience: list[str]
    seed_topics: list[str]
    market_country: str | None
    market_language: str | None
    pages: list[TargetPage]
    social_profiles: list[str] = field(default_factory=list)
    outbound_domains: dict = field(default_factory=dict)   # external domain -> number of client pages linking to it
    named_competitors: list[str] = field(default_factory=list)
    keyword_competitor_urls: list[str] = field(default_factory=list)
    local_business: dict = field(default_factory=dict)     # {'applicable': bool, 'name', 'phones', 'emails', ...}
    warnings: list[str] = field(default_factory=list)

    def topic_vocabulary(self):
        return ' '.join(self.seed_topics + [p.topic_text() for p in self.pages] + ([self.offering] if self.offering else []))


# ---------------------------------------------------------------- opportunities
class OpportunityType(str, Enum):
    COMPETITOR_BACKLINK_GAP = 'competitor_backlink_gap'
    BROKEN_LINK = 'broken_link_building'
    UNLINKED_BRAND_MENTION = 'unlinked_brand_mention'
    DIGITAL_PR = 'digital_pr'
    GUEST_CONTRIBUTION = 'guest_contribution'
    RESOURCE_PAGE = 'resource_page'
    BUSINESS_CITATION = 'business_citation'
    PARTNERSHIP = 'partnership_reference'
    COMMUNITY_DISTRIBUTION = 'community_distribution'


# Types whose next step is a message to a publisher; the others are manual tasks (listings, community posts).
OUTREACH_TYPES = frozenset({OpportunityType.COMPETITOR_BACKLINK_GAP, OpportunityType.BROKEN_LINK,
                            OpportunityType.UNLINKED_BRAND_MENTION, OpportunityType.DIGITAL_PR,
                            OpportunityType.GUEST_CONTRIBUTION, OpportunityType.RESOURCE_PAGE,
                            OpportunityType.PARTNERSHIP})


# Types whose prospect is a publisher domain (the page is looked up opportunistically).
DOMAIN_IDENTITY_TYPES = frozenset({OpportunityType.COMPETITOR_BACKLINK_GAP, OpportunityType.PARTNERSHIP})
TRACKING_PARAMETERS = ('gclid', 'fbclid', 'msclkid', 'mc_cid', 'mc_eid', 'ref', 'ref_src', 'igshid', '_ga', 'yclid')


@dataclass
class Opportunity:
    """One prospect. `prospect_url` is the page that would hold the link (or the site's home for domain-level ones)."""

    type: OpportunityType
    prospect_domain: str
    prospect_url: str | None
    title: str | None
    rationale: str                                  # why this could be valuable, in one or two sentences
    evidence: list[Evidence] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)   # discovery sources that found it (deduplication merges them)
    discovered_at: str | None = None
    # strategy-specific facts (broken link: {'broken_url', 'anchor'}, mention: {'mention_text'}, ...)
    details: dict = field(default_factory=dict)
    # filled in by later nodes
    page_text: str | None = None                    # visible text of the prospect page, when fetched
    page_signals: dict = field(default_factory=dict)
    provider_metrics: dict = field(default_factory=dict)
    evaluation: CredibilityEvaluation | None = None
    match: PageMatch | None = None
    action: ActionCategory | None = None
    action_reasons: list[str] = field(default_factory=list)
    priority: float = 0.0
    contact: dict = field(default_factory=dict)
    outreach: OutreachDraft | None = None

    @property
    def id(self):
        # Domain-level types are identified by the domain: whether this run also found the linking page must not
        # change the id (else a re-run orphans the ledger entry).
        prospect = self.prospect_domain if self.type in DOMAIN_IDENTITY_TYPES else (self.prospect_url or self.prospect_domain)
        return opportunity_id(self.type, prospect, self.details.get('broken_url') or '')


def opportunity_id(opportunity_type, prospect, extra=''):
    """Stable id: the same prospect found again in a later run gets the same id (idempotent ledger updates)."""
    value = opportunity_type.value if isinstance(opportunity_type, Enum) else str(opportunity_type)
    blob = '|'.join([value, normalize_url_for_identity(prospect), normalize_url_for_identity(extra)])
    return 'opp_' + hashlib.sha1(blob.encode('utf-8')).hexdigest()[:12]


def normalize_url_for_identity(url):
    """Lowercase scheme/host, no 'www.', no fragment, no trailing slash, no utm_* / click-id parameters, sorted query."""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
    text = (url or '').strip()
    if not text:
        return ''
    if '://' not in text:
        text = 'https://' + text
    parts = urlsplit(text)
    host = (parts.hostname or '').lower().removeprefix('www.')
    query = urlencode(sorted((k, v) for k, v in parse_qsl(parts.query)
                             if not k.lower().startswith('utm_') and k.lower() not in TRACKING_PARAMETERS))
    path = parts.path.rstrip('/') or ''
    return urlunsplit(('https', host, path, query, ''))


# ---------------------------------------------------------------- evaluation
@dataclass
class FactorScore:
    name: str
    weight: float
    value: float | None               # 0..1; None = unknown (never treated as 0)
    evidence: list[str] = field(default_factory=list)   # evidence ids or short observed facts
    notes: list[str] = field(default_factory=list)


class RiskLevel(str, Enum):
    LOW = 'low'
    MEDIUM = 'medium'
    HIGH = 'high'          # manual review, whatever the score
    CRITICAL = 'critical'  # rejected, whatever the score

    @property
    def rank(self):
        return ('low', 'medium', 'high', 'critical').index(self.value)


@dataclass
class RiskFinding:
    code: str
    level: RiskLevel
    reason: str
    evidence: list[str] = field(default_factory=list)


@dataclass
class RiskAssessment:
    level: RiskLevel
    findings: list[RiskFinding] = field(default_factory=list)


@dataclass
class CredibilityEvaluation:
    score: float | None               # 0..100 over the known factors; None when nothing is known
    confidence: float                 # share of the total weight that had data (0..1)
    factors: list[FactorScore]
    risk: RiskAssessment
    missing_data: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)


@dataclass
class PageMatch:
    page_id: str | None
    page_url: str | None
    similarity: float                 # 0..1 topical similarity between the opportunity context and the page
    reasons: list[str] = field(default_factory=list)


class ActionCategory(str, Enum):
    READY_FOR_OUTREACH = 'ready_for_outreach'
    REQUIRES_CONTENT_IMPROVEMENT = 'requires_content_improvement'
    REQUIRES_NEW_CONTENT_RESEARCH = 'requires_new_content_research'
    REQUIRES_ADDITIONAL_VERIFICATION = 'requires_additional_verification'
    MANUAL_REVIEW = 'manual_review'
    REJECTED = 'rejected'


# ---------------------------------------------------------------- outreach
@dataclass
class OutreachDraft:
    opportunity_id: str
    channel: str                      # 'email' | 'contact_form' | 'submission_guidelines' | 'manual_task'
    contact_route: str | None         # mailto address, contact page URL or guideline URL (public sources only)
    subject: str | None
    body: str
    suggested_resource_url: str | None
    suggested_anchor: str | None      # brand / page title / naked URL only, never a keyword-rich anchor
    claims: list[dict] = field(default_factory=list)   # [{'text', 'evidence_ids'}]
    rationale: str = ''
    writer: str = 'template'          # 'template' | 'llm:<tier>'
    requires_approval: bool = True
    packet_hash: str | None = None    # hash of the inputs: an unchanged opportunity keeps its draft

    @property
    def content_hash(self):
        return draft_content_hash({'subject': self.subject, 'body': self.body, 'contact_route': self.contact_route,
                                   'suggested_resource_url': self.suggested_resource_url})


def draft_content_hash(draft):
    """Hash of what a recipient would receive (subject, body, route, suggested URL), computed from the CONTENT, so an
    approval no longer matches once anyone edits the draft, even by hand in ledger.json."""
    draft = draft or {}
    blob = '|'.join([draft.get('subject') or '', draft.get('body') or '', draft.get('contact_route') or '',
                     draft.get('suggested_resource_url') or ''])
    return hashlib.sha256(blob.encode('utf-8')).hexdigest()[:16]


class OutreachStatus(str, Enum):
    PROSPECT_DISCOVERED = 'prospect_discovered'
    OUTREACH_PREPARED = 'outreach_prepared'
    OUTREACH_APPROVED = 'outreach_approved'
    OUTREACH_SENT = 'outreach_sent'
    RESPONSE_RECEIVED = 'response_received'
    PLACEMENT_REPORTED = 'placement_reported'
    PLACEMENT_VERIFIED = 'placement_verified'
    PLACEMENT_CHANGED = 'placement_changed'
    PLACEMENT_LOST = 'placement_lost'
    REJECTED = 'rejected'                 # by the evaluation or by a reviewer
    OPTED_OUT = 'opted_out'               # the publisher asked not to be contacted
    CLOSED = 'closed'                     # no response after the follow-up limit, or declined


@dataclass
class LinkObservation:
    checked_at: str
    page_url: str
    http_status: int | None
    final_url: str | None
    reachable: bool
    link_found: bool
    href: str | None = None
    anchor_text: str | None = None
    rel: list[str] = field(default_factory=list)
    qualifies_as: str = 'unknown'     # 'followed' | 'nofollow' | 'sponsored' | 'ugc' | 'unknown'
    page_noindex: bool | None = None
    page_nofollow: bool | None = None
    canonical_url: str | None = None
    canonical_points_elsewhere: bool | None = None
    redirected: bool = False
    context_text: str | None = None
    context_hash: str | None = None
    error: str | None = None
    check_skipped: bool = False       # not checked (fetching off, robots.txt, unknown client domain): says nothing
    target_matches: bool | None = None   # the link points to the expected page (None = no expectation)


def plain(value):
    """Dataclass / enum tree -> JSON-ready value."""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Evidence):
        return value.as_dict()
    if hasattr(value, '__dataclass_fields__'):
        out = {name: plain(getattr(value, name)) for name in value.__dataclass_fields__}
        if isinstance(value, Opportunity):
            out['id'] = value.id
        if isinstance(value, OutreachDraft):
            out['content_hash'] = value.content_hash
        return out
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    return value
