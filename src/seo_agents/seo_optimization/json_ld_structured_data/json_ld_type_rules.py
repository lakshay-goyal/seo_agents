"""Per-@type JSON-LD rules: one small rule class per schema.org type family, kept in run order by JsonLdTypeRuleRegistry.

A rule says which nodes it applies to (`applies_to`, usually "the node's @type is in my family") and adds the issues
for that family (`check`). The shared checks (URL/date/text properties, @id references, nested nodes) run before the
rules, in json_ld_validation_rules._check_node. To add a type family: write a rule class and add it to
JsonLdTypeRuleRegistry.RULES_IN_ORDER at the place its issues should appear.
"""

from __future__ import annotations

from seo_agents.seo_optimization.json_ld_structured_data.json_ld_property_checks import (wrap_in_list_unless_list,
                                                                                         check_offer, check_rating,
                                                                                         is_visible, require_property)
from seo_agents.seo_optimization.json_ld_structured_data.json_ld_vocabulary import (
    APP_CATEGORIES, ARTICLE_TYPES, HEADLINE_MAX, SCHEMA_ORG_WEB_PAGE_TYPES, REVIEWABLE, SOFTWARE_TYPES, is_ref, lowercase_unicode_words_without_tags, types_of)


class JsonLdTypeRule:
    """Base rule: applies to nodes whose @type set meets `schema_types`; subclasses implement check()."""

    schema_types = frozenset()

    def applies_to(self, kinds, node):
        return bool(kinds & self.schema_types)

    def check(self, issues, node, kinds, visible, top):
        raise NotImplementedError


class WebPageRule(JsonLdTypeRule):
    """WebPage family (not FAQPage / QAPage): url and name required, isPartOf recommended."""

    schema_types = SCHEMA_ORG_WEB_PAGE_TYPES - {'FAQPage', 'QAPage'}

    def check(self, issues, node, kinds, visible, top):
        require_property(issues, node, kinds, 'url'), require_property(issues, node, kinds, 'name')
        require_property(issues, node, kinds, 'isPartOf', 'warning')


class WebSiteRule(JsonLdTypeRule):
    """WebSite: url and name required."""

    schema_types = frozenset({'WebSite'})

    def check(self, issues, node, kinds, visible, top):
        require_property(issues, node, kinds, 'url'), require_property(issues, node, kinds, 'name')


class OrganizationOrPersonRule(JsonLdTypeRule):
    """Organization / Person: name required, url recommended, Organization.logo asked from the owner."""

    schema_types = frozenset({'Organization', 'Person'})

    def check(self, issues, node, kinds, visible, top):
        require_property(issues, node, kinds, 'name')
        require_property(issues, node, kinds, 'url', 'warning')
        if 'Organization' in kinds:
            require_property(issues, node, kinds, 'logo', 'needs_input',
                             'Organization.logo (>=112x112, crawlable) is recommended for the knowledge panel')


class BreadcrumbListRule(JsonLdTypeRule):
    """BreadcrumbList: at least 2 ListItems, positions 1..n, each with a name and (except the last) an item URL."""

    schema_types = frozenset({'BreadcrumbList'})

    def check(self, issues, node, kinds, visible, top):
        items = node.get('itemListElement') or []
        if len(items) < 2:
            issues.add('error', node, 'itemListElement', 'BreadcrumbList needs at least 2 ListItem entries')
        for n, item in enumerate(items, 1):
            if item.get('position') != n:
                issues.add('error', node, 'position', f'ListItem positions must run 1..n in order (item {n})')
            if not item.get('name'):
                issues.add('error', node, 'name', f'ListItem {n} needs a name')
            if n < len(items) and not item.get('item'):
                issues.add('error', node, 'item', f'ListItem {n} needs an item URL')


class ArticleRule(JsonLdTypeRule):
    """Article family: headline (<= HEADLINE_MAX), image, author (Person/Organization) and datePublished."""

    schema_types = ARTICLE_TYPES

    def check(self, issues, node, kinds, visible, top):
        require_property(issues, node, kinds, 'headline')
        if len(str(node.get('headline') or '')) > HEADLINE_MAX:
            issues.add('error', node, 'headline', f'headline over {HEADLINE_MAX} characters')
        for prop in ('image', 'author', 'datePublished'):
            require_property(issues, node, kinds, prop, 'needs_input' if prop != 'author' else 'warning')
        for author in wrap_in_list_unless_list(node.get('author') or []):
            if isinstance(author, dict) and not is_ref(author) and not types_of(author) & {'Person', 'Organization'}:
                issues.add('error', node, 'author', 'author must be a Person or Organization')


class FaqPageRule(JsonLdTypeRule):
    """FAQPage: unique, visible Questions with an accepted answer; FAQ rich results have ended (warning)."""

    schema_types = frozenset({'FAQPage'})

    def check(self, issues, node, kinds, visible, top):
        questions = node.get('mainEntity') or []
        if not questions:
            issues.add('error', node, 'mainEntity', 'FAQPage needs at least one Question')
        seen = set()
        for q in questions:
            answer = (q.get('acceptedAnswer') or {}).get('text')
            if 'Question' not in types_of(q) or not q.get('name') or not answer:
                issues.add('error', node, 'mainEntity', 'each Question needs name and acceptedAnswer.text')
                continue
            if lowercase_unicode_words_without_tags(q['name']) in seen:
                issues.add('error', node, 'mainEntity', f'duplicate question {q["name"][:60]!r}')
            seen.add(lowercase_unicode_words_without_tags(q['name']))
            if not (is_visible(visible, q['name']) and is_visible(visible, answer)):
                issues.add('error', node, 'mainEntity', f'Q&A not visible on the page: {q["name"][:60]!r}')
        issues.add('warning', node, '@type', 'FAQ rich results ended 2026-05; kept for page understanding and answer engines')


class HowToRule(JsonLdTypeRule):
    """HowTo: a name and at least 2 visible HowToSteps with text, positioned 1..n."""

    schema_types = frozenset({'HowTo'})

    def check(self, issues, node, kinds, visible, top):
        require_property(issues, node, kinds, 'name')
        steps = node.get('step') or []
        if len(steps) < 2:
            issues.add('error', node, 'step', 'HowTo needs at least 2 steps')
        for n, step in enumerate(steps, 1):
            if 'HowToStep' not in types_of(step) or not step.get('text'):
                issues.add('error', node, 'step', f'step {n} must be a HowToStep with text')
            elif step.get('position') != n:
                issues.add('error', node, 'step', f'step positions must run 1..n (step {n})')
            elif not is_visible(visible, step['text']):
                issues.add('error', node, 'step', f'step {n} text is not visible on the page')


class ProductOrSoftwareApplicationRule(JsonLdTypeRule):
    """Product / SoftwareApplication family: name, valid offers, rating or review, category, image, description."""

    schema_types = frozenset({'Product'}) | SOFTWARE_TYPES

    def check(self, issues, node, kinds, visible, top):
        require_property(issues, node, kinds, 'name')
        offers = node.get('offers')
        for offer in wrap_in_list_unless_list(offers or []):
            check_offer(issues, node, offer)
        if kinds & SOFTWARE_TYPES:
            if not offers:
                issues.add('needs_input', node, 'offers', 'SoftwareApplication rich results need offers.price (0 if free)')
            if not node.get('aggregateRating') and not node.get('review'):
                issues.add('needs_input', node, 'aggregateRating',
                           'SoftwareApplication rich results need first-party aggregateRating or review')
            category = node.get('applicationCategory')
            if category is not None and category not in APP_CATEGORIES:
                issues.add('error', node, 'applicationCategory', f'not a Google application category: {category!r}')
            require_property(issues, node, kinds, 'applicationCategory', 'warning')
        elif not (offers or node.get('aggregateRating') or node.get('review')):
            issues.add('needs_input', node, 'offers', 'Product snippets need offers, review or aggregateRating')
        require_property(issues, node, kinds, 'image', 'needs_input',
                         f'{"/".join(sorted(kinds))}.image (a product screenshot or photo) is recommended')
        require_property(issues, node, kinds, 'description', 'warning')


class RatingRule(JsonLdTypeRule):
    """AggregateRating / Rating node: numeric value inside its range, a positive count for AggregateRating."""

    schema_types = frozenset({'AggregateRating', 'Rating'})

    def check(self, issues, node, kinds, visible, top):
        check_rating(issues, node, node, visible)


class CarriedAggregateRatingRule(JsonLdTypeRule):
    """Any node carrying `aggregateRating`: never self-serving, and only on types Google accepts reviews for."""

    def applies_to(self, kinds, node):
        return node.get('aggregateRating') is not None

    def check(self, issues, node, kinds, visible, top):
        if kinds & {'Organization', 'LocalBusiness'}:
            issues.add('error', node, 'aggregateRating', 'self-serving ratings on Organization/LocalBusiness are not allowed')
        if top and not kinds & REVIEWABLE:
            issues.add('error', node, 'aggregateRating', f'{"/".join(sorted(kinds))} cannot carry aggregateRating')


class VideoObjectRule(JsonLdTypeRule):
    """VideoObject: name, thumbnailUrl and uploadDate (owner input), and contentUrl or embedUrl."""

    schema_types = frozenset({'VideoObject'})

    def check(self, issues, node, kinds, visible, top):
        require_property(issues, node, kinds, 'name')
        require_property(issues, node, kinds, 'thumbnailUrl', 'needs_input', 'VideoObject.thumbnailUrl is required for video results')
        require_property(issues, node, kinds, 'uploadDate', 'needs_input', 'VideoObject.uploadDate is required for video results')
        if not (node.get('contentUrl') or node.get('embedUrl')):
            issues.add('error', node, 'contentUrl', 'VideoObject needs contentUrl or embedUrl')


class ImageObjectRule(JsonLdTypeRule):
    """ImageObject: contentUrl or url."""

    schema_types = frozenset({'ImageObject'})

    def check(self, issues, node, kinds, visible, top):
        if not (node.get('contentUrl') or node.get('url')):
            issues.add('error', node, 'contentUrl', 'ImageObject needs contentUrl or url')


class ItemListRule(JsonLdTypeRule):
    """ItemList: items positioned 1..n, each with a url or an inline item, and unique URLs."""

    schema_types = frozenset({'ItemList'})

    def check(self, issues, node, kinds, visible, top):
        items = node.get('itemListElement') or []
        if not items:
            issues.add('error', node, 'itemListElement', 'ItemList needs items')
        for n, item in enumerate(items, 1):
            if item.get('position') != n:
                issues.add('error', node, 'position', f'ItemList positions must run 1..n in order (item {n})')
            if not (item.get('url') or item.get('item')):
                issues.add('error', node, 'url', f'ItemList item {n} needs a url or an inline item')
        urls = [i.get('url') or (i['item'].get('url') or i['item'].get('@id') if isinstance(i.get('item'), dict) else i.get('item'))
                for i in items]
        urls = [u for u in urls if isinstance(u, str)]
        if len(set(urls)) != len(urls):
            issues.add('error', node, 'itemListElement', 'ItemList URLs must be unique')


class ContactPointRule(JsonLdTypeRule):
    """ContactPoint: telephone or email."""

    schema_types = frozenset({'ContactPoint'})

    def check(self, issues, node, kinds, visible, top):
        if not (node.get('telephone') or node.get('email')):
            issues.add('error', node, 'telephone', 'ContactPoint needs telephone or email')


class QaPageRule(JsonLdTypeRule):
    """QAPage: always an error here (only for single-question pages where users submit answers)."""

    schema_types = frozenset({'QAPage'})

    def check(self, issues, node, kinds, visible, top):
        issues.add('error', node, '@type', 'QAPage is only for single-question pages where users submit answers')


class WebSiteSearchActionRule(JsonLdTypeRule):
    """WebSite.potentialAction: the sitelinks search box is retired (warning)."""

    schema_types = frozenset({'WebSite'})

    def check(self, issues, node, kinds, visible, top):
        if node.get('potentialAction'):
            issues.add('warning', node, 'potentialAction', 'sitelinks search box retired 2024-11; SearchAction has no effect')


class JsonLdTypeRuleRegistry:
    """Maps a node's schema.org @type set to the rules that apply, in one fixed order.

    RULES_IN_ORDER is the one place to add or reorder a rule; the order is the order issues are reported in.
    """

    RULES_IN_ORDER = (
        WebPageRule,
        WebSiteRule,
        OrganizationOrPersonRule,
        BreadcrumbListRule,
        ArticleRule,
        FaqPageRule,
        HowToRule,
        ProductOrSoftwareApplicationRule,
        RatingRule,
        CarriedAggregateRatingRule,
        VideoObjectRule,
        ImageObjectRule,
        ItemListRule,
        ContactPointRule,
        QaPageRule,
        WebSiteSearchActionRule,
    )

    def __init__(self):
        self.rules = tuple(rule_class() for rule_class in self.RULES_IN_ORDER)

    def rules_for(self, kinds, node):
        """The rules that apply to this node (its @type set `kinds`), in RULES_IN_ORDER order."""
        for rule in self.rules:
            if rule.applies_to(kinds, node):
                yield rule
