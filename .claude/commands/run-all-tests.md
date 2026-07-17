---
description: Generate any missing tests, then run the full test suite in parallel batches of 3 and give a consolidated pass/fail summary
---
Orchestrate the full test cycle for this project. Follow these steps in
order — do not skip or reorder them.

## 1. Fill test coverage gaps
Invoke the `test-writer` subagent (via the Agent tool, `subagent_type:
"test-writer"`) to scan the codebase per `CLAUDE.md`'s scope and write
pytest-style tests for any implemented function/module under `src/` that
has no existing coverage in `tests/`. Wait for it to finish and note its
report: which files it wrote, which modules were already covered, and
which were skipped as unimplemented stubs.

## 2. Collect the full test list
`Glob` for `tests/*.py`, including whatever `test-writer` just added in
step 1. This is the authoritative list of test files to run — don't
re-derive it from test-writer's report alone, since Glob will catch
anything else already present too.

## 3. Run them in parallel batches of 3
Split the file list into groups of 3 (last group may have 1 or 2). For
each group:
- Invoke `test-runner` (via the Agent tool, `subagent_type: "test-runner"`)
  once per file in the group, giving each one the specific file path to
  run in its prompt.
- Launch all invocations in that group **in the same message** (multiple
  Agent tool calls in one turn) so they genuinely run in parallel — do
  not launch them one at a time.
- Wait for the entire group to finish before starting the next group of 3.

Continue until every file from step 2 has been run by exactly one
`test-runner` invocation.

## 4. Consolidated summary
Once every file has a result, report a single summary with:

- **Total test files run**: N
- **Passed**: count, and which files
- **Failed**: count, and which files — for each, the file name and the
  specific reason it failed (pulled from that test-runner's DETAILS)
- **Broken** (syntax/import/collection error — kept as a separate
  category from "failed", never merged into it): count, and which files,
  with the specific error for each

Keep this summary compact and scannable — it's the thing the user
actually reads; the per-file test-runner reports are just inputs to it,
not something to dump verbatim.

## General rule
If any step above fails in a way not covered by its own instructions
(e.g. test-writer itself errors out, or a test-runner invocation never
returns a parseable result), stop and clearly report what failed and
why — don't silently continue to the next step with incomplete data.
