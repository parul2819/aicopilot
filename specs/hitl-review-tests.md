# Feature: Offline Tests for HITL Review (src/hitl/review.py)

## Goal
No test coverage exists for src/hitl/review.py. Add offline tests mocking
`push_to_boards` and the Azure Table Storage client, following the same
mocking philosophy as tests/test_orchestrator_agent.py and
tests/test_status_tracker.py (check that file's pattern for mocking
Azure Table Storage specifically, since it already does this for
EmbeddingStatus).

## Scope
Only tests/test_review.py (new file). No changes to src/hitl/review.py.

## Approach
Mock `_get_table_client` to return a fake table client (in-memory dict
keyed by RowKey works fine) and mock `push_to_boards` directly (imported
into src.hitl.review). Mock `input()` (via `unittest.mock.patch` on
`builtins.input`) to simulate reviewer responses without real stdin.

Cases to cover for `run_initial_review`:
1. **Approve path ("y")**: `push_to_boards` mocked to succeed → entity
   inserted with `status="approved"`, `decided_by=<mocked reviewer name>`,
   `decided_at` set (non-empty), `boards_result` set to the mocked
   push result.
2. **Defer path ("n")**: `push_to_boards` never called → entity inserted
   with `status="pending"`, and — per the just-fixed behavior — 
   `decided_by`/`decided_at` ARE set (not empty), `boards_result` empty.
3. **Approve attempted but push fails**: `push_to_boards` mocked to raise
   → entity inserted with `status="pending"`, `decided_by`/`decided_at`
   still set (reviewer did attempt approval), `boards_result` empty. This
   is the fix we just verified manually — lock it in as a regression test.
4. **Empty items list**: no table client calls made at all, function
   returns without error.
5. **push_to_boards invariant**: across all cases, assert `push_to_boards`
   is called with exactly `[item]` (single-item list) when it's called at
   all — never a batch.

Cases to cover for `run_pending_review`:
6. **No pending items**: table query returns `[]` → function returns
   immediately, `input()` (reviewer name prompt) never called.
7. **Approve ("a")**: `push_to_boards` mocked to succeed → entity updated
   to `status="approved"`, `decided_by`/`decided_at`/`boards_result` set.
8. **Reject ("r")**: entity updated to `status="rejected"`,
   `decided_by`/`decided_at` set, `push_to_boards` never called.
9. **Approve attempted but push fails**: entity is NOT updated (stays as
   whatever it was fetched as) — matches existing behavior in the
   `except` branch, which currently does not update decided_by/decided_at
   on a stage-2 failure (only prints and continues) — confirm this is
   still the intended behavior or flag if it should also be fixed to match
   run_initial_review's now-consistent behavior.

Cases covering the "no bypass" invariant:
10. Static/structural check (or a simple grep-style assertion within the
    test file) confirming `push_to_boards` is imported and called only
    within `_confirm_and_push` in src/hitl/review.py — the single-entry-
    point guarantee specs/hitl1-review.md requires.

## Success Criteria
- All new tests pass without any real network/Azure/LLM call.
- Running the test file standalone prints a PASS line per test.
- Test 9 explicitly surfaces whether stage-2 failure handling needs the
  same decided_by/decided_at fix that stage-1 just got — don't silently
  assume either way.

## Explicitly Out of Scope
- Any live/integration test against real Azure Table Storage or real
  Boards — scripts/smoke_test_hitl_review.py + verify_hitl_db.py cover
  that separately.
