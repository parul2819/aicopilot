# Feature: Fix Extraction Race Condition with Azure AI Search Indexing Lag

## Problem
`embed_and_index_transcript` (in embeddings/pipeline.py) upserts chunks to
Azure AI Search and returns success once the upload call completes. But
Azure AI Search indexing is near-real-time, not instant — documents can
take a short time (observed: enough to matter) after upload before they're
actually queryable. `_fetch_all_chunks` in extraction/agent.py queries
immediately after this, and if the index hasn't caught up, gets 0 results
— extraction silently returns 0 items (a valid "no action items" outcome
by design, so no error is raised), producing a false "empty meeting"
result for a transcript that clearly had action items. Observed multiple
times in cloud-deployed environments via run_end_to_end's fast (~1s)
end-to-end completion time.

## Scope
Only src/extraction/agent.py's `_fetch_all_chunks`. No changes to
embeddings/pipeline.py, orchestrator, or the extraction LLM logic itself.

## Approach
Add a short retry-with-backoff specifically to `_fetch_all_chunks`, since
this function's caller (extraction) has no other way to know indexing
hasn't settled yet, and a transcript legitimately having 0 chunks (e.g.
an empty ingest) should still resolve to 0 quickly once the real state is
confirmed:

- After the initial search, if 0 results come back, retry up to 3 times
  with a short delay between attempts (e.g. 1s, 2s, then give up) —
  reuse this project's existing retry/backoff pattern if one already
  exists (check src/embeddings/_retry.py, used by other Azure SDK calls
  in this codebase) rather than writing a new one from scratch.
- If chunks are found on any retry, proceed normally.
- If still 0 after all retries, proceed with 0 chunks as today (a
  transcript can legitimately have no chunks if the source text was
  empty after chunking — don't treat persistent 0 as an error).
- Log (print, matching this project's existing convention) when a retry
  was needed and succeeded, so this is visible in Log stream if it
  happens again — this makes the race condition observable rather than
  silent.

## Success Criteria
- A transcript with real action items reliably produces non-zero
  extracted items in the cloud-deployed environment, not just locally.
- A genuinely empty transcript still correctly returns 0 items (not
  masked by unnecessary retries — the retry only fires when chunks come
  back empty, not unconditionally).
- tests/test_extraction_agent.py gets a new test: `_fetch_all_chunks`
  called against a mocked search client that returns empty on first
  call, non-empty on second — confirms the retry recovers the chunks.

## Explicitly Out of Scope
- Any change to how embed_and_index_transcript writes/confirms indexing
  (e.g. explicit index-refresh calls) — the retry-on-read side is
  simpler and sufficient here.
- Changing this behavior for the retrieval module (src/retrieval/) —
  this fix is scoped to extraction's full-chunk-fetch only.
