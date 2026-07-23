---
description: Compare top_k retrieval vs threshold (confidence) retrieval for a query/transcript_id, printing and logging the results side by side
---
The user wants to compare retrieval modes for: $ARGUMENTS

This command does not modify `retrieve_relevant_chunks` or
`retrieve_with_threshold` themselves — it only calls both (via
`scripts/compare_retrieval.py`) and reports/logs the comparison.

## 1. Get the query and transcript_id
Parse `$ARGUMENTS` for a query and a transcript_id.

- If both are present, use them directly.
- If either is missing, ask the user for whichever is missing before
  proceeding — do not guess or invent a transcript_id (it must match a
  transcript already ingested and indexed).

## 2. Run the comparison script
Run the script that performs both retrievals, timing each call
separately, computing chunk_id overlap, and printing + logging the
comparison:

```
PYTHONPATH=. poetry run python scripts/compare_retrieval.py "<query>" "<transcript_id>"
```

(Quote the query and transcript_id so multi-word queries are passed as a
single argument.)

If the script errors (e.g. Azure Search / Azure OpenAI misconfigured, or
the reranker model fails to load), show the error to the user as-is —
don't retry silently and don't fall back to only one mode.

## 3. Confirm the log was written
After a successful run, mention that the comparison was appended to
`data/retrieval_comparison_log.jsonl` (created automatically if it didn't
exist yet). Do not print the full log file — the script's own terminal
output already shows the side-by-side comparison for this run.
