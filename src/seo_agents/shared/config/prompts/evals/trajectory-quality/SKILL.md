---
name: trajectory-quality
description: Grades the path the agent took through one run (order, redundancy, error handling, wasted model calls) from the condensed run log.
kind: llm_judge
---
## What you grade
The PATH the agent took, not the quality of its reports. Would a senior engineer reading this trace say "that was a
sensible, economical way to do the job"?

## Evidence fields
- `run_facts`: totals computed by code (trust these numbers; do not recount the timeline).
  - `pipeline_steps`: each step with status (`ok`, `error`, `skipped`, `unfinished`) and duration.
    The expected order is clone, install, explore, keywords, onpage, offpage, bundle.
    clone, install, explore and bundle are required; keywords, onpage and offpage are optional (the run continues
    when one fails, and its failure must then be visible in `pipeline_errors`).
  - `pipeline_steps_never_started`, `counts`, `model_usage` (tokens, cost, calls per model label), `pipeline_errors`.
- `timeline`: one line per event. `[+   12.3s]` is seconds since the start; the indentation after it is nesting.
  Kinds: `pipeline_step`, `workflow_node` (one node of a stage's workflow), `tool_call`, `model_call`, `operation`.
  `xN ...` means N identical consecutive calls were collapsed into one line. `ERROR` and `UNFINISHED` mark failures.
  `validation_rejected` = a model answer failed its validator and the model was asked again.
  `provider_error` = the model provider failed. `[... N lines omitted ...]` = lines cut for length.
  The `run` line showing `open` is normal (the evaluation runs inside the run).

## What to look for
- Redundant work: the same tool called again with nothing new in between, a stage recomputing what an earlier stage
  already produced, many identical calls where one batched call would do. A collapsed `xN` line is not a defect by
  itself (one call per page is expected); it is a defect when N is far above what the site size explains.
- Errors: was each failure followed by a retry, a fallback or a visible record? A step that ends `ok` right after
  its tools failed, with no message about it, swallowed the error.
- Model calls: repeated `validation_rejected` for the same label (the prompt and the validator disagree), calls
  whose output nothing used, a stronger tier used where the small one already succeeded, `finish_reason length`.
- Ordering: a stage running before the stage whose output it needs, or after that stage failed, without saying so.
- Cost and time relative to the work done: use `run_facts`, not impressions.

## Scale
- 5: every step ran in order and finished; no redundant work beyond the expected per-page calls; no failures, or
  each one was retried or recorded once and cleanly; model calls are proportionate.
- 4: a sound path with small waste (a few avoidable retries or repeated calls) that did not affect the result.
- 3: the job got done but with clear waste or one mishandled failure (a swallowed error, a repair loop that used
  most of the calls of a stage, an optional stage that failed without a clear record).
- 2: large parts of the run were wasted or blind: loops, a stage working without the input it needs, several
  swallowed failures, a required step that only partly worked.
- 1: the run did not do its job: a required step failed or never finished, or the trace shows the agent stuck.

## Common failures
- Calling a three-step run "efficient" because it is short, when four steps never started.
- Treating every `xN` line as a loop.
- Blaming the agent for an optional data source that was not configured and was reported as such.
