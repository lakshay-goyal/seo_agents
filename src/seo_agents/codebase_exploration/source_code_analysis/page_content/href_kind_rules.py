"""Shared href classification rules: the scheme / fragment tests every link classifier starts with.

A link classifier is an ordered rule tuple (Chain of Responsibility, `first_matching_rule`): the first rule whose
`matches(href, *context)` is true names the kind. Four classifiers compose their tuples from the pieces here plus
their own rules, so each keeps its own labels and order:

    page_inventory.classify_href_without_hosts        dynamic | ACTION_SCHEME_RULE | FRAGMENT_RULE | absolute | internal
    page_value_extraction.classify_href_with_resources unresolved | ACTION_SCHEME_RULE | FRAGMENT_RULE | absolute-or-own-host
                                                       | resource | internal
    link_attributor.classify_href_by_own_hosts        unresolved | ACTION_SCHEME_RULE | FRAGMENT_RULE
                                                       | http(s)-or-protocol-relative -> own host internal, else absolute
                                                       | internal
    ExplorationShardBuilder.link_kind                 js-only | anchor (is_fragment_href) | contact (is_contact_href)
                                                       | internal | own host -> internal, else external

    ACTION_SCHEMES / CONTACT_SCHEMES   href prefixes that start an action (mail, phone, SMS, script) / a contact
    is_action_href, is_contact_href, is_fragment_href   the shared tests
    HrefKindRule                       one rule: a fixed kind, or a kind_for(href, *context) function
    ACTION_SCHEME_RULE, FRAGMENT_RULE  'action' and 'fragment' rules shared by the source-href classifiers
    internal_if_own_host_else_absolute(href, own_hosts)   kind_for of the absolute-URL rules: 'internal' / 'absolute'
    href_kind(rules, href, *context)   the kind named by the first matching rule, or None when none matches
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule


ACTION_SCHEMES = ('mailto:', 'tel:', 'javascript:', 'sms:')
CONTACT_SCHEMES = ('mailto:', 'tel:', 'sms:')


def is_action_href(href):
    """mailto: / tel: / javascript: / sms: link (an action, not a page)."""
    return href.startswith(ACTION_SCHEMES)


def is_contact_href(href):
    """mailto: / tel: / sms: link (contact action)."""
    return href.startswith(CONTACT_SCHEMES)


def is_fragment_href(href):
    """In-page `#fragment` link."""
    return href.startswith('#')


@dataclass(frozen=True)
class HrefKindRule:
    """One href classification rule.

    kind                      the label when the rule matches (ignored when kind_for is set)
    matches(href, *context)   truthy when this rule classifies the href
    kind_for(href, *context)  optional: computes the label (e.g. internal vs absolute by host)"""

    kind: str | None
    matches: Callable[..., object]
    kind_for: Callable[..., str] | None = None

    def result(self, href, *context):
        """The kind this rule gives the href."""
        return self.kind_for(href, *context) if self.kind_for is not None else self.kind


ACTION_SCHEME_RULE = HrefKindRule('action', matches=lambda href, *context: is_action_href(href))
FRAGMENT_RULE = HrefKindRule('fragment', matches=lambda href, *context: is_fragment_href(href))


def internal_if_own_host_else_absolute(href, own_hosts):
    """'internal' for an absolute / protocol-relative URL on one of the site's own hosts, else 'absolute'."""
    host = (urlsplit(href if '://' in href else 'https:' + href).hostname or '').lower()
    return 'internal' if host in own_hosts else 'absolute'


def href_kind(rules, href, *context):
    """The kind from the first rule in `rules` that matches (href, *context); None when no rule matches."""
    rule = first_matching_rule(rules, href, *context)
    return rule.result(href, *context) if rule is not None else None
