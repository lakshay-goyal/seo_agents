"""repository_summary(): the compact, byte-bounded overview of the snapshot given to the model up front.

Part of the DEPRECATED opt-in path (deprecated_llm_category_extractors/, SEO_RUN_LLM_AGENTS=1).
"""

from collections import Counter

from seo_agents.codebase_exploration.deprecated_llm_category_extractors.langchain_repository_tools.tool_output_budget import OUTPUT_BYTES, encoded_size


def repository_summary(snapshot, context):
    roles = Counter(role for r in snapshot.get('inventory', []) for role in r.get('roles', []))
    # No all-path/all-asset dump. Full inventories remain available through tools.
    summary = {'snapshot_sha256': snapshot['sha256'], 'source_files': len(snapshot['files']),
            'asset_files': len(snapshot['assets']), 'candidate_roles': dict(roles),
            'packages': [{key: p.get(key) for key in ('file', 'root', 'frameworks')} for p in context['packages'][:12]],
            'package_count': len(context['packages']),
            'context_records': len(context['records']), 'parse_errors': len(context['parse_errors']),
            'coverage': snapshot.get('coverage', {}),
            'tools': 'list_files, read, grep, query_index, find_definition, resolve_import, list_routes, write_file, edit_file, test_script'}
    while encoded_size(summary) > OUTPUT_BYTES and summary['packages']:
        summary['packages'].pop()
    return summary
