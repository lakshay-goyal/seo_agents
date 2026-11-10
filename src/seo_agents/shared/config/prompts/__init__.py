"""Every system prompt / skill text sent to a model lives under this folder (the *_PROMPTS_DIR constants point here).

    legacy_extractors/  contract-common.md + one SKILL.md per legacy LLM category extractor
    gap_workers/        one SKILL.md per gap-worker task (attribute-value, explain-computed, ...)
    onpage/             _principles.md + one SKILL.md per on-page checklist item
    keyword_research/   _principles.md + one SKILL.md per keyword-research generator task (business-profile, ...)
    offpage/            _principles.md + outreach-draft/SKILL.md (off-page outreach drafts)
    evals/              _principles.md + one SKILL.md per LLM-judge rubric (agent_evaluation/llm_judge); the model
                        that GRADES the agent reads these, the agent itself never does
    system_prompts.py   prompts that are built in code (role lines, repair / validator feedback turns)
    prompt_file_parser.py  read `---` frontmatter + body from a SKILL.md / prompt file
"""

from pathlib import Path

PROMPTS_DIR = Path(__file__).parent
LEGACY_EXTRACTOR_PROMPTS_DIR = PROMPTS_DIR / 'legacy_extractors'
GAP_WORKER_PROMPTS_DIR = PROMPTS_DIR / 'gap_workers'
ONPAGE_PROMPTS_DIR = PROMPTS_DIR / 'onpage'
KEYWORD_RESEARCH_PROMPTS_DIR = PROMPTS_DIR / 'keyword_research'
OFFPAGE_PROMPTS_DIR = PROMPTS_DIR / 'offpage'
EVALS_PROMPTS_DIR = PROMPTS_DIR / 'evals'
