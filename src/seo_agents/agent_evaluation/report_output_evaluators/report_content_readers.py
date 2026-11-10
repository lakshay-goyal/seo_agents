"""Readers for the parts of the reports that several evaluators need (one place per report shape).

Each reader returns plain dicts / lists and, where a file can be missing or damaged, a plain-words problem:

    exploration_page_urls(run)     ({page id: url}, problem)        site_model/index.json `pages[]`
    keyword_plans(run)             ({page id: plan}, problem)       keywords/keyword_map.json `pages{}`
    onpage_page_records(run)       [(relative path, record)]        every readable onpage/pages/<id>.json
    page_changes(record)           the change proposals of one on-page page record (`changes` + `changes_more`)
    offpage_opportunities(run)     ([opportunity], problem)         offpage/opportunities.json `opportunities[]`
    ledger_entries(run)            ({entry id: entry}, problem)     offpage/ledger.json `entries{}`
    site_host(run)                 the site's own host as exploration measured it ('' when unknown)

`problem` is None when the file was read. Items of the wrong type (a string where a dict belongs) are left out, so a
caller can index the result directly; the integrity evaluator of each stage reports the wrong types.
"""

from seo_agents.agent_evaluation.report_output_evaluators.report_evaluator_helpers import (as_dict, as_list, host_of,
                                                                                           read_json_object, text_of)
from seo_agents.agent_evaluation.report_output_evaluators.report_file_locations import (KEYWORD_MAP, OFFPAGE_LEDGER,
                                                                                        OFFPAGE_OPPORTUNITIES,
                                                                                        ONPAGE_PAGE_FILES_GLOB,
                                                                                        SITE_MODEL_INDEX, SITE_MODEL_SITE)


def exploration_page_urls(run):
    """({page id: url}, None) for every page row of the site model index, or ({}, why the index is unusable)."""
    index, problem = read_json_object(run, SITE_MODEL_INDEX)
    if problem:
        return {}, problem
    rows = [row for row in as_list(index.get('pages')) if isinstance(row, dict) and text_of(row.get('id'))]
    return {row['id']: text_of(row.get('url')) for row in rows}, None


def keyword_plans(run):
    """({page id: PageKeywordPlan dict}, None), or ({}, why keyword_map.json is unusable)."""
    keyword_map, problem = read_json_object(run, KEYWORD_MAP)
    if problem:
        return {}, problem
    if not isinstance(keyword_map.get('pages'), dict):
        return {}, '`pages` is not an object'
    return {page_id: plan for page_id, plan in keyword_map['pages'].items() if isinstance(plan, dict)}, None


def onpage_page_records(run):
    """[(relative path, page record)] for every onpage/pages/<id>.json that is a readable JSON object."""
    records = []
    for relative_path in run.report_files(ONPAGE_PAGE_FILES_GLOB):
        record, problem = read_json_object(run, relative_path)
        if not problem:
            records.append((relative_path, record))
    return records


def page_changes(record):
    """Every change proposal of one on-page page record: the default view plus `changes_more`."""
    changes = as_list(record.get('changes')) + as_list(record.get('changes_more'))
    return [change for change in changes if isinstance(change, dict)]


def offpage_opportunities(run):
    """([opportunity dict], None), or ([], why opportunities.json is unusable)."""
    report, problem = read_json_object(run, OFFPAGE_OPPORTUNITIES)
    if problem:
        return [], problem
    if not isinstance(report.get('opportunities'), list):
        return [], '`opportunities` is not a list'
    return [item for item in report['opportunities'] if isinstance(item, dict)], None


def ledger_entries(run):
    """({entry id: entry dict}, None), or ({}, why ledger.json is unusable)."""
    ledger, problem = read_json_object(run, OFFPAGE_LEDGER)
    if problem:
        return {}, problem
    if not isinstance(ledger.get('entries'), dict):
        return {}, '`entries` is not an object'
    return {entry_id: entry for entry_id, entry in ledger['entries'].items() if isinstance(entry, dict)}, None


def site_host(run):
    """The site's own host from site_model/site.json: the measured canonical host, else the served base URL."""
    site, problem = read_json_object(run, SITE_MODEL_SITE)
    if problem:
        return ''
    canonical = site.get('canonical_host')
    if isinstance(canonical, dict):   # exploration_report_reader/canonical_origin.py accepts this form too
        canonical = canonical.get('value') or canonical.get('host')
    return host_of(canonical) or host_of(as_dict(site.get('serve')).get('base_url'))
