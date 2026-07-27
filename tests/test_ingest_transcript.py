"""
Offline tests for src/ingestion/loader.py::ingest_transcript and its
_upload_to_blob helper.

Mocks Azure Blob Storage's BlobServiceClient (same pattern as
tests/test_loader_download_transcript.py) so no real storage account
credentials or network call is needed.

No specs/*.md file matches src/ingestion, so most cases are derived from
the function's own docstring contract (Input/Output/Raises); the Blob
persistence cases follow specs/fix-ingest-blob-storage.md.
"""

import os
import uuid
from unittest.mock import MagicMock, patch

os.environ.setdefault("AZURE_STORAGE_ACCOUNT_NAME", "fakeaccount")
os.environ.setdefault("AZURE_STORAGE_ACCOUNT_KEY", "fakekey")
os.environ.setdefault("AZURE_STORAGE_CONTAINER_NAME", "fake-container")

from src.ingestion import loader


def _fake_blob_service(blob_url: str = "https://fakeaccount.blob.core.windows.net/fake-container/t.txt"):
    fake_blob_client = MagicMock()
    fake_blob_client.url = blob_url

    fake_container_client = MagicMock()
    fake_container_client.get_blob_client.return_value = fake_blob_client

    fake_blob_service = MagicMock()
    fake_blob_service.get_container_client.return_value = fake_container_client

    return fake_blob_service, fake_container_client, fake_blob_client


def test_ingest_transcript_persists_text_and_returns_id():
    fake_service, fake_container, fake_blob = _fake_blob_service()

    with patch.object(loader, "BlobServiceClient", return_value=fake_service):
        result = loader.ingest_transcript("hello world transcript")

    assert set(result.keys()) == {"transcript_id", "file_path"}
    uuid.UUID(result["transcript_id"])  # raises ValueError if not a valid uuid
    assert result["file_path"] == fake_blob.url
    fake_blob.upload_blob.assert_called_once_with(
        "hello world transcript", overwrite=True
    )
    print("PASS: ingest_transcript assigns a uuid and uploads the raw text to Blob Storage")


def test_ingest_transcript_generates_unique_ids_per_call():
    fake_service, fake_container, fake_blob = _fake_blob_service()

    with patch.object(loader, "BlobServiceClient", return_value=fake_service):
        first = loader.ingest_transcript("text one")
        second = loader.ingest_transcript("text two")

    assert first["transcript_id"] != second["transcript_id"]
    print("PASS: each ingest_transcript call gets a distinct transcript_id")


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


def test_ingest_transcript_does_not_call_blob_on_empty_text():
    with patch.object(loader, "BlobServiceClient") as mock_ctor:
        try:
            loader.ingest_transcript("")
        except ValueError:
            pass

    mock_ctor.assert_not_called()
    print("PASS: ingest_transcript raises before attempting any Blob call")


def test_upload_to_blob_uses_transcript_id_as_blob_name():
    fake_service, fake_container, fake_blob = _fake_blob_service()

    with patch.object(loader, "BlobServiceClient", return_value=fake_service):
        loader._upload_to_blob("abc-123", "some content")

    fake_container.get_blob_client.assert_called_once_with("abc-123.txt")
    print("PASS: _upload_to_blob writes to blob named '<transcript_id>.txt'")


def test_upload_to_blob_overwrites_existing_blob():
    fake_service, fake_container, fake_blob = _fake_blob_service()

    with patch.object(loader, "BlobServiceClient", return_value=fake_service):
        loader._upload_to_blob("abc-123", "some content")

    fake_blob.upload_blob.assert_called_once_with("some content", overwrite=True)
    print("PASS: _upload_to_blob overwrites an existing blob rather than raising")


def test_ingest_transcript_propagates_blob_upload_error():
    fake_blob_client = MagicMock()
    fake_blob_client.upload_blob.side_effect = RuntimeError("upload failed")

    fake_container_client = MagicMock()
    fake_container_client.get_blob_client.return_value = fake_blob_client

    fake_service = MagicMock()
    fake_service.get_container_client.return_value = fake_container_client

    with patch.object(loader, "BlobServiceClient", return_value=fake_service):
        try:
            loader.ingest_transcript("some text")
            raised = False
        except RuntimeError:
            raised = True

    assert raised is True
    print("PASS: a Blob Storage upload failure propagates rather than being swallowed")


if __name__ == "__main__":
    test_ingest_transcript_persists_text_and_returns_id()
    test_ingest_transcript_generates_unique_ids_per_call()
    test_ingest_transcript_raises_on_empty_text()
    test_ingest_transcript_raises_on_whitespace_only_text()
    test_ingest_transcript_does_not_call_blob_on_empty_text()
    test_upload_to_blob_uses_transcript_id_as_blob_name()
    test_upload_to_blob_overwrites_existing_blob()
    test_ingest_transcript_propagates_blob_upload_error()
    print("\nAll ingest_transcript tests passed.")
