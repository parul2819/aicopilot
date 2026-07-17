"""
Smoke test for the embed-and-index pipeline (src/embeddings).

Runs entirely offline: StatusTracker/embedder/vector_store calls are
monkeypatched so no real Azure OpenAI / Azure AI Search / Azure Table
Storage credentials are needed. Verifies the behaviors called out in
specs/embedd-and-vectordb.md:
  - empty/whitespace chunks are skipped, not sent to the embedding API
  - a batch that fails upsert is not checkpointed, and is retried/redone
    on the next run instead of being silently skipped
  - a batch that succeeds is checkpointed and skipped on a later re-run
    (resumability), without being re-embedded or re-upserted
"""

from unittest.mock import patch

from src.embeddings import pipeline
from src.embeddings.vector_store import make_chunk_id
from src.models.schemas import DocumentChunk

FAKE_VECTOR_DIM = 4


class FakeStatusTracker:
    """In-memory stand-in for the real Azure Table Storage StatusTracker."""

    def __init__(self):
        self._done = set()

    def is_batch_done(self, transcript_id, batch_index):
        return (transcript_id, batch_index) in self._done

    def mark_batch_done(self, transcript_id, batch_index, chunk_numbers):
        self._done.add((transcript_id, batch_index))

    def close(self):
        pass


def fake_embed_texts(texts):
    return [[0.1] * FAKE_VECTOR_DIM for _ in texts]


def make_chunks(transcript_id, texts):
    return [
        DocumentChunk(transcript_id=transcript_id, chunk_number=i, text=t)
        for i, t in enumerate(texts)
    ]


def test_chunk_id_is_stable_and_idempotent():
    assert make_chunk_id("abc", 0) == "abc_0"
    assert make_chunk_id("abc", 0) == make_chunk_id("abc", 0)
    print("PASS: chunk id is stable")


def test_empty_chunks_are_skipped():
    with (
        patch.object(pipeline, "StatusTracker", FakeStatusTracker),
        patch.object(pipeline, "embed_texts", fake_embed_texts),
        patch.object(pipeline, "ensure_index_exists", lambda vector_dimensions: None),
        patch.object(pipeline, "upsert_chunks", lambda chunks, vectors: None),
    ):

        chunks = make_chunks("t1", ["hello world", "   ", "", "second chunk"])
        result = pipeline.embed_and_index_transcript("t1", chunks, batch_size=10)

    assert result["total_chunks"] == 4
    assert result["skipped_empty"] == 2
    assert result["indexed"] == 2
    assert result["success"] is True
    print("PASS: empty/whitespace chunks skipped, non-empty ones indexed:", result)


def test_failed_batch_is_not_checkpointed_and_is_retried():
    shared_tracker = FakeStatusTracker()
    calls = {"upsert": 0}

    def flaky_upsert(chunks, vectors):
        calls["upsert"] += 1
        if calls["upsert"] == 1:
            raise RuntimeError("simulated Azure Search failure")

    with (
        patch.object(pipeline, "StatusTracker", lambda: shared_tracker),
        patch.object(pipeline, "embed_texts", fake_embed_texts),
        patch.object(pipeline, "ensure_index_exists", lambda vector_dimensions: None),
        patch.object(pipeline, "upsert_chunks", flaky_upsert),
    ):

        chunks = make_chunks("t2", ["a", "b"])

        first = pipeline.embed_and_index_transcript("t2", chunks, batch_size=10)
        assert first["failed_batches"] == [0]
        assert first["indexed"] == 0
        assert first["success"] is False

        second = pipeline.embed_and_index_transcript("t2", chunks, batch_size=10)
        assert second["failed_batches"] == []
        assert second["indexed"] == 2
        assert second["success"] is True

    assert calls["upsert"] == 2
    print("PASS: failed batch not checkpointed, retried successfully on next run")


def test_completed_batch_is_skipped_on_resume():
    shared_tracker = FakeStatusTracker()
    embed_calls = {"count": 0}

    def counting_embed(texts):
        embed_calls["count"] += 1
        return fake_embed_texts(texts)

    with (
        patch.object(pipeline, "StatusTracker", lambda: shared_tracker),
        patch.object(pipeline, "embed_texts", counting_embed),
        patch.object(pipeline, "ensure_index_exists", lambda vector_dimensions: None),
        patch.object(pipeline, "upsert_chunks", lambda chunks, vectors: None),
    ):

        chunks = make_chunks("t3", ["a", "b"])
        pipeline.embed_and_index_transcript("t3", chunks, batch_size=10)
        pipeline.embed_and_index_transcript("t3", chunks, batch_size=10)

    assert embed_calls["count"] == 1
    print("PASS: already-embedded batch is skipped on resume (not re-embedded)")


if __name__ == "__main__":
    test_chunk_id_is_stable_and_idempotent()
    test_empty_chunks_are_skipped()
    test_failed_batch_is_not_checkpointed_and_is_retried()
    test_completed_batch_is_skipped_on_resume()
    print("\nAll embed-and-index pipeline smoke tests passed.")
