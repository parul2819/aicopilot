# Feature: API Layer (FastAPI) + main.py Bootstrap

## Goal
Expose the existing pipeline (run_end_to_end) and HITL review as HTTP
endpoints, so a future UI (or curl/Postman for now) can drive the full
flow: upload transcript → get review-ready items → approve/reject each
one → see it land on Azure Boards.

## Problem to solve first
src/hitl/review.py's run_initial_review and run_pending_review are
built around terminal input() calls — they can't be driven by an HTTP
request. Extract the reusable "core" logic (insert-as-pending, and
decide-one-item) into new functions that don't touch input()/print(),
and have the existing CLI functions call these new core functions
internally (so CLI behavior doesn't change, but the logic becomes
callable from the API too).

## Scope
- src/hitl/review.py — add new functions, refactor existing CLI
  functions to use them internally. Existing function signatures
  (run_initial_review, run_pending_review) and their terminal behavior
  must not change.
- src/api/routes.py — implement create_app() with real endpoints
  (currently `pass`).
- src/main.py — implement main() to run the FastAPI app via uvicorn
  (currently `pass`).
- No changes to pipeline.py, orchestrator, extraction, validation,
  Boards Agent — this only wires existing pieces behind HTTP.

## Approach

### 1. New core functions in src/hitl/review.py
- `insert_items_for_review(items: list[ValidatedItem], transcript_id: str) -> list[dict]`
  — inserts each item as a pending entity (same shape run_initial_review's
  "n" path already writes, minus decided_by/decided_at since no reviewer
  has acted yet — leave those empty here specifically, this is a fresh
  unreviewed insert, not a defer decision). Returns a list of
  `{"partition_key": ..., "row_key": ..., "task": ...}` for each inserted
  item, so the caller can reference them for later approve/reject calls.
- `decide_item(partition_key: str, row_key: str, decision: str, reviewer: str) -> dict`
  — fetches the entity by keys, and:
  - decision == "approve": calls `_confirm_and_push` (reusing the
    existing single-entry-point helper — do not bypass it); on success,
    update_entity to status="approved" with decided_by/decided_at/
    boards_result/review_stage="api_review"; on push failure, update
    to status="pending" with decided_by/decided_at set (same pattern as
    the recent stage-1/stage-2 consistency fix), review_stage="api_review".
  - decision == "reject": update_entity to status="rejected" with
    decided_by/decided_at/review_stage="api_review", push_to_boards never
    called.
  - any other decision value: raise ValueError.
  - Returns the updated entity as a dict.
- Refactor run_initial_review's "n" path to call insert_items_for_review
  for that single item (keeping its current print output unchanged), and
  its "y" path to call decide_item after inserting (or keep as-is if
  refactoring it cleanly is awkward — use judgment, priority is
  decide_item/insert_items_for_review being correct and reusable, not
  forcing every CLI line into them if it adds risk).
- Refactor run_pending_review's "a"/"r" paths to call decide_item
  instead of duplicating its logic.
- tests/test_review.py must still pass unchanged (behavior from the
  outside doesn't change) — update it only if internal refactoring
  requires it, and re-verify all cases still hold.

### 2. src/api/routes.py — create_app()
FastAPI app with these endpoints (Pydantic request/response models
alongside the route functions, reusing src/models/schemas.py types
where they fit):

- `POST /transcripts` — body: `{"text": str}`. Calls
  `run_end_to_end(text)`, then `insert_items_for_review(validated_items,
  transcript_id)`. Returns `{"transcript_id": str, "items": [...]}`
  (the insert_items_for_review result, each with partition_key/row_key/
  task so the caller knows what to approve/reject next).
- `GET /transcripts/{transcript_id}/items` — returns all pending items
  for that transcript_id (query the HitlReview table filtered by
  PartitionKey == transcript_id AND status == 'pending').
- `POST /items/{partition_key}/{row_key}/approve` — body:
  `{"reviewer": str}`. Calls `decide_item(partition_key, row_key,
  "approve", reviewer)`. Returns the updated entity.
- `POST /items/{partition_key}/{row_key}/reject` — body:
  `{"reviewer": str}`. Calls `decide_item(partition_key, row_key,
  "reject", reviewer)`. Returns the updated entity.
- `GET /items/pending` — returns all pending items across all
  transcripts (no partition filter).

Error handling: if run_end_to_end or decide_item raises ValueError
(bad input), return HTTP 400 with the error message. Any other
exception → HTTP 500 with a generic message (don't leak internals) but
log the real exception server-side (print is fine, matches this
project's existing logging convention — no logging framework in use
yet).

### 3. src/main.py
`main()` calls `uvicorn.run(...)` pointing at the app created by
`create_app()`. Read host/port from environment with sensible defaults
(host="0.0.0.0", port=8000) — don't hardcode without an override option.

## Success Criteria
- `poetry run python src/main.py` starts a server; hitting the 5
  endpoints above (via curl or the FastAPI /docs page) drives the full
  flow: upload → see pending items → approve one (lands on real Azure
  Boards) → reject another (status=rejected, Boards untouched).
- tests/test_review.py still passes with zero changes to its assertions
  (only internal implementation changed, not observable CLI behavior).
- A new tests/test_routes.py offline-tests the 5 endpoints using
  FastAPI's TestClient, mocking run_end_to_end/insert_items_for_review/
  decide_item at the routes.py boundary — no real Azure/LLM calls.

## Explicitly Out of Scope
- Authentication/authorization on the endpoints — internal tool for now.
- Any UI — this is API only.
- CORS configuration — add only if/when a UI needs it.
- Rate limiting, pagination on GET /items/pending — fine to return
  everything for this project's current scale.
