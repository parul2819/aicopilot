"""
Offline tests for src/ingestion/loader.py::ingest_transcript and its
_save_to_local_storage helper.

Runs entirely offline: writes go to a throwaway temp directory (via
patching loader.RAW_TRANSCRIPTS_DIR), so no real Azure Blob Storage
credentials or network calls are needed. download_transcript (the
Azure Blob read path) is exercised elsewhere as a live smoke test
(tests/test_blob_chunk.py) and is intentionally not duplicated here.

No specs/*.md file matches src/ingestion, so these cases are derived
from the function's own docstring contract (Input/Output/Raises).
"""

import shutil
import uuid
from pathlib import Path
from unittest.mock import patch

from src.ingestion import loader

TEST_TMP_DIR = Path(__file__).parent / "_tmp_ingest_test"


def _cleanup():
    if TEST_TMP_DIR.exists():
        shutil.rmtree(TEST_TMP_DIR)


def test_ingest_transcript_persists_text_and_returns_id():
    _cleanup()
    try:
        with patch.object(loader, "RAW_TRANSCRIPTS_DIR", TEST_TMP_DIR):
            result = loader.ingest_transcript("hello world transcript")

        assert set(result.keys()) == {"transcript_id", "file_path"}
        uuid.UUID(result["transcript_id"])  # raises ValueError if not a valid uuid

        saved_path = Path(result["file_path"])
        assert saved_path.exists()
        assert saved_path.read_text(encoding="utf-8") == "hello world transcript"
        print(
            "PASS: ingest_transcript assigns a uuid and persists the raw text to disk"
        )
    finally:
        _cleanup()


def test_ingest_transcript_generates_unique_ids_per_call():
    _cleanup()
    try:
        with patch.object(loader, "RAW_TRANSCRIPTS_DIR", TEST_TMP_DIR):
            first = loader.ingest_transcript("text one")
            second = loader.ingest_transcript("text two")

        assert first["transcript_id"] != second["transcript_id"]
        assert first["file_path"] != second["file_path"]
        print("PASS: each ingest_transcript call gets a distinct transcript_id")
    finally:
        _cleanup()


def test_ingest_transcript_raises_on_empty_text():
    try:
        loader.ingest_transcript("")
        raised = False
    except ValueError:
        raised = True
    assert raised is True
    print("PASS: ingest_transcript raises ValueError on empty text")


def test_ingest_transcript_raises_on_whitespace_only_text():
    try:
        loader.ingest_transcript("   \n\t  ")
        raised = False
    except ValueError:
        raised = True
    assert raised is True
    print("PASS: ingest_transcript raises ValueError on whitespace-only text")


def test_save_to_local_storage_writes_file_named_after_transcript_id():
    _cleanup()
    try:
        with patch.object(loader, "RAW_TRANSCRIPTS_DIR", TEST_TMP_DIR):
            path = loader._save_to_local_storage("abc-123", "some content")

        assert path.name == "abc-123.txt"
        assert path.read_text(encoding="utf-8") == "some content"
        print("PASS: _save_to_local_storage writes to <transcript_id>.txt")
    finally:
        _cleanup()


if __name__ == "__main__":
    test_ingest_transcript_persists_text_and_returns_id()
    test_ingest_transcript_generates_unique_ids_per_call()
    test_ingest_transcript_raises_on_empty_text()
    test_ingest_transcript_raises_on_whitespace_only_text()
    test_save_to_local_storage_writes_file_named_after_transcript_id()
    print("\nAll ingest_transcript tests passed.")
