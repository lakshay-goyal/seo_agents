"""The exploration data contract both sides of the seo_reports/ seam import: codebase_exploration writes it, the
exploration_report_reader (and through it every later stage) reads it.

    page_field_record.py     the FIELD RECORD {value, method, edit, confidence} and EDIT REFERENCE of a page record,
                             their vocabulary (methods, edit kinds) and the exploration shard FACT translation
    exploration_signals.py   ExplorationSignals: the SEO signal collectors' results handed to the site model;
                             SiteSignalSummary: their summary in site.json (`deterministic_signals`) as later stages
                             read it; the collector names read across the seam

Imports nothing else from seo_agents.
"""
