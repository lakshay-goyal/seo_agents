"""Reject invalid reports and non-repeatable extraction (validation of what a sandboxed extractor script returned).

Running the script lives in sandboxed_script/extraction_script_sandbox_runner.py (execute_script) and shaping the
element index handed to it in sandboxed_script/compact_element_index_payload.py (compact_index);
verify_and_extract() runs the script twice through execute_script and validates both results here.

Per-category page checks live in CATEGORY_OBSERVATION_RULES_IN_PRIORITY_ORDER (content, page_structure,
internal_links, metadata, media, urls, eeat: the rule whose category matches runs; an unknown category has no extra
checks). validate_observations() walks the pages with ContentSourceRelationshipValidator (content_sources files,
lines and JSON pointers) and EvidenceLocationValidator (every evidence record's file / line / source_id + grounding).
Part of the DEPRECATED opt-in path (SEO_RUN_LLM_AGENTS=1).
"""

from collections.abc import Callable
from dataclasses import dataclass
import hashlib
import html
import json
import re
from pathlib import PurePosixPath

from seo_agents.codebase_exploration.deprecated_llm_category_extractors.sandboxed_script.compact_element_index_payload import compact_index
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.sandboxed_script.extraction_script_sandbox_runner import execute_script
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.source_context import strict_json
from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.source_index import resolve_pointer
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.report_contracts import validate_report
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule


class ObservationValidationError(ValueError):
    """Bounded field-level feedback, without dumping extracted client content."""
    def __init__(self, issues):
        self.issues = issues
        super().__init__('Invalid observations: ' + json.dumps(issues, ensure_ascii=True))


GROUNDED_FIELDS = ('text', 'href', 'src', 'alt', 'anchor_text', 'title', 'content')
VALUE_ORIGINS = {'expression', 'data', 'i18n', 'prop'}
GROUNDING_WINDOW = 3
GROUNDING_HINT = ('Cite the line where this literal value appears (±3 lines), or mark value_origin '
                  '(expression|data|i18n|prop) with an origin_ref that resolves: a data/i18n record id (d_...), '
                  'an element id (e_...), {file, pointer} for JSON data or {i18n_key}. Never cite an unrelated line.')


def alnum(value, strip_tags=False):
    """Normalised comparison form: unescaped, casefolded word characters only (optionally tag-free)."""
    if strip_tags:
        value = re.sub(r'<[^>]*>', ' ', value)
    return re.sub(r'[\W_]+', '', html.unescape(value).casefold())


class Grounding:
    """Checks that cited observation values exist at (or are supplied to) their cited source location."""

    def __init__(self, snapshot, index=None):
        self.files = snapshot['files']
        self.snapshot = snapshot
        self._index = index
        self._windows = {}
        self._json = {}

    @property
    def index(self):
        if self._index is None:
            from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.element_index_builder import build_element_index
            self._index = build_element_index(self.snapshot)
        return self._index

    def window(self, file, line):
        key = (file, line)
        if key not in self._windows:
            lines = self.files[file].splitlines()
            low, high = max(0, line - 1 - GROUNDING_WINDOW), line + GROUNDING_WINDOW
            text = ' '.join(lines[low:high])
            self._windows[key] = (alnum(text), alnum(text, strip_tags=True))
        return self._windows[key]

    def origin_resolves(self, record):
        ref = record.get('origin_ref')
        if record.get('value_origin') not in VALUE_ORIGINS or ref in (None, '', {}):
            return False
        if isinstance(ref, str):
            if ref.startswith('d_'):
                return any(item['id'] == ref for item in self.index.get('data', []))
            if ref.startswith('e_'):
                return any(item['id'] == ref for item in self.index.get('elements', []))
            return ref in self.index.get('i18n', {})
        if isinstance(ref, dict):
            if isinstance(ref.get('i18n_key'), str):
                return ref['i18n_key'] in self.index.get('i18n', {})
            file = ref.get('file')
            if not isinstance(file, str) or file not in self.files:
                return False
            if isinstance(ref.get('pointer'), str) and ref['pointer'].startswith('/'):
                try:
                    if file not in self._json:
                        self._json[file] = strict_json(self.files[file])
                    resolve_pointer(self._json[file], ref['pointer'])
                    return True
                except (ValueError, KeyError, IndexError, TypeError, RecursionError):
                    return any(item['file'] == file and item['pointer'] == ref['pointer'] for item in self.index.get('data', []))
            line = ref.get('line')
            return type(line) is int and 1 <= line <= len(self.files[file].splitlines())
        return False

    def check(self, record, pointer, issues):
        file, line = record.get('file'), record.get('line')
        if not isinstance(file, str) or file not in self.files or type(line) is not int:
            return
        for field in GROUNDED_FIELDS:
            value = record.get(field)
            if not isinstance(value, str):
                continue
            needle = alnum(value)[:60]
            if not needle or any(needle in window for window in self.window(file, line)):
                continue
            if self.origin_resolves(record):
                continue
            issues.append({'pointer': pointer + '/' + field, 'file': file[:180], 'line': line, 'field': field,
                           'problem': 'value not found within ±3 lines of the cited location', 'hint': GROUNDING_HINT})
            return


def require_observation_records(items, required, pointer, hint=None):
    """Every item is an observation object with the `required` fields (at most 4 issues reported)."""
    hint = hint or 'Return observation objects with the required fields and source locations.'
    if not isinstance(items, list):
        raise ObservationValidationError([{'pointer': pointer, 'expected': 'list of observation objects',
            'actual_type': type(items).__name__, 'hint': hint}])
    issues = []
    for index, item in enumerate(items):
        if not isinstance(item, dict) or not required <= set(item):
            issue = {'pointer': f'{pointer}/{index}', 'expected': 'observation object',
                     'actual_type': type(item).__name__, 'hint': hint}
            if isinstance(item, dict):
                issue['missing_fields'] = sorted(required - set(item))
            else:
                issue['required_fields'] = sorted(required)
            issues.append(issue)
            if len(issues) == 4:
                break
    if issues:
        raise ObservationValidationError(issues)


SOURCE_LOCATION_FIELDS = frozenset({'file', 'line', 'source_id'})


def _check_content_observations(page, page_index, pointer):
    ref = SOURCE_LOCATION_FIELDS
    require_observation_records(page['blocks'], ref | {'text', 'tag', 'section'}, pointer + '/blocks')
    issues = []
    for block_index, block in enumerate(page['blocks']):
        for field in ('text', 'tag', 'section'):
            if not isinstance(block[field], str):
                hints = {'text': 'Extract literal text only. Keep unresolved data in coverage limitations; do not stringify objects or null.',
                         'tag': 'Use the literal element tag or a documented source-text label.',
                         'section': 'Use a semantic tag string (for example main or nav); use body when no semantic parent is established. Store hierarchy objects in sections/section_id, not section.'}
                issues.append({'pointer': f'/pages/{page_index}/blocks/{block_index}/{field}',
                    'expected': 'string', 'actual_type': type(block[field]).__name__,
                    'file': str(block.get('file', ''))[:180], 'line': block.get('line'),
                    'hint': hints[field]})
                if len(issues) == 4:
                    break
        if len(issues) == 4:
            break
    if issues:
        raise ObservationValidationError(issues)
    if type(page['word_count']) is not int or page['word_count'] != sum(len(b['text'].split()) for b in page['blocks']):
        raise ValueError('Content word_count must match extracted blocks')
    for field in ('link_refs', 'media_refs'):
        require_observation_records(page[field], {'source_id', 'report'}, pointer + '/' + field)


def _check_page_structure_observations(page, page_index, pointer):
    ref = SOURCE_LOCATION_FIELDS
    require_observation_records(page['headings'], ref | {'level', 'text'}, pointer + '/headings')
    if any(type(h['level']) is not int or not 1 <= h['level'] <= 6 for h in page['headings']):
        raise ValueError('Heading levels must be integers from 1 to 6')
    if any(not isinstance(h['text'], str) for h in page['headings']):
        raise ValueError('Heading text must be a string')
    require_observation_records(page['landmarks'], ref | {'landmarks'}, pointer + '/landmarks')


def _check_internal_links_observations(page, page_index, pointer):
    ref = SOURCE_LOCATION_FIELDS
    require_observation_records(page['links'], ref | {'href', 'anchor_text', 'target_url', 'kind', 'rel', 'target'}, pointer + '/links')
    for link in page['links']:
        if not all(isinstance(link[key], str) for key in ('href', 'anchor_text', 'target_url', 'kind')):
            raise ValueError('Link destinations and labels must be strings')


def _check_metadata_observations(page, page_index, pointer):
    ref = SOURCE_LOCATION_FIELDS
    require_observation_records(page['declarations'], ref, pointer + '/declarations')
    for declaration in page['declarations']:
        for key in ('title', 'description', 'name', 'property', 'content', 'href'):
            if declaration.get(key) is not None and not isinstance(declaration[key], str):
                raise ValueError('Metadata literal values must be strings or null')
    if not isinstance(page['inheritance_note'], str):
        raise ValueError('Metadata inheritance_note must be a string')


def _check_media_observations(page, page_index, pointer):
    ref = SOURCE_LOCATION_FIELDS
    require_observation_records(page['items'], ref | {'kind', 'src', 'size_review'}, pointer + '/items')


def _check_urls_observations(page, page_index, pointer):
    ref = SOURCE_LOCATION_FIELDS
    if type(page['depth']) is not int or page['depth'] < 0:
        raise ValueError('URL depth must be a nonnegative integer')
    require_observation_records(page['query_links'], ref | {'href', 'target_url'}, pointer + '/query_links')


def _check_eeat_observations(page, page_index, pointer):
    ref = SOURCE_LOCATION_FIELDS
    require_observation_records(page['signals'], {'signal', 'status', 'evidence'}, pointer + '/signals')
    evidence_hint = ('Use source-backed objects with file, line, source_id and literal text. '
                     'For not_observed_in_static_content use evidence=[]; put absence explanations '
                     'in interpretation or coverage.limitations. Never fabricate source locations.')
    for signal_index, signal in enumerate(page['signals']):
        evidence_pointer = f'{pointer}/signals/{signal_index}/evidence'
        if (not isinstance(signal['signal'], str) or signal['status'] not in
                {'candidate_evidence', 'not_observed_in_static_content'}):
            raise ValueError('Invalid candidate signal name or status')
        require_observation_records(signal['evidence'], ref | {'text'}, evidence_pointer, evidence_hint)
        for evidence_index, item in enumerate(signal['evidence']):
            if not isinstance(item['text'], str):
                raise ObservationValidationError([{'pointer': f'{evidence_pointer}/{evidence_index}/text',
                    'expected': 'string', 'actual_type': type(item['text']).__name__, 'hint': evidence_hint}])
    require_observation_records(page['trust_links'], ref | {'href'}, pointer + '/trust_links')
    require_observation_records(page['citations'], ref | {'href'}, pointer + '/citations')
    if not isinstance(page['interpretation'], str):
        raise ValueError('E-E-A-T interpretation must be a string')


@dataclass(frozen=True)
class CategoryObservationRule:
    """One report category's page-level observation checks.

    matches(category) -> truthy for the covered category; apply(page, page_index, pointer) raises on a bad page."""

    name: str
    matches: Callable[[str], object]
    apply: Callable[[dict, int, str], None]


CATEGORY_OBSERVATION_RULES_IN_PRIORITY_ORDER = (
    CategoryObservationRule('content', matches=lambda category: category == 'content', apply=_check_content_observations),
    CategoryObservationRule('page_structure', matches=lambda category: category == 'page_structure',
                            apply=_check_page_structure_observations),
    CategoryObservationRule('internal_links', matches=lambda category: category == 'internal_links',
                            apply=_check_internal_links_observations),
    CategoryObservationRule('metadata', matches=lambda category: category == 'metadata', apply=_check_metadata_observations),
    CategoryObservationRule('media', matches=lambda category: category == 'media', apply=_check_media_observations),
    CategoryObservationRule('urls', matches=lambda category: category == 'urls', apply=_check_urls_observations),
    CategoryObservationRule('eeat', matches=lambda category: category == 'eeat', apply=_check_eeat_observations),
)


class ContentSourceRelationshipValidator:
    """Checks a page's `content_sources` relationships against the captured files.

    Each relationship with a `file` must name a captured file (in-range `line`, nonempty `source_id` when given);
    its JSON `pointer` is resolved in .json files (parsed once per file, cached) and every item gets a
    `pointer_validation` verdict. validate() returns True when some selector is unverified or unresolvable."""

    def __init__(self, files):
        self.files = files
        self.json_documents = {}

    def validate(self, items, page_index):
        unresolved = False
        for index, item in enumerate(items):
            location = f'/pages/{page_index}/content_sources/{index}'
            if not isinstance(item, dict):
                raise ValueError(location + ': expected a source relationship object')
            if 'file' not in item:
                continue  # External source intentions are not local-file observations.
            self._check_file_line_and_source_id(item, location)
            if 'pointer' not in item:
                continue  # A captured file itself is a valid relationship target.
            if self._record_pointer_validation(item, location):
                unresolved = True
        return unresolved

    def _check_file_line_and_source_id(self, item, location):
        files = self.files
        file = item['file']
        if not isinstance(file, str) or file not in files:
            raise ValueError(location + '/file: relationship must reference a captured source file')
        line = item.get('line')
        if line is not None and (type(line) is not int or not 1 <= line <= len(files[file].splitlines())):
            raise ValueError(location + '/line: expected an in-range source line when provided')
        if item.get('source_id') is not None and (not isinstance(item['source_id'], str) or not item['source_id']):
            raise ValueError(location + '/source_id: expected a nonempty string when provided')

    def _record_pointer_validation(self, item, location):
        """Set item['pointer_validation'] (and pointer_error); True when the selector is unverified or unresolvable."""
        file, pointer = item['file'], item['pointer']
        if not isinstance(pointer, str) or pointer and not pointer.startswith('/') or re.search(r'~(?:[^01]|$)', pointer):
            raise ValueError(location + '/pointer: expected a valid JSON pointer')
        if not pointer:
            item['pointer_validation'] = 'file-reference'
            return False  # Empty pointer denotes the source file, including a template.
        if PurePosixPath(file).suffix.lower() != '.json':
            item['pointer_validation'] = 'unverified-source-selector'
            return True
        try:
            if file not in self.json_documents:
                self.json_documents[file] = strict_json(self.files[file])
            resolve_pointer(self.json_documents[file], pointer)
            item['pointer_validation'] = 'resolved-json-pointer'
        except (ValueError, KeyError, IndexError, TypeError, RecursionError) as error:
            item['pointer_validation'] = 'invalid-or-unresolvable-json-pointer'
            item['pointer_error'] = type(error).__name__
            return True
        return False


class EvidenceLocationValidator:
    """Checks every evidence record (any dict with a `file`) in a page: a captured file, an in-range line and a
    stable source_id; values are grounded against the cited source (Grounding) until four failures are collected
    in `ungrounded`. Line counts are cached per file. coverage / origin_ref and the page's content_sources are skipped."""

    def __init__(self, files, grounder):
        self.files = files
        self.grounder = grounder
        self.line_counts = {}
        self.ungrounded = []

    def validate(self, value, *, page_root=False, pointer=''):
        if isinstance(value, list):
            for index, item in enumerate(value):
                self.validate(item, pointer=pointer + '/' + str(index))
        elif isinstance(value, dict):
            if 'file' in value:
                self._check_evidence_record(value, pointer)
            for key, child in value.items():
                if key in {'coverage', 'origin_ref'} or page_root and key == 'content_sources':
                    continue
                if isinstance(child, (list, dict)):
                    self.validate(child, pointer=pointer + '/' + key)

    def _check_evidence_record(self, value, pointer):
        files = self.files
        file = value['file']
        if not isinstance(file, str) or file not in files:
            raise ValueError('Evidence references an unknown source file')
        if file not in self.line_counts:
            self.line_counts[file] = len(files[file].splitlines())
        line = value.get('line')
        if (type(line) is not int or not 1 <= line <= self.line_counts[file]
                or not isinstance(value.get('source_id'), str) or not value['source_id']):
            raise ValueError('Evidence requires an in-range line and stable source_id')
        if self.grounder is not None and len(self.ungrounded) < 4:
            self.grounder.check(value, pointer, self.ungrounded)


def _check_page_identity_and_coverage(page, files, identities):
    """A captured template, a unique (url, template), a boolean is_dynamic and honest static coverage."""
    if not isinstance(page['template'], str) or page['template'] not in files or PurePosixPath(page['template']).is_absolute():
        raise ValueError('Page template must reference a captured source file')
    identity = (page['url'], page['template'])
    if identity in identities:
        raise ValueError('Duplicate page identity')
    identities.add(identity)
    if type(page['is_dynamic']) is not bool:
        raise ValueError('is_dynamic must be a boolean')
    coverage = page['coverage']
    if (coverage.get('complete') is not False or not isinstance(coverage.get('limitations'), list)
            or not coverage['limitations']):
        raise ValueError('Static coverage requires complete=false and explicit limitations')


UNVERIFIED_CONTENT_SOURCE_LIMITATION = ('Some content-source selectors are unverified or invalid; inspect content_sources.pointer_validation. '
                                        'They are not verified observation locations.')


def validate_observations(category, report, snapshot, *, index=None, grounding=True):
    """Validate a category report's pages against the snapshot, page by page: identity and coverage, content-source
    relationships, the category's observation rule, then every evidence location. Raises on the first bad page."""
    validate_report(category, report)
    grounder = Grounding(snapshot, index) if grounding else None
    files = snapshot['files']
    if not report['pages']:
        raise ValueError('No pages discovered; investigate entry points instead of accepting an empty inventory')
    identities = set()
    relationship_validator = ContentSourceRelationshipValidator(files)
    evidence_validator = EvidenceLocationValidator(files, grounder)
    for page_index, page in enumerate(report['pages']):
        pointer = f'/pages/{page_index}'
        _check_page_identity_and_coverage(page, files, identities)
        coverage = page['coverage']
        if relationship_validator.validate(page.get('content_sources', []), page_index):
            if UNVERIFIED_CONTENT_SOURCE_LIMITATION not in coverage['limitations']:
                coverage['limitations'].append(UNVERIFIED_CONTENT_SOURCE_LIMITATION)
        rule = first_matching_rule(CATEGORY_OBSERVATION_RULES_IN_PRIORITY_ORDER, category)
        if rule:
            rule.apply(page, page_index, pointer)
        evidence_validator.validate(page, page_root=True, pointer=pointer)
    if evidence_validator.ungrounded:
        raise ObservationValidationError(evidence_validator.ungrounded[:4])
    json.dumps(report, allow_nan=False)
    return report


def record_key(item):
    if isinstance(item, dict):
        column = item.get('column', item.get('col'))
        return (0, str(item.get('file', '')), item.get('line') if type(item.get('line')) is int else -1,
                column if type(column) is int else -1, str(item.get('source_id', '')),
                json.dumps(item, sort_keys=True, ensure_ascii=False, default=str))
    return (1, '', -1, -1, '', json.dumps(item, sort_keys=True, ensure_ascii=False, default=str))


def canonical(value):
    """Order-independent form: source-located records sorted by (file, line, column, source_id)."""
    if isinstance(value, dict):
        return {key: canonical(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        items = [canonical(item) for item in value]
        if items and all(isinstance(item, dict) and ('file' in item or 'source_id' in item) for item in items):
            return sorted(items, key=record_key)
        return items
    return value


def verify_and_extract(category, source, snapshot, *, routes=None, index=None, compact=None):
    """Trial first; only then run the verified script and accept the same output (up to record order)."""
    compact = compact if compact is not None else (compact_index(index) if index else None)
    trial = validate_observations(category, execute_script(source, snapshot, routes=routes, index=compact), snapshot, index=index)
    result = validate_observations(category, execute_script(source, snapshot, routes=routes, index=compact), snapshot, index=index)
    if result != trial:
        if canonical(result) != canonical(trial):
            raise ValueError('Extractor results changed between verification and extraction')
        result = canonical(result)
        result['extraction']['record_order'] = 'canonicalised to source order (file, line, column); run order was not repeatable'
    result['extraction'].update(
        mode='static-source', engine='skill-guided-agent', verification='passed',
        script_sha256=hashlib.sha256(source.encode()).hexdigest(),
        snapshot_sha256=snapshot['sha256'],
        snapshot_limitations=snapshot['limitations'],
        grounding='values checked within ±3 lines of cited source or via resolved value_origin/origin_ref',
    )
    return result
