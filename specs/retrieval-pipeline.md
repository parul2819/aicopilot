# Feature: Retrieval Pipeline

## Goal
Implement `retrieve_relevant_chunks` in `src/retrieval/retriever.py` so it queries the Azure AI Search index for the chunks most relevant to a given natural language query, providing the retrieval step of the RAG pipeline.

## Input
- `query` (str): natural language query or search text.
- `top_k` (int, default 5): maximum number of relevant chunks to return.
- `transcript_id` (str, required): restricts search results to chunks from that transcript only. Retrieval is always scoped to a single transcript, never run across the entire vector store.

## Output
Ranked list of relevant document chunks, each with metadata such as source (`transcript_id`, `chunk_number`), text content, and relevance score. Empty list if nothing matches.

## Approach
- Embed `query` using `AZURE_OPENAI_EMBEDDING_DEPLOYMENT`.
- Run a hybrid search (vector similarity + BM25 keyword) against `AZURE_SEARCH_INDEX_NAME` via the Azure AI Search SDK.
- Apply `transcript_id` as a mandatory filter on the search request so only chunks from that transcript are considered.
- Map returned search documents back to `DocumentChunk`-shaped results (or a similar model), attaching the relevance score.
- Return the top `top_k` results ranked by descending relevance score.

## Edge Cases
- Empty or whitespace-only `query`: return an empty list, no error.
- No chunks meet relevance / no matches in the index: return an empty list, no error.
- `top_k <= 0`: return an empty list.
- No chunks exist for the given `transcript_id`: return an empty list, no error.
- Missing or empty `transcript_id`: raise a `ValueError` — this is a caller bug, not a normal "no results" case.
- Azure Search index unavailable or misconfigured: let the underlying SDK exception propagate (not swallowed), since this is an infrastructure failure, not a normal "no results" case.
- Note: retry-with-backoff on transient Azure Search errors is intentionally NOT part of this first pass. It will be added as a follow-up once the base implementation is understood and working.

## Success Criteria
- Returns at most `top_k` chunks, ranked by descending relevance score.
- All returned chunks belong to the given `transcript_id` (search is always scoped, never store-wide).
- Empty query / no matches / non-positive `top_k` all return `[]` without raising.
- Missing/empty `transcript_id` raises `ValueError`.
- Covered by a smoke test in `tests/` (e.g. `tests/test_retriever.py`) following the existing non-pytest, direct-run style used by `tests/test_chunk.py`.
