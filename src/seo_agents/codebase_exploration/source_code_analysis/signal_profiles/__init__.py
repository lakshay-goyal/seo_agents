"""Signal profiles: apply the declarative regex profiles that most SEO signal collectors are built on.

    signal_profile_runner.py   SignalProfileRunner: load shared/config/signal_profiles/profiles/<name>.json, validate
                               it, and match its signals against a SourceIndex (records per file, gaps)
    source_comment_ranges.py   comment_ranges() / in_comment(): comment spans per language family
                               (COMMENT_SYNTAX_RULES_IN_PRIORITY_ORDER), so `exclude_comments` signals skip comments
"""
