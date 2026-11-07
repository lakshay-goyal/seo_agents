"""ContactRouteFinder: a publicly published way to reach the right editor, in this order:

    1. contribution guidelines page (guest contributions): the publisher's own submission route
    2. a role-based address published on the prospect page (mailto: editor@, press@, contact@, hello@, ...)
    3. the site's contact page (/contact, /contact-us): its role-based address, else the page itself as a contact form
    4. Hunter Domain Search (optional, HUNTER_API_KEY): role-based addresses with Hunter's confidence and sources

Personal data: an address with a person's name in it is personal data. It is used only when the operator sets
SEO_OFFPAGE_ALLOW_PERSONAL_CONTACTS=1 (and thereby takes responsibility for the legal basis and opt-outs); otherwise
only role-based addresses and contact pages are returned. Contact forms behind CAPTCHAs or logins are routes for a
person to use by hand; nothing here submits forms.

Returns {} when no public route exists: the opportunity then needs additional verification.
"""

from __future__ import annotations

from seo_agents.external_service_clients.keyword_data_apis.provider_env_settings import provider_env_flag
from seo_agents.off_page_seo.off_page_domain_models import OpportunityType
from seo_agents.shared.errors.error_reporting import describe_error

ROLE_LOCAL_PARTS = ('editor', 'editors', 'editorial', 'press', 'media', 'news', 'newsroom', 'contact', 'hello', 'info',
                    'team', 'submissions', 'submit', 'contribute', 'contributors', 'pitches', 'tips', 'partners',
                    'partnerships', 'marketing', 'content', 'blog', 'support', 'office', 'mail', 'admin')
CONTACT_PATHS = ('/contact', '/contact-us')


def is_role_based(address):
    local = (address or '').split('@', 1)[0].lower()
    return any(local == part or local.startswith((part + '.', part + '-', part + '_'))
               for part in ROLE_LOCAL_PARTS)


def same_site(address, domain):
    host = (address or '').rsplit('@', 1)[-1].lower().removeprefix('www.')
    return bool(domain) and (host == domain or host.endswith('.' + domain) or domain.endswith('.' + host))


class ContactRouteFinder:
    """Tool: find(opportunity, context) -> {'channel', 'route', 'source', 'personal_data', 'evidence_url'} | {}."""

    def __init__(self, hunter=None, allow_personal=None):
        self.hunter = hunter
        self.allow_personal = provider_env_flag('SEO_OFFPAGE_ALLOW_PERSONAL_CONTACTS', False) if allow_personal is None else allow_personal

    def acceptable(self, address, domain):
        return same_site(address, domain) and (is_role_based(address) or self.allow_personal)

    def email_route(self, address, source, url):
        return {'channel': 'email', 'route': address, 'source': source, 'personal_data': not is_role_based(address),
                'evidence_url': url}

    def find(self, opportunity, context):
        domain = opportunity.prospect_domain
        signals = opportunity.page_signals or {}
        page_url = opportunity.details.get('inspected_url') or opportunity.prospect_url
        if opportunity.type == OpportunityType.GUEST_CONTRIBUTION and opportunity.details.get('guidelines_url'):
            address = next((a for a in signals.get('public_emails') or [] if self.acceptable(a, domain)), None)
            if address:
                return self.email_route(address, 'contribution guidelines page', opportunity.details['guidelines_url'])
            return {'channel': 'submission_guidelines', 'route': opportunity.details['guidelines_url'],
                    'source': 'contribution guidelines page', 'personal_data': False,
                    'evidence_url': opportunity.details['guidelines_url']}
        for address in signals.get('public_emails') or []:
            if self.acceptable(address, domain):
                return self.email_route(address, 'published on the prospect page', page_url)
        for path in CONTACT_PATHS:
            url = 'https://' + domain + path
            page, document = context.fetch_document(url)
            if document is None:
                continue
            address = next((a for a in document.emails if self.acceptable(a, domain)), None)
            if address:
                return self.email_route(address, 'published on the contact page', page.final_url or url)
            return {'channel': 'contact_form', 'route': page.final_url or url, 'source': 'contact page',
                    'personal_data': False, 'evidence_url': page.final_url or url}
        if self.hunter is not None and getattr(self.hunter, 'available', False):
            try:
                rows = self.hunter.domain_contacts(domain, limit=5)
            except Exception as error:  # noqa: BLE001 - optional provider
                context.mark_unavailable('hunter', describe_error(error, 160))
                rows = []
            rows = [r for r in rows if self.acceptable(r['email'], domain)]
            if rows:
                best = max(rows, key=lambda r: (is_role_based(r['email']), r.get('confidence') or 0))
                route = self.email_route(best['email'], f'Hunter (confidence {best.get("confidence")})',
                                         (best.get('sources') or [None])[0])
                route['third_party'] = True
                return route
        return {}
