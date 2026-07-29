# Feature: Single Entrypoint Chaining Ingest → Process → Extract/Validate

## Goal
Currently a caller must manually chain three separate calls
(ingest_transcript, process_transcript, orchestrate_transcript) to go
from raw transcript text to a review-ready list of validated action
items. Add one function that does this chaining, so the future API layer
(next step) has a single call to make for "upload a transcript."

## Scope
New function in src/pipeline.py (extends the existing file, doesn't
replace process_transcript). No changes to ingestion, preprocessing,
embeddings, extraction, validation, orchestrator, or HITL modules — this
only wires already-working pieces together.

## Explicitly NOT in scope
This entrypoint stops at producing the validated_items list — it does
NOT call run_initial_review or push_to_boards. Human review is
inherently interactive/per-item and belongs to a later API endpoint
(approve/reject per item), not this one bulk call. Do not merge HITL
into this function.

## Approach
Add `run_end_to_end(transcript_text: str) -> dict` to src/pipeline.py:

1. Call `ingest_transcript(transcript_text)` -> get `transcript_id`.
   Propagate its ValueError as-is for empty/blank text (no new
   validation on top).
2. Call the existing `process_transcript(transcript_id)` -> processing
   result dict (chunking + embedding + indexing).
3. Call `orchestrate_transcript(transcript_id)` -> `validated_items`
   list (extraction + validation).
4. Return a single dict:
   {
     "transcript_id": str,
     "processing_result": dict,   # from process_transcript, unchanged
     "validated_items": list[ValidatedItem],
   }

No error handling beyond what each stage already does — if any stage
raises, let it propagate as-is (matches this project's established
convention of not adding redundant try/except layers).

## Success Criteria
- `run_end_to_end("some meeting transcript text...")` returns a dict with
  all three keys, `validated_items` matching what manually chaining the
  three existing functions would produce for the same text.
- Empty/blank transcript_text raises the same ValueError
  ingest_transcript already raises today — no new/different error.
- A basic offline test (mocking ingest_transcript, process_transcript,
  and orchestrate_transcript, following this project's existing test
  mocking conventions) confirms run_end_to_end calls all three in order
  and assembles the return dict correctly. Add this to a new
  tests/test_pipeline_end_to_end.py (or extend tests/test_pipeline.py if
  that reads more naturally — use judgment, keep it consistent with
  existing file organization).

## Explicitly Out of Scope
- Any API/HTTP layer — that's the next step after this one.
- Any HITL/review/Boards involvement — stops at validated_items.
- Retry/rollback logic if a later stage fails after an earlier one
  succeeded (e.g. transcript ingested but extraction fails) — out of
  scope for this pass, matches the project's "don't over-engineer"
  convention.
