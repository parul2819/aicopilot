# Retrieval — Threshold (Confidence) Mode

Reusable strategy for confidence-based retrieval filtering, on top of a hybrid
search retrieval pipeline. Works with any vector store that supports hybrid
(vector + keyword) search and returns raw candidate documents.

## Goal
Instead of always returning a fixed `top_k` chunks, return only chunks the
system is genuinely confident are relevant. If nothing is confident enough,
say so explicitly rather than forcing weak matches downstream.

## Approach

1. **Retrieve broad candidate set via hybrid search**
   Run the existing hybrid search (vector + BM25) exactly as in top_k mode,
   but fetch a wider candidate pool: `top = 30` (not the final result count).
   This keeps hybrid search doing what it's good at — pulling in both
   keyword-exact and semantically-similar candidates.

2. **Rerank the 30 candidates with a cross-encoder**
   Score each (query, chunk) pair with a local cross-encoder reranker:
   `cross-encoder/ms-marco-MiniLM-L-6-v2` (via `sentence-transformers`).
   This produces one relevance score per candidate, purpose-built for
   query-passage relevance — more reliable than the raw hybrid/RRF score
   for a confidence decision.

   ```python
   from sentence_transformers import CrossEncoder

   reranker = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
   pairs = [(query, c["content"]) for c in candidates]
   scores = reranker.predict(pairs)  # one float score per candidate
   ```

   Model loads once (module-level singleton), not per request.

3. **Apply confidence threshold on the reranker score, with fallback**
   Try thresholds in order until at least one chunk qualifies:
   `0.5 → 0.4 → 0.3`. Do not go lower than 0.3.

   ```python
   for threshold in (0.5, 0.4, 0.3):
       filtered = [c for c in scored if c.rerank_score >= threshold]
       if filtered:
           break
   ```

   These levels were tuned from real testing: `cross-encoder/ms-marco-MiniLM-L-6-v2`
   produces max scores around 0.5-0.6 for genuinely relevant meeting-transcript
   content, not 0.85+. Cross-encoder confidence scores for conversational
   transcript content run lower than for the typical search-engine
   query/passage pairs the model was trained on, so the original
   0.85/0.80/0.75 levels never fired on real data.

4. **Cap results**
   Return at most 10 chunks (safety cap — this is not a `top_k` selection
   mechanism, just a ceiling to avoid flooding downstream extraction if an
   unusually large number of chunks clear the threshold).

5. **No match case**
   If no chunk clears 0.3, return an explicit "not confident enough"
   result (not a plain empty list) — same distinction as top_k mode's
   error-vs-empty handling, so callers can show a graceful message instead
   of treating it as a failure. Record which threshold (if any) produced
   the result, or `null` if no match.

## Why cosine-only or hybrid-only threshold was rejected
- Raw hybrid/RRF score from the vector store is not a normalized 0–1
  confidence value — it's relative to the query and can't be compared to a
  fixed cutoff like 0.5.
- Cosine-only (recomputed locally from stored embeddings) is normalized and
  simple, but throws away the keyword-match signal that hybrid search
  contributes at candidate-selection time.
- A cross-encoder reranker keeps hybrid search for broad candidate
  selection (where BM25 matters) and uses a purpose-built, single relevance
  score for the confidence decision — no manual score normalization needed.
- A fixed cutoff still needs to match the score distribution the model
  actually produces for this content. `ms-marco-MiniLM-L-6-v2` was trained
  on short search-engine query/passage pairs; conversational meeting-
  transcript chunks score noticeably lower even when genuinely relevant
  (observed max ~0.5-0.6), so the thresholds are calibrated to that range
  rather than to generic reranker-confidence conventions.

## Input
- `query` (str): natural language query.
- `transcript_id` (str, required): same mandatory scoping as top_k mode —
  hybrid search candidate pool is always filtered to this transcript.

## Output
`ThresholdRetrievalResult`:
- `found` (bool)
- `chunks` (list[RetrievedChunk], max 10) — each with `rerank_score` attached
- `threshold_used` (float | None) — 0.5 / 0.4 / 0.3, or None if `found=False`

## Edge Cases
- Fewer than 30 chunks exist for the transcript → rerank whatever hybrid
  search returns (don't error, don't pad).
- No chunks exist for the transcript at all → `found=False`, empty list,
  `threshold_used=None` (not an error — same "empty is valid" principle as
  top_k mode).
- Missing/empty `transcript_id` → raise `ValueError` (same as top_k mode).
- Reranker model fails to load or predict → real error, propagate (not
  swallowed) — this is an infrastructure failure, not a "no results" case.
- More than 10 chunks clear the winning threshold → truncate to top 10 by
  `rerank_score` descending (cap is a ceiling, not a top_k selector — this
  only kicks in on unusually broad matches).

## Success Criteria
- Never returns chunks below the winning threshold.
- Always tries 0.5 before 0.4 before 0.3 — never skips a level, never
  goes below 0.3.
- `threshold_used` always reflects which level actually produced the
  returned chunks.
- Result distinguishes "found nothing confident enough" from an actual
  retrieval error.
- At most 10 chunks returned.

## Explicitly Out of Scope (for now)
- Comparison logging between top_k mode and threshold mode results
  (separate spec, separate feature).
- Batch/async reranking optimization — first pass is single-request,
  synchronous reranking of up to 30 candidates.

## New dependency
`poetry add sentence-transformers` — pulls in the cross-encoder reranker.
First run downloads `cross-encoder/ms-marco-MiniLM-L-6-v2` (~90MB) from
Hugging Face and caches it locally.
