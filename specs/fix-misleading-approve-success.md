# Feature: Fix Misleading "Approved Successfully" When Boards Push Actually Failed

## Problem
`decide_item()` in src/hitl/review.py never raises when a Boards push
fails during "approve" — it catches the exception internally and returns
the updated entity with status still "pending" (by design, so the item
isn't lost). But the API route (`_decide` in src/api/routes.py) always
returns HTTP 200 with whatever `decide_item()` returns, regardless of
whether the actual outcome was "approved" or silently-still-"pending".
The UI (pending.html) only checks whether the HTTP call succeeded (not
the response body's `status` field), so it shows "Item approved
successfully" and removes the card — even when the item was never
actually pushed to Boards and remains pending. This was observed live:
an item showed "approved successfully" but nothing appeared on Azure
Boards.

## Scope
src/api/routes.py's `_decide` function, and static/pending.html's
`decide` function. No changes to src/hitl/review.py's decide_item —
its "don't lose the item, record the attempt, leave it pending" behavior
on push failure is correct and should not change.

## Approach

### 1. src/api/routes.py — `_decide`
After calling `decide_item(...)`, inspect the returned entity's `status`
field:
- If `decision == "approve"` and the returned `status` is `"pending"`
  (meaning the push failed and decide_item's internal catch kicked in),
  return HTTP 502 (Bad Gateway — the failure is in the downstream Azure
  Boards call, not in this API itself) with a clear detail message, e.g.
  "Approval recorded, but the Azure Boards push failed. The item remains
  pending and can be retried." Still include the entity data so the
  caller isn't left with nothing — FastAPI supports a JSON body on error
  responses via a custom exception handler, or simplest: raise
  HTTPException(status_code=502, detail=<message including the item's
  task text for context>).
- If `decision == "reject"`, no such check is needed — reject has no
  external push step, so success always means success.
- The normal "approve succeeded, status is now approved" and "reject
  succeeded" paths return 200 as today, unchanged.

### 2. static/pending.html — `decide` function
On approve, after the apiPost call:
- If it throws (network error, 400, 500, or the new 502), show the
  error via the existing `itemError` element — do NOT remove the card
  from the list, since the item is still pending (matches actual
  backend state).
- Only remove the card and show the success message when the call
  genuinely succeeds (no throw) — this already works correctly for the
  true-success case, no change needed there, only the error path needs
  the card to stay visible (verify apiPost's existing error-throwing
  behavior in app.js already covers a 502 the same way it covers a 400/500
  — it should, since it's a generic non-2xx check, but confirm this
  explicitly rather than assuming).

## Success Criteria
- Approving an item that fails to push to Boards now shows a clear error
  message in the UI (not a false "approved successfully"), and the
  item's card remains visible in the Pending Items list (matches it
  still being pending in the backend).
- Approving an item that successfully pushes to Boards still shows
  "Item approved successfully" and removes the card, unchanged.
- Rejecting an item is unaffected by this change.
- A new test in tests/test_routes.py: approve where decide_item returns
  an entity with status "pending" (simulating a swallowed push failure)
  → route returns 502, not 200.

## Explicitly Out of Scope
- Any change to decide_item's internal retry/error-swallowing behavior
  in src/hitl/review.py — that behavior (never lose the item) is correct
  and stays as-is; this fix only makes the outcome visible to the caller.
- Automatic retry of the Boards push from the UI — the user can just
  click Approve again since the card stays visible.
