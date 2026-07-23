"""
Compare top_k retrieval vs threshold (confidence) retrieval for the same
query/transcript_id: run both, time each call separately, compute chunk_id
overlap between the two result sets, print a side-by-side comparison, and
append the result as one JSON line to data/retrieval_comparison_log.jsonl.

Does not modify retrieve_relevant_chunks or retrieve_with_threshold — this
script only calls both and reports/logs the comparison.

Local-only logging for now (will move to Azure later) — the JSON record is
kept flat (scalars + two small lists) so it's easy to migrate later.

Usage:
    PYTHONPATH=. poetry run python scripts/compare_retrieval.py "<query>" "<transcript_id>" [top_k]
"""

import json
import sys
import time
from datetime import datetime, timezone
from itertools import zip_longest
from pathlib import Path

from src.embeddings.vector_store import make_chunk_id
from src.retrieval.retriever import retrieve_relevant_chunks, retrieve_with_threshold

LOG_PATH = Path("data/retrieval_comparison_log.jsonl")
DEFAULT_TOP_K = 5


def compare(query: str, transcript_id: str, top_k: int = DEFAULT_TOP_K) -> dict:
    """Run both retrieval modes for the same query/transcript_id and build
    the flat comparison record that gets printed and logged."""
    start = time.perf_counter()
    top_k_chunks = retrieve_relevant_chunks(query, transcript_id, top_k=top_k)
    time_taken_top_k = time.perf_counter() - start

    start = time.perf_counter()
    threshold_result = retrieve_with_threshold(query, transcript_id)
    time_taken_threshold = time.perf_counter() - start

    top_k_results = [
        {
            "chunk_id": make_chunk_id(c.transcript_id, c.chunk_number),
            "score": c.score,
        }
        for c in top_k_chunks
    ]
    threshold_results = [
        {
            "chunk_id": make_chunk_id(c.transcript_id, c.chunk_number),
            "score": c.rerank_score,
        }
        for c in threshold_result.chunks
    ]

    top_k_ids = {r["chunk_id"] for r in top_k_results}
    threshold_ids = {r["chunk_id"] for r in threshold_results}
    overlap_count = len(top_k_ids & threshold_ids)

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "query": query,
        "transcript_id": transcript_id,
        "top_k_results": top_k_results,
        "threshold_results": threshold_results,
        "threshold_used": threshold_result.threshold_used,
        "time_taken_top_k": time_taken_top_k,
        "time_taken_threshold": time_taken_threshold,
        "overlap_count": overlap_count,
    }


def print_comparison(record: dict) -> None:
    """Print a side-by-side terminal comparison of the two modes."""
    col = 38

    print(
        f"\nquery: {record['query']!r}   transcript_id: {record['transcript_id']!r}\n"
    )
    print(f"{'TOP_K MODE':<{col}}{'THRESHOLD MODE':<{col}}")
    print(f"{'-' * (col - 2):<{col}}{'-' * (col - 2):<{col}}")

    top_k_lines = [
        f"{r['chunk_id']}  score={r['score']:.4f}" for r in record["top_k_results"]
    ] or ["(no results)"]
    threshold_lines = [
        f"{r['chunk_id']}  rerank={r['score']:.4f}" for r in record["threshold_results"]
    ] or ["(no results - not confident enough)"]

    for left, right in zip_longest(top_k_lines, threshold_lines, fillvalue=""):
        print(f"{left:<{col}}{right:<{col}}")

    print()
    print(f"threshold_used:       {record['threshold_used']}")
    print(f"time_taken_top_k:     {record['time_taken_top_k']:.4f}s")
    print(f"time_taken_threshold: {record['time_taken_threshold']:.4f}s")
    print(f"overlap_count:        {record['overlap_count']}")


def append_log(record: dict) -> None:
    """Append `record` as one JSON line to data/retrieval_comparison_log.jsonl,
    creating the file (and its parent dir) if needed."""
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def main() -> None:
    if len(sys.argv) < 3:
        print(
            "Usage: compare_retrieval.py <query> <transcript_id> [top_k]",
            file=sys.stderr,
        )
        sys.exit(1)

    query = sys.argv[1]
    transcript_id = sys.argv[2]
    top_k = int(sys.argv[3]) if len(sys.argv) > 3 else DEFAULT_TOP_K

    record = compare(query, transcript_id, top_k=top_k)
    print_comparison(record)
    append_log(record)
    print(f"\nAppended comparison to {LOG_PATH}")


if __name__ == "__main__":
    main()
