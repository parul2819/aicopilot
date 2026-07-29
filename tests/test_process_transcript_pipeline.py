"""
Offline tests for src/pipeline.py::process_transcript.

The existing tests/test_pipeline.py is a live smoke script (calls
process_transcript directly against real Azure Blob/OpenAI/Search, no
mocking, no asserts, no PASS output) -- it belongs to the "live smoke
test" category described in CLAUDE.md, not the offline/mocked category.
This file adds offline coverage for process_transcript's own logic: that
it wires download_transcript -> chunk_transcript -> embed_and_index_transcript
together correctly (calling each with the right arguments, in order,
returning the final stage's result unchanged), and that a failure in any
stage propagates rather than being swallowed. No specs/*.md file exists
specifically for src/pipeline.py, so these cases are derived from the
function's own docstring contract (Input/Output/Purpose) in
src/pipeline.py, plus the general "propagate infrastructure failures"
convention used elsewhere in this codebase (see e.g.
retrieve_relevant_chunks / extract_action_items).

Azure SDK calls themselves are never invoked here: download_transcript,
chunk_transcript, and embed_and_index_transcript are monkeypatched on the
src.pipeline module directly, since that's what process_transcript calls.
"""

from unittest.mock import patch

from src import pipeline
from src.models.schemas import DocumentChunk


def _fake_chunks(transcript_id, texts):
    return [
        DocumentChunk(transcript_id=transcript_id, chunk_number=i, text=t)
        for i, t in enumerate(texts)
    ]


def test_process_transcript_wires_stages_together_in_order():
    calls = []

    def fake_download(transcript_id):
        calls.append(("download", transcript_id))
        return "raw transcript text"

    def fake_chunk(transcript_id, text):
        calls.append(("chunk", transcript_id, text))
        return _fake_chunks(transcript_id, ["chunk one", "chunk two"])

    def fake_embed_and_index(transcript_id, chunks):
        calls.append(("embed_and_index", transcript_id, [c.text for c in chunks]))
        return {
            "transcript_id": transcript_id,
            "total_chunks": len(chunks),
            "skipped_empty": 0,
            "indexed": len(chunks),
            "failed_batches": [],
            "success": True,
        }

    with (
        patch.object(pipeline, "download_transcript", fake_download),
        patch.object(pipeline, "chunk_transcript", fake_chunk),
        patch.object(pipeline, "embed_and_index_transcript", fake_embed_and_index),
    ):
        result = pipeline.process_transcript("t1")

    assert calls == [
        ("download", "t1"),
        ("chunk", "t1", "raw transcript text"),
        ("embed_and_index", "t1", ["chunk one", "chunk two"]),
    ]
    assert result == {
        "transcript_id": "t1",
        "total_chunks": 2,
        "skipped_empty": 0,
        "indexed": 2,
        "failed_batches": [],
        "success": True,
    }
    print(
        "PASS: process_transcript calls download -> chunk -> embed_and_index in order"
    )


def test_process_transcript_returns_embed_and_index_result_unchanged():
    sentinel_result = {"success": False, "failed_batches": [1, 2], "indexed": 0}

    with (
        patch.object(pipeline, "download_transcript", lambda tid: "text"),
        patch.object(pipeline, "chunk_transcript", lambda tid, text: []),
        patch.object(
            pipeline, "embed_and_index_transcript", lambda tid, chunks: sentinel_result
        ),
    ):
        result = pipeline.process_transcript("t2")

    assert result is sentinel_result
    print(
        "PASS: process_transcript returns embed_and_index_transcript's result unchanged"
    )


def test_process_transcript_propagates_download_failure_without_calling_later_stages():
    def failing_download(transcript_id):
        raise RuntimeError("blob not found")

    chunk_called = {"n": 0}
    embed_called = {"n": 0}

    with (
        patch.object(pipeline, "download_transcript", failing_download),
        patch.object(
            pipeline,
            "chunk_transcript",
            lambda tid, text: chunk_called.__setitem__("n", chunk_called["n"] + 1),
        ),
        patch.object(
            pipeline,
            "embed_and_index_transcript",
            lambda tid, chunks: embed_called.__setitem__("n", embed_called["n"] + 1),
        ),
    ):
        try:
            pipeline.process_transcript("missing-transcript")
            raised = False
        except RuntimeError:
            raised = True

    assert raised is True
    assert chunk_called["n"] == 0
    assert embed_called["n"] == 0
    print(
        "PASS: a download_transcript failure propagates and short-circuits "
        "chunk_transcript/embed_and_index_transcript"
    )


def test_process_transcript_propagates_chunk_transcript_failure():
    def failing_chunk(transcript_id, text):
        raise ValueError("bad transcript text")

    embed_called = {"n": 0}

    with (
        patch.object(pipeline, "download_transcript", lambda tid: "text"),
        patch.object(pipeline, "chunk_transcript", failing_chunk),
        patch.object(
            pipeline,
            "embed_and_index_transcript",
            lambda tid, chunks: embed_called.__setitem__("n", embed_called["n"] + 1),
        ),
    ):
        try:
            pipeline.process_transcript("t3")
            raised = False
        except ValueError:
            raised = True

    assert raised is True
    assert embed_called["n"] == 0
    print(
        "PASS: a chunk_transcript failure propagates and short-circuits "
        "embed_and_index_transcript"
    )


def test_process_transcript_propagates_embed_and_index_failure():
    with (
        patch.object(pipeline, "download_transcript", lambda tid: "text"),
        patch.object(
            pipeline, "chunk_transcript", lambda tid, text: _fake_chunks(tid, ["a"])
        ),
        patch.object(
            pipeline,
            "embed_and_index_transcript",
            lambda tid, chunks: (_ for _ in ()).throw(
                RuntimeError("search index down")
            ),
        ),
    ):
        try:
            pipeline.process_transcript("t4")
            raised = False
        except RuntimeError:
            raised = True

    assert raised is True
    print("PASS: an embed_and_index_transcript failure propagates, not swallowed")


if __name__ == "__main__":
    test_process_transcript_wires_stages_together_in_order()
    test_process_transcript_returns_embed_and_index_result_unchanged()
    test_process_transcript_propagates_download_failure_without_calling_later_stages()
    test_process_transcript_propagates_chunk_transcript_failure()
    test_process_transcript_propagates_embed_and_index_failure()
    print("\nAll process_transcript pipeline tests passed.")
