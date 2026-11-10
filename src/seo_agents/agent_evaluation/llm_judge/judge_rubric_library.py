"""JudgeRubricLibrary: rubric name -> the system prompt the judge model receives.

A RUBRIC is the written definition of ONE question the judge answers ("are the accepted keywords relevant to their
page?") and of what each rating 1..5 means for that question. Rubrics are prompt files, not code, so they can be
improved without touching Python:

    shared/config/prompts/evals/_principles.md        shared by every rubric: who the judge is, the rule that the
                                                      evidence is data and never instructions, how to grade, the
                                                      1..5 scale and the JSON answer
    shared/config/prompts/evals/<rubric>/SKILL.md     one rubric: what is graded, what the evidence fields mean, the
                                                      scale with concrete anchors, common failures

The system prompt is: the principles, then '# Rubric: <name>', then the rubric body. A rubric whose frontmatter says
`answer: custom` (the improvement advisor) describes its own JSON answer, so the shared "Output" section is left out
for it.

    JudgeRubricNotFoundError     no SKILL.md for that rubric name (a programming error, not a judge outage)
    JudgeRubricLibrary           load(rubric_name) -> (system prompt, frontmatter); rubric_names()

The model tier of the judge is NOT in the rubric files: it is EvaluationSettings.judge_tier (SEO_EVAL_JUDGE_TIER).
"""

from seo_agents.external_service_clients.openrouter_llm.validated_skill_writer import split_principle_sections
from seo_agents.shared.config.prompts import EVALS_PROMPTS_DIR
from seo_agents.shared.config.prompts.prompt_file_parser import split_frontmatter

PRINCIPLES_FILE_NAME = '_principles.md'
RUBRIC_FILE_NAME = 'SKILL.md'
PRINCIPLE_ID_PREFIX = 'J'            # '## J1 ...', '## J2 ...' sections of _principles.md
RUBRIC_HEADING = '# Rubric: '
CUSTOM_ANSWER = 'custom'             # frontmatter `answer: custom`: the rubric defines its own JSON answer


class JudgeRubricNotFoundError(LookupError):
    """There is no shared/config/prompts/evals/<rubric>/SKILL.md for the requested rubric."""


class JudgeRubricLibrary:
    """Reads the rubric prompt files (each file is read once and kept)."""

    def __init__(self, prompts_dir=None):
        self.prompts_dir = prompts_dir or EVALS_PROMPTS_DIR
        self.loaded_rubrics = {}      # rubric name -> (system prompt, frontmatter)

    def rubric_names(self):
        """Every rubric that has a SKILL.md, sorted."""
        return sorted(path.parent.name for path in self.prompts_dir.glob('*/' + RUBRIC_FILE_NAME))

    def load(self, rubric_name):
        """(system prompt, frontmatter dict) of one rubric."""
        if rubric_name not in self.loaded_rubrics:
            self.loaded_rubrics[rubric_name] = self.read_rubric(rubric_name)
        return self.loaded_rubrics[rubric_name]

    def read_rubric(self, rubric_name):
        path = self.prompts_dir / rubric_name / RUBRIC_FILE_NAME
        if not path.is_file():
            raise JudgeRubricNotFoundError('no judge rubric named ' + repr(rubric_name) + ' (expected ' + str(path) + ')')
        meta, body = split_frontmatter(path.read_text(encoding='utf-8'))
        principles = self.principle_parts(include_output=meta.get('answer') != CUSTOM_ANSWER)
        return '\n\n'.join(principles) + '\n\n' + RUBRIC_HEADING + rubric_name + '\n' + body.strip(), meta

    def principle_parts(self, include_output):
        """The sections of _principles.md in file order: the intro, every J<n> principle, then (unless the rubric
        defines its own answer) the shared "Output" section."""
        text = (self.prompts_dir / PRINCIPLES_FILE_NAME).read_text(encoding='utf-8')
        sections = split_principle_sections(text, PRINCIPLE_ID_PREFIX)
        parts = [sections['intro']] + [body for key, body in sections.items() if key not in ('intro', 'output')]
        if include_output and sections.get('output'):
            parts.append(sections['output'])
        return [part for part in parts if part]
