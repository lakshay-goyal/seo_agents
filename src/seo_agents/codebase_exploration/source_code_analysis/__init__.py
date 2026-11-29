"""Source code analysis: the bottom layer that reads the repository snapshot (no model, no network).

Every tool class here is listed in shared/config/agent_tool_registry.py. Read in this order:
    repository_snapshot/   capture the bounded snapshot, line-addressable SourceIndex, framework fingerprint,
                           project profile, hosting config parsing
    source_parsing/        ElementIndexBuilder (framework-agnostic element index), SafeXmlParser
    signal_profiles/       SignalProfileRunner: applies shared/config/signal_profiles/profiles/<name>.json regexes
    route_discovery/       framework route adapters (per-stack URL rules) and the generic routes-profile discovery
    page_content/          page inventory, keyword extraction, robots.txt / sitemap parsing, local asset probing
    source_text_scanning/  character scanners shared by the layers above: SourceTextCursor, BalancedBracketScanner,
                           StartTagEndScanner, BracketBlockEndScanner, JsObjectLiteralToJsonConverter
"""
