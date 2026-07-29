

# HITL Review (hitl1-review)

Mandatory human-in-the-loop gate between validation and Azure Boards.
No item — clean or flagged, new or duplicate — ever reaches Boards
without an explicit human decision. This is not an AI agent: every
approve/reject decision here is made by a person, not the LLM.

## Goal
Ensure `push_to_boards()` (from specs/mcp1-azure-boards.md) is **only
ever invoked from within this HITL flow**, never called directly by the
orchestrator or any other caller. Every item goes through a person before
it can become (or update) an Azure Boards work item.

## Why this is required (not optional)
Per the original project scope: "HITL review is mandatory before any
Boards write — never auto-create tickets." This applies uniformly:
`needs_review=False` items are not exempt — a clean validation result is
not the same as human approval. Every item, regardless of confidence,
goes through a person.

## Two review stages

### Stage 1 — Initial review (`run_initial_review`)
Runs right after validation, before anything touches Boards. One item
at a time:
1. Ask the reviewer's name once at the start of the session (simple text
   input — no login system yet).
2. For each `ValidatedItem`, display it in full (task, owner, priority,
   type, source_snippet, flags, confidence) and ask: **Approve? (y/n)**
   - **y** → call `push_to_boards([item])` immediately. Record
     `status="approved"`, `decided_by=<reviewer name>`,
     `decided_at=<now>`, `review_stage="initial"`,
     `boards_result=<push_to_boards's returned dict for this item>`.
   - **n** → do NOT call `push_to_boards`. Save the item with
     `status="pending"`, `decided_by=None`, `decided_at=None`,
     `review_stage="initial"` (not yet decided — deferred, not rejected).
3. Every item — approved or pending — is persisted (see storage below).
   Nothing is ever silently dropped.

### Stage 2 — Pending list review (`run_pending_review`)
Runnable independently, any time later, by anyone (e.g. a teammate
double-checking deferred items):
1. Ask the reviewer's name (may be the same or a different person from
   stage 1).
2. Load all items with `status="pending"` from storage, one at a time,
   full details shown same as stage 1, plus who deferred it originally
   isn't tracked (stage 1 "n" doesn't set decided_by — see schema).
   Ask: **Approve or Reject? (a/r)**
   - **a** → call `push_to_boards([item])`. Update `status="approved"`,
     `decided_by=<reviewer name>`, `decided_at=<now>`,
     `review_stage="pending_review"`, `boards_result=<...>`.
   - **r** → update `status="rejected"`, `decided_by=<reviewer name>`,
     `decided_at=<now>`, `review_stage="pending_review"`. Never pushed
     to Boards — permanent discard, but the row stays for audit history
     (not deleted).

## Storage
SQLite, `data/hitl_review.db`, table `hitl_items` (same local-storage
pattern as `data/embedding_status.db`):

| column | type | notes |
|---|---|---|
| id | INTEGER PK | autoincrement |
| transcript_id | TEXT | |
| task | TEXT | |
| owner | TEXT, nullable | |
| priority | TEXT | |
| type | TEXT | |
| source_snippet | TEXT | |
| flags | TEXT | JSON-encoded list from ValidatedItem |
| confidence | TEXT | from ValidatedItem |
| status | TEXT | `pending` \| `approved` \| `rejected` |
| decided_by | TEXT, nullable | null while status=`pending` |
| decided_at | TEXT (ISO timestamp), nullable | null while status=`pending` |
| review_stage | TEXT | `initial` \| `pending_review` |
| boards_result | TEXT, nullable | JSON-encoded `push_to_boards` result, set only when approved |

## Input
- `run_initial_review(items: list[ValidatedItem], transcript_id: str)` —
  called once, right after `validate_action_items`.
- `run_pending_review()` — no arguments; reads directly from storage.

## Output
Neither function returns a value consumed programmatically — both are
interactive CLI flows whose effect is fully captured in `hitl_review.db`
(and, for approved items, the corresponding Boards work item). Anyone
needing a summary can query the DB directly.

## Approach — enforcing "no bypass"
`push_to_boards` must never be called anywhere except inside this
module's approve paths (stage 1 "y", stage 2 "a"). Implement a single
private helper, e.g. `_confirm_and_push(item) -> dict`, that both stages
call — so there is exactly one code path that invokes `push_to_boards`,
making it easy to verify (and hard to accidentally bypass) that nothing
reaches Boards outside HITL.

The orchestrator (specs/agent3-orchestrator.md) should NOT be extended to
call `push_to_boards` directly — if/when it's wired to include Boards, it
must go through `run_initial_review`, not around it.

## Edge Cases
- Empty `items` list passed to `run_initial_review` → nothing to review,
  exit immediately, no DB writes.
- `run_pending_review` called when no `pending` rows exist → say so
  clearly, exit immediately.
- `push_to_boards` raises an error during an approval (Azure/MCP failure)
  → do not mark the item `approved` in that case; leave it `pending`
  (or restore to `pending` if it was mid-transition) and surface the
  error to the reviewer before continuing to the next item — an approval
  decision should only be recorded as `approved` if the Boards call
  actually succeeded.
- Same item approved twice by mistake (e.g. re-running initial review on
  an already-approved item) — out of scope for this pass to prevent
  programmatically; rely on `run_initial_review` only being called once
  per transcript in the intended flow (orchestrator calls it exactly
  once, right after validation).

## Success Criteria
- No code path in the entire project calls `push_to_boards` except
  `_confirm_and_push` inside this HITL module.
- Every item passed to `run_initial_review` ends up as exactly one row
  in `hitl_items` — either `approved` (stage 1) or `pending` (deferred).
- Every `pending` row can be found and resolved later via
  `run_pending_review`, independent of the original process/session.
- `decided_by` and `decided_at` are always both null or both set —
  never partially filled.
- Rejected items are retained in storage (not deleted) for audit
  history.

## Explicitly Out of Scope (for now)
- Proper user authentication for reviewer identity (plain text name
  entry only, no login/permissions system).
- A UI — this is CLI-only for this pass; a real review UI is the later
  "Basic UI" step in the project roadmap.
- Notifying other teammates that items are pending (no email/Slack
  integration) — they must run `run_pending_review` themselves to see
  what's waiting.
- Editing item fields during review (approve/reject/defer only — no
  "approve with edits" in this pass).
