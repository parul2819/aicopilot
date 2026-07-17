# Feature: embedd-and-vectordb

## Goal
Take the `DocumentChunk` objects produced by preprocessing, generate embeddings for
them, and upsert them into the Azure AI Search vector index, in a way that is
resumable and safe to re-run if it fails partway through.

## Input
A list of `DocumentChunk` objects for a transcript (as produced by
`src/preprocessing/cleaner.py::chunk_transcript`), each carrying `transcript_id`,
`chunk_number`, and chunk text.

## Output
Every chunk exists in the Azure AI Search index (`AZURE_SEARCH_INDEX_NAME`) exactly
once, with its embedding vector, text, and metadata (`transcript_id`, `chunk_number`).
A status record per chunk/batch indicating it has been embedded and indexed.

## Approach
1. Split total chunks into batches (10-20 chunks per batch).
2. For each batch, in sequence:
   a. Generate embeddings for the chunks in that batch.
   b. Upsert those chunks + embeddings into Azure AI Search.
   c. Only after a successful upsert, update a status tracking table/DB marking
      that batch's chunks as "embedded".
3. This makes the process resumable — if it fails partway, a retry can check the
   status DB, skip already-embedded batches, and continue from where it stopped
   (checkpointing).
4. Upserts use `chunk_id = transcript_id + chunk_number`, so re-running a batch
   never creates duplicates (idempotent).

## Edge Cases
- Empty or whitespace-only chunks: skip these, do not send to the embedding API
  (avoids wasted API calls and potential errors from embedding empty text).
- Embedding API failure (network issue, rate limit, timeout) on a batch: retry
  with exponential backoff; do not fail the entire job because one batch failed.
- Azure AI Search upsert failure for a batch: retry with backoff; do not mark
  that batch as "embedded" in the status DB unless the upsert actually succeeded.
- Process interrupted/killed mid-batch: on restart, check the status DB and skip
  batches already marked "embedded", resume from the first incomplete batch.
- Re-running an already-completed batch (e.g. accidental duplicate trigger):
  must not create duplicate entries in the index, since `chunk_id` (transcript_id
  + chunk_number) makes upserts idempotent.
- Status DB itself unavailable/write failure: do not silently proceed as if the
  batch succeeded — flag/log the failure so it isn't lost.

## Success Criteria
Embeddings are generated for all chunks of the transcript, and all of them are
successfully uploaded/upserted into the Azure AI Search vector index. The feature
is considered complete only when every chunk exists in the index exactly once.
