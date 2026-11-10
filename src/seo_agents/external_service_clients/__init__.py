"""Adapters for external services (every network call to a third party goes through this folder).

Folders, in reading order:
    openrouter_llm/     OpenRouter chat models: tiers, client factory, prompt caching, retries, usage, JSON replies,
                        and the ValidatedSkillWriter repair loop
    keyword_data_apis/  DataForSEO / Google Ads / Search Console / Google autocomplete / Google Trends HTTP clients
    typesafe_jev/       JevDecisionModelClient (TypeSafe Jev decision model)
    off_page_data_apis/ public web pages (robots-aware), DataForSEO Backlinks, Hunter contacts, GA4 referrals
    langfuse_tracing/   self-hosted Langfuse: the run log mirrored as one trace per run, evaluation scores published

Docker, git and GitHub live in seo_agents/docker_sandbox and seo_agents/report_publishing.
"""
