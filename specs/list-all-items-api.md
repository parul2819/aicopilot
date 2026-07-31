# Feature: GET /items — List All Items with Optional Filters

## Goal
Add a new endpoint that lists items across all statuses (pending,
approved, rejected) — not just pending — with optional query-parameter
filters for status and/or transcript_id, so users can see full history
and drill into a specific transcript's full outcome, not just what's
still awaiting review.

## Scope
Only src/api/routes.py (new endpoint). No changes to existing endpoints,
src/hitl/review.py, or any other module.

## Approach
Add `GET /items` with two optional query parameters:
- `status` (optional, one of: "pending", "approved", "rejected" — no
  default, meaning omitted = all statuses)
- `transcript_id` (optional — no default, meaning omitted = all
  transcripts)

Build the Azure Table Storage query filter dynamically based on which
parameters are present:
- Neither provided → no filter, return everything in the HitlReview
  table.
- Only status → `query_filter="status eq '<status>'"`.
- Only transcript_id → `query_filter="PartitionKey eq @transcript_id"`
  with the parameter bound (same pattern already used in
  get_transcript_items — reuse this exact parameterization approach to
  avoid injection).
- Both → combine with `and`, same parameterization pattern.

Reuse `_get_table_client` from src.hitl.review (already imported in
routes.py) — do not duplicate table-client setup logic.

Validate `status` if provided: must be exactly one of
"pending"/"approved"/"rejected" (case-sensitive, matching what's actually
stored) — invalid value → HTTP 400 with a clear message, not a silent
empty result or a 500.

Error handling: match the existing pattern in this file — catch
unexpected exceptions, print a server-side log line, return HTTP 500
with a generic message (don't leak internals).

## Success Criteria
- `GET /items` (no params) returns every row in HitlReview regardless
  of status.
- `GET /items?status=approved` returns only approved items across all
  transcripts.
- `GET /items?transcript_id=<id>` returns all items (any status) for
  that one transcript.
- `GET /items?status=approved&transcript_id=<id>` combines both filters
  correctly.
- `GET /items?status=bogus` returns HTTP 400, not 500 or an empty list.
- Existing GET /items/pending and GET /transcripts/{id}/items continue
  to work unchanged — this is a new, additive endpoint, not a
  replacement.
- A test in tests/test_routes.py (extend the existing file, matching its
  established mocking pattern) covers: no filters, status-only,
  transcript_id-only, both filters, invalid status → 400.

## Explicitly Out of Scope
- Pagination — return everything in one response; this project's scale
  doesn't need it yet (matches the existing "don't over-engineer"
  convention seen elsewhere in this codebase).
- Any UI changes to consume this — this spec only adds the backend
  endpoint. A "History" page in the UI, if wanted, is a separate future
  step.
