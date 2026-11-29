"""The schema.org / Google vocabulary the JSON-LD code shares: type families, property groups, value patterns,
and the small text helpers (types_of, is_ref, lowercase_unicode_words_without_tags, plain_text) used by facts, node builders and validation."""

from __future__ import annotations

import re

CONTEXT = 'https://schema.org'
SCHEMA_ORG_WEB_PAGE_TYPES = {'WebPage', 'ItemPage', 'AboutPage', 'ContactPage', 'CollectionPage', 'ProfilePage', 'FAQPage', 'QAPage',
                             'SearchResultsPage', 'CheckoutPage', 'MedicalWebPage', 'RealEstateListing'}
ARTICLE_TYPES = {'Article', 'BlogPosting', 'NewsArticle', 'TechArticle', 'Report', 'ScholarlyArticle'}
SOFTWARE_TYPES = {'SoftwareApplication', 'WebApplication', 'MobileApplication', 'VideoGame'}
REVIEWABLE = {'Book', 'Course', 'CreativeWorkSeason', 'CreativeWorkSeries', 'Episode', 'Event', 'Game', 'HowTo',
              'LocalBusiness', 'MediaObject', 'Movie', 'MusicPlaylist', 'MusicRecording', 'Organization', 'Product',
              'Recipe'} | SOFTWARE_TYPES
APP_CATEGORIES = {'GameApplication', 'SocialNetworkingApplication', 'TravelApplication', 'ShoppingApplication',
                  'SportsApplication', 'LifestyleApplication', 'BusinessApplication', 'DesignApplication',
                  'DeveloperApplication', 'DriverApplication', 'EducationalApplication', 'HealthApplication',
                  'FinanceApplication', 'SecurityApplication', 'BrowserApplication', 'CommunicationApplication',
                  'DesktopEnhancementApplication', 'EntertainmentApplication', 'MultimediaApplication', 'HomeApplication',
                  'UtilitiesApplication', 'ReferenceApplication'}
AVAILABILITY = {'https://schema.org/' + a for a in ('BackOrder', 'Discontinued', 'InStock', 'InStoreOnly',
                                                    'LimitedAvailability', 'OnlineOnly', 'OutOfStock', 'PreOrder',
                                                    'PreSale', 'SoldOut')}
CURRENCIES = {'USD', 'EUR', 'GBP', 'INR', 'JPY', 'CNY', 'AUD', 'CAD', 'CHF', 'SEK', 'NOK', 'DKK', 'PLN', 'BRL', 'MXN',
              'SGD', 'HKD', 'NZD', 'ZAR', 'AED', 'SAR', 'KRW', 'TRY', 'ILS', 'RUB', 'IDR', 'THB', 'MYR', 'PHP', 'VND',
              'CZK', 'HUF', 'RON', 'NGN', 'EGP', 'PKR', 'BDT', 'ARS', 'CLP', 'COP', 'PEN', 'TWD', 'UAH', 'KES'}

KNOWN_BY_LOWER = {t.lower(): t for t in SCHEMA_ORG_WEB_PAGE_TYPES | ARTICLE_TYPES | REVIEWABLE | {
    'WebSite', 'Person', 'BreadcrumbList', 'ListItem', 'ItemList', 'Question', 'Answer', 'HowToStep', 'HowToSection',
    'HowToSupply', 'HowToTool', 'Offer', 'AggregateOffer', 'AggregateRating', 'Rating', 'Review', 'Brand', 'ImageObject',
    'VideoObject', 'ContactPoint', 'PostalAddress', 'Place', 'UnitPriceSpecification', 'QuantitativeValue', 'Thing'}}

URL_PROPS = {'url', 'item', 'contentUrl', 'thumbnailUrl', 'embedUrl', 'sameAs', 'logo', 'image', 'mainEntityOfPage',
             'primaryImageOfPage', 'acquireLicensePage', 'license'}
DATE_PROPS = {'datePublished', 'dateModified', 'dateCreated', 'uploadDate', 'priceValidUntil', 'validFrom', 'startDate',
              'endDate'}
TEXT_PROPS = {'name', 'headline', 'description', 'text', 'caption', 'alternativeHeadline', 'jobTitle', 'articleSection'}
HEADLINE_MAX = 110
ISO_8601_DATE_OR_DATETIME = re.compile(r'^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])(T([01]\d|2[0-3]):[0-5]\d(:[0-5]\d(\.\d+)?)?'
                                       r'(Z|[+-]([01]\d|2[0-3]):?[0-5]\d)?)?$')
ABS_URL = re.compile(r'^https?://[^\s/?#]+\.[^\s/?#]+[^\s]*$|^https?://(?:localhost|127\.0\.0\.1)(?::\d+)?(?:/[^\s]*)?$')
PRICE = re.compile(r'^\d+(\.\d{1,4})?$')
ANY_HTML_TAG = re.compile(r'</?[a-zA-Z][^>]*>')
UNFILLED_TEMPLATE_PLACEHOLDER = re.compile(r'\[(?:VERIFY|TODO|TBD|S\d+)\b[^\]]*\]|\{\{|\}\}|lorem ipsum', re.I)
THIRD_PARTY_REVIEWS = re.compile(r'(?i)\b(g2|capterra|trustpilot|gartner|trustradius|getapp|software ?advice|'
                                 r'google reviews?|yelp|app store|play store|product ?hunt|clutch)\b')


def types_of(node):
    t = node.get('@type') if isinstance(node, dict) else None
    return set(t) if isinstance(t, list) else ({t} if isinstance(t, str) else set())


def is_ref(value):
    return isinstance(value, dict) and set(value) == {'@id'}


def lowercase_unicode_words_without_tags(text):
    """HTML tags stripped, lowercased, only unicode word characters and % $ . + kept, whitespace collapsed."""
    return re.sub(r'\s+', ' ', re.sub(r'[^\w%$.+ ]+', ' ', ANY_HTML_TAG.sub(' ', str(text or '')).lower())).strip()


def plain_text(text):
    """Text safe for JSON-LD: no HTML tags, no [S#]/[VERIFY] markers, single spaces."""
    text = ANY_HTML_TAG.sub('', str(text or ''))
    text = re.sub(r'\s*\[(?:S\d+(?:\s*,\s*S\d+)*|\d+)\]', '', text)
    return re.sub(r'\s+', ' ', text).strip()
