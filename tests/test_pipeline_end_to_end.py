"""
Offline tests for run_end_to_end in src/pipeline.py.

Mocks ingest_transcript, process_transcript, and orchestrate_transcript
directly on the src.pipeline module — no real Azure Blob Storage, Azure AI
Search, or LLM calls. Confirms run_end_to_end calls all three in order and
assembles the return dict correctly. See specs/end-to-end-pipeline.md.
"""

from unittest.mock import patch

from src import pipeline
from src.models.schemas import ActionItem, ValidatedItem


def _make_validated_item() -> ValidatedItem:
    return ValidatedItem(
        item=ActionItem(
            task="Fix refund bug",
            owner="Alice",
            priority="high",
            type="bug",
            source_snippet="Alice will fix the refund bug by Friday.",
        ),
        flags=[],
        confidence="high",
        needs_review=False,
    )


def test_run_end_to_end_calls_stages_in_order_and_assembles_result():
    calls = []

    def fake_ingest_transcript(text):
        calls.append(("ingest_transcript", text))
        return {"transcript_id": "abc-123", "file_path": "https://blob/abc-123.txt"}

    def fake_process_transcript(transcript_id):
        calls.append(("process_transcript", transcript_id))
        return {
            "transcript_id": transcript_id,
            "total_chunks": 2,
            "skipped_empty": 0,
            "indexed": 2,
            "failed_batches": 0,
            "success": True,
        }

    validated_items = [_make_validated_item()]

    def fake_orchestrate_transcript(transcript_id):
        calls.append(("orchestrate_transcript", transcript_id))
        return validated_items

    with (
        patch.object(pipeline, "ingest_transcript", side_effect=fake_ingest_transcript),
        patch.object(
            pipeline, "process_transcript", side_effect=fake_process_transcript
        ),
        patch.object(
            pipeline, "orchestrate_transcript", side_effect=fake_orchestrate_transcript
        ),
    ):
        result = pipeline.run_end_to_end("some meeting transcript text...")

    assert [name for name, _ in calls] == [
        "ingest_transcript",
        "process_transcript",
        "orchestrate_transcript",
    ]
    assert calls[0][1] == "some meeting transcript text..."
    assert calls[1][1] == "abc-123"
    assert calls[2][1] == "abc-123"

    assert result == {
        "transcript_id": "abc-123",
        "processing_result": {
            "transcript_id": "abc-123",
            "total_chunks": 2,
            "skipped_empty": 0,
            "indexed": 2,
            "failed_batches": 0,
            "success": True,
        },
        "validated_items": validated_items,
    }
    print(
        "PASS: run_end_to_end calls ingest/process/orchestrate in order and assembles result"
    )


def test_run_end_to_end_propagates_ingest_value_error():
    with (
        patch.object(
            pipeline,
            "ingest_transcript",
            side_effect=ValueError("Transcript text must not be empty."),
        ),
        patch.object(pipeline, "process_transcript") as fake_process,
        patch.object(pipeline, "orchestrate_transcript") as fake_orchestrate,
    ):
        try:
            pipeline.run_end_to_end("")
            raised = False
        except ValueError:
            raised = True

    assert raised is True
    fake_process.assert_not_called()
    fake_orchestrate.assert_not_called()
    print(
        "PASS: run_end_to_end propagates ValueError from ingest_transcript "
        "and skips later stages"
    )


if __name__ == "__main__":
    test_run_end_to_end_calls_stages_in_order_and_assembles_result()
    test_run_end_to_end_propagates_ingest_value_error()
    print("\nAll end-to-end pipeline tests passed.")
