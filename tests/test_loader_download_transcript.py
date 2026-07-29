"""
Offline tests for src/ingestion/loader.py::download_transcript.

Mocks Azure Blob Storage's BlobServiceClient so no real storage account
credentials or network call is needed. The only existing coverage of
download_transcript is tests/test_blob_chunk.py, a live smoke script (no
asserts, no mocking, requires a real Azure Blob container) -- this file
adds the missing offline/assert-based coverage for the same function.

No specs/*.md file matches src/ingestion, so these cases are derived from
download_transcript's own docstring contract (Input/Output/Purpose): it
downloads the blob named "<transcript_id>.txt" from the configured
container and returns its decoded text.
"""

import os
from unittest.mock import MagicMock, patch

os.environ.setdefault("AZURE_STORAGE_ACCOUNT_NAME", "fakeaccount")
os.environ.setdefault("AZURE_STORAGE_ACCOUNT_KEY", "fakekey")
os.environ.setdefault("AZURE_STORAGE_CONTAINER_NAME", "fake-container")

from src.ingestion import loader


def _fake_blob_service(blob_text: bytes):
    fake_blob_client = MagicMock()
    fake_blob_client.download_blob.return_value.readall.return_value = blob_text

    fake_container_client = MagicMock()
    fake_container_client.get_blob_client.return_value = fake_blob_client

    fake_blob_service = MagicMock()
    fake_blob_service.get_container_client.return_value = fake_container_client

    return fake_blob_service, fake_container_client, fake_blob_client


def test_download_transcript_returns_decoded_text():
    fake_service, fake_container, fake_blob = _fake_blob_service(
        "hello from blob storage".encode("utf-8")
    )

    with patch.object(loader, "BlobServiceClient", return_value=fake_service):
        result = loader.download_transcript("t1")

    assert result == "hello from blob storage"
    print("PASS: download_transcript returns the blob's UTF-8 decoded text")


def test_download_transcript_uses_transcript_id_as_blob_name():
    fake_service, fake_container, fake_blob = _fake_blob_service(b"content")

    with patch.object(loader, "BlobServiceClient", return_value=fake_service):
        loader.download_transcript("abc-123")

    fake_container.get_blob_client.assert_called_once_with("abc-123.txt")
    print("PASS: download_transcript fetches the blob named '<transcript_id>.txt'")


def test_download_transcript_uses_configured_container_name():
    fake_service, fake_container, fake_blob = _fake_blob_service(b"content")

    with patch.object(loader, "BlobServiceClient", return_value=fake_service):
        loader.download_transcript("t1")

    fake_service.get_container_client.assert_called_once_with("fake-container")
    print(
        "PASS: download_transcript reads from the configured AZURE_STORAGE_CONTAINER_NAME"
    )


def test_download_transcript_builds_account_url_from_env():
    fake_service, fake_container, fake_blob = _fake_blob_service(b"content")

    with patch.object(
        loader, "BlobServiceClient", return_value=fake_service
    ) as mock_ctor:
        loader.download_transcript("t1")

    _, kwargs = mock_ctor.call_args
    assert kwargs["account_url"] == "https://fakeaccount.blob.core.windows.net"
    print(
        "PASS: download_transcript builds the blob account URL from AZURE_STORAGE_ACCOUNT_NAME"
    )


def test_download_transcript_propagates_blob_download_error():
    fake_blob_client = MagicMock()
    fake_blob_client.download_blob.side_effect = RuntimeError("blob not found")

    fake_container_client = MagicMock()
    fake_container_client.get_blob_client.return_value = fake_blob_client

    fake_service = MagicMock()
    fake_service.get_container_client.return_value = fake_container_client

    with patch.object(loader, "BlobServiceClient", return_value=fake_service):
        try:
            loader.download_transcript("missing-transcript")
            raised = False
        except RuntimeError:
            raised = True

    assert raised is True
    print(
        "PASS: a Blob Storage download failure propagates rather than being swallowed"
    )


if __name__ == "__main__":
    test_download_transcript_returns_decoded_text()
    test_download_transcript_uses_transcript_id_as_blob_name()
    test_download_transcript_uses_configured_container_name()
    test_download_transcript_builds_account_url_from_env()
    test_download_transcript_propagates_blob_download_error()
    print("\nAll download_transcript tests passed.")
