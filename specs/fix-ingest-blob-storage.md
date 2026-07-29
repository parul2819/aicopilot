# Feature: Fix Ingest → Blob Storage Mismatch

## Goal
`ingest_transcript()` currently saves transcripts to local disk
(`data/raw_transcripts/`), but `download_transcript()` reads from Azure
Blob Storage. This mismatch means any newly ingested transcript can never
be found by `process_transcript()`. Fix `ingest_transcript()` to upload to
Blob Storage instead, matching `download_transcript()`'s expectations.

## Scope
Only `src/ingestion/loader.py`. No changes to chunking, embedding,
extraction, validation, orchestrator, HITL, or Boards Agent.

## Approach
1. Replace `_save_to_local_storage` with a Blob upload function,
   `_upload_to_blob`, using the same `BlobServiceClient` pattern already
   used in `download_transcript` (same env vars: `AZURE_STORAGE_ACCOUNT_NAME`,
   `AZURE_STORAGE_ACCOUNT_KEY`, `AZURE_STORAGE_CONTAINER_NAME`).
2. Blob name convention: `<transcript_id>.txt` — same as `download_transcript`
   already expects.
3. `ingest_transcript(text)` keeps its exact same signature and return
   shape: `{"transcript_id": str, "file_path": str}`. For the Blob case,
   `file_path` should be the blob's URL (not a local filesystem path) —
   rename the key's meaning but not the key itself, so callers don't break.
4. Remove `RAW_TRANSCRIPTS_DIR` and `_save_to_local_storage` — no longer
   used, don't leave as dead code (unlike `client.py`'s stub, which is
   kept because it documents Phase 1 history; this one has no such value).
5. Overwrite behavior: if a blob with that transcript_id somehow already
   exists (shouldn't happen given `uuid.uuid4()`, but be explicit), allow
   overwrite rather than raising — same "don't over-engineer" convention
   as the rest of this project.

## Edge Cases
- Empty/blank text → same `ValueError` as today, raised before any Blob
  call is attempted.
- Blob upload failure (auth, network) → propagate the exception as-is,
  same convention as `download_transcript` and extraction/validation.

## Success Criteria
- `ingest_transcript("some meeting text")` returns a `transcript_id`, and
  immediately calling `download_transcript(transcript_id)` returns the
  same text back — proving the round trip works end-to-end.
- No local files are created under `data/raw_transcripts/` anymore.

## Explicitly Out of Scope
- Any API/UI layer for upload — this spec only fixes the storage backend
  for the existing `ingest_transcript` function signature.
