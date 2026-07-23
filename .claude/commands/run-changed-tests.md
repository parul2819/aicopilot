---
description: Detect uncommitted/changed files via git status, map them to their test files, and run only those tests in parallel batches of 3 — a fast subset of /run-all-tests for iterative development
---
Run a fast, targeted test cycle covering only what actually changed since
the last commit. This is NOT a replacement for `/run-all-tests` before
shipping — it's for quick iteration while actively editing. Follow these
steps in order.

## 1. Detect changed files
Run `git status --porcelain` to list all modified, added, and staged-but-
uncommitted files. Also include untracked new files (git status already
surfaces these). Ignore deleted files (nothing to test).

From this list, keep only files under `src/` (implementation changes) and
`tests/` (direct test edits). Ignore changes to specs, docs, config files
outside src/, `.claude/`, etc. — they don't map to unit tests.

If `git status --porcelain` returns nothing (clean tree), report "No
uncommitted changes — nothing to run" and stop here. Do not fall back to
running the full suite.

## 2. Map changed files to test files
For each changed file under `src/`, map it to its corresponding test file
by convention: `src/<path>/<module>.py` → `tests/test_<module>.py`. Check
the file actually exists via Glob before adding it to the run list — if a
changed src file has no matching test file yet, note it separately as
"no test coverage yet" in the final summary rather than erroring.

For each changed file already under `tests/`, add it directly to the run
list (it's already a test file).

De-duplicate the final list — if both a src file and its test file changed,
that test file should only run once.

If the resulting run list is empty (e.g. only non-mapped files changed,
like specs or config), report that clearly and stop — don't run the full
suite as a fallback.

## 3. Run them in parallel batches of 3
Same execution pattern as `/run-all-tests`:
- Split the run list into groups of 3 (last group may have 1 or 2).
- For each group, invoke `test-runner` (via the Agent tool, `subagent_type:
  "test-runner"`) once per file, in the same message so they run in
  parallel.
- Wait for each group to finish before starting the next.

## 4. Consolidated summary
Report:
- **Changed files detected**: list (from git status)
- **Test files run**: N, with pass/fail/broken per file (same categories
  as `/run-all-tests`: broken = syntax/import/collection error, kept
  separate from failed)
- **Changed files with no test coverage yet**: list, if any — flag these
  explicitly so they don't silently go untested
- **Skipped (non-mappable) changed files**: list, if any

Keep it compact — this command exists to save time, so the output should
be scannable in a few seconds.

## General rule
This command trusts git status as the source of truth for "what changed."
It does not diff against a specific branch or commit range — just working
tree vs last commit. If the user needs a different comparison (e.g. full
branch diff before a PR), that's what `/run-all-tests` before `/ship-feature`
is for.
