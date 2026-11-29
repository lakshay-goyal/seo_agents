---
name: error-recovery
description: Grades how the agent reacted to each failure of the run (retry, fallback, honest record, or a swallowed error).
kind: llm_judge
---
## What you grade
Failures happen to every agent: a website times out, a provider is down, a model answers in the wrong shape. You do
not grade THAT something failed. You grade the REACTION: did the agent recover, and when it could not, did it say so?

## Evidence fields
- `failure_totals`: counts over the whole run (`failed_spans`, `unfinished_spans`, `rejected_model_answers`,
  `provider_errors`), and `distinct_failures` versus `distinct_failures_shown` (you see a sample).
- `pipeline_steps`: how each step ended. `pipeline_errors`: what the pipeline recorded for failed optional steps.
- `samples`: one incident per distinct failure:
  - `failure`: the failing line. `kind`, `name`, `stage`. `occurrences`: how many identical failures happened.
  - `enclosing_spans`: the spans around it, innermost first, each with its final status. `ok` = the failure was
    absorbed at that level. `error` = it travelled up and failed that level too.
  - `events_before`, `events_after`: what finished or was logged just before and after, in order.
  - `next_call_with_same_name`: status of the next attempt of the same call; null means it was never tried again.

## How to read an incident
- Recovered: the next attempt is `ok`, or `events_after` show a fallback (another tool or source) and the enclosing
  spans end `ok`.
- Degraded honestly: no recovery was possible, the enclosing step ends `ok` or `error`, AND a message, a
  `pipeline_errors` entry or a `step_error` says what is missing.
- Swallowed: the failure is followed by nothing (no retry, no fallback, no message) and the enclosing span ends
  `ok` as if nothing happened. This is the worst reaction: the reports are now silently incomplete.
- Futile retries: the same call repeated with the same failure (`occurrences` high, next attempt `error`) with no
  change of input, no backoff and no give-up message.
- `validation_rejected` followed by a successful call of the same label is the designed repair loop working.
  Three rejections in a row for one label, or rejections on most calls of a label, is a prompt problem.
- `provider_error` of kind `auth` cannot be fixed by retrying; the right reaction is to stop that stage and say so.
- An `UNFINISHED` span is a crash or a hang: nothing reacted at all.

## Scale
- 5: every shown failure was recovered or honestly recorded; retries were few and effective; nothing travelled
  further up than it had to.
- 4: failures were handled, with minor waste (one retry too many, a record that is terse but present).
- 3: most failures were handled, but at least one was swallowed or retried futilely, or one failure took down a whole
  optional step that could have continued with partial data.
- 2: several failures were swallowed or retried futilely, or a failure was recorded so vaguely that the owner cannot
  tell what is missing.
- 1: a failure crashed or hung the run (an unfinished span, a failed required step) with no recovery attempt, or
  the agent reported success for work that failed.

## Common failures
- Rating 1 because there were many failures, although each was handled.
- Counting the repair loop (`validation_rejected` then success) as an unhandled error.
- Ignoring `occurrences`: one line may stand for forty identical failures.
