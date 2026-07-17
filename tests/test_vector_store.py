"""
Offline tests for src/embeddings/vector_store.py.

Mocks Azure AI Search's SearchIndexClient / SearchClient so no real
endpoint/API key or network call is needed. Covers make_chunk_id
(idempotent id), ensure_index_exists (create vs. skip), and upsert_chunks
(success vs. partial-failure), per specs/embedd-and-vectordb.md.
"""

import os
from unittest.mock import MagicMock, patch

os.environ.setdefault("AZURE_SEARCH_ENDPOINT", "https://fake.search.windows.net")
os.environ.setdefault("AZURE_SEARCH_API_KEY", "fake-search-key")
os.environ.setdefault("AZURE_SEARCH_INDEX_NAME", "fake-index")

from azure.core.exceptions import ResourceNotFoundError

from src.embeddings import vector_store
from src.models.schemas import DocumentChunk


def test_make_chunk_id_is_deterministic_and_idempotent():
    assert vector_store.make_chunk_id("t1", 3) == "t1_3"
    assert vector_store.make_chunk_id("t1", 3) == vector_store.make_chunk_id("t1", 3)
    print("PASS: make_chunk_id builds a stable id from transcript_id + chunk_number")


def test_ensure_index_exists_skips_creation_when_index_already_exists():
    vector_store._index_client = None
    fake_index_client = MagicMock()
    fake_index_client.get_index.return_value = MagicMock()  # exists, no error raised

    with patch.object(
        vector_store, "SearchIndexClient", return_value=fake_index_client
    ):
        vector_store.ensure_index_exists(vector_dimensions=4)

    fake_index_client.get_index.assert_called_once_with("fake-index")
    fake_index_client.create_index.assert_not_called()
    print("PASS: ensure_index_exists does not recreate an already-existing index")


def test_ensure_index_exists_creates_index_when_missing():
    vector_store._index_client = None
    fake_index_client = MagicMock()
    fake_index_client.get_index.side_effect = ResourceNotFoundError("not found")

    with patch.object(
        vector_store, "SearchIndexClient", return_value=fake_index_client
    ):
        vector_store.ensure_index_exists(vector_dimensions=8)

    assert fake_index_client.create_index.call_count == 1
    created_index = fake_index_client.create_index.call_args[0][0]
    field_names = [f.name for f in created_index.fields]
    assert field_names == [
        "id",
        "transcript_id",
        "chunk_number",
        "content",
        "content_vector",
    ]
    print(
        "PASS: ensure_index_exists creates the index with expected fields when missing"
    )


def test_upsert_chunks_success_builds_correct_documents():
    vector_store._search_client = None
    fake_search_client = MagicMock()
    fake_search_client.merge_or_upload_documents.return_value = [
        MagicMock(succeeded=True),
        MagicMock(succeeded=True),
    ]

    chunks = [
        DocumentChunk(transcript_id="t1", chunk_number=0, text="hello"),
        DocumentChunk(transcript_id="t1", chunk_number=1, text="world"),
    ]
    vectors = [[0.1, 0.2], [0.3, 0.4]]

    with patch.object(vector_store, "SearchClient", return_value=fake_search_client):
        vector_store.upsert_chunks(chunks, vectors)

    documents = fake_search_client.merge_or_upload_documents.call_args.kwargs[
        "documents"
    ]
    assert documents[0] == {
        "id": "t1_0",
        "transcript_id": "t1",
        "chunk_number": 0,
        "content": "hello",
        "content_vector": [0.1, 0.2],
    }
    print(
        "PASS: upsert_chunks builds the expected idempotent documents and upserts them"
    )


def test_upsert_chunks_raises_on_partial_failure():
    vector_store._search_client = None
    fake_search_client = MagicMock()
    fake_search_client.merge_or_upload_documents.return_value = [
        MagicMock(succeeded=True),
        MagicMock(succeeded=False),
    ]

    chunks = [
        DocumentChunk(transcript_id="t1", chunk_number=0, text="hello"),
        DocumentChunk(transcript_id="t1", chunk_number=1, text="world"),
    ]
    vectors = [[0.1], [0.2]]

    with (
        patch.object(vector_store, "SearchClient", return_value=fake_search_client),
        patch("src.embeddings._retry.time.sleep", return_value=None),
    ):
        try:
            vector_store.upsert_chunks(chunks, vectors)
            raised = False
        except RuntimeError:
            raised = True

    assert raised is True
    print(
        "PASS: upsert_chunks raises RuntimeError when Azure Search reports a failed document"
    )


if __name__ == "__main__":
    test_make_chunk_id_is_deterministic_and_idempotent()
    test_ensure_index_exists_skips_creation_when_index_already_exists()
    test_ensure_index_exists_creates_index_when_missing()
    test_upsert_chunks_success_builds_correct_documents()
    test_upsert_chunks_raises_on_partial_failure()
    print("\nAll vector_store tests passed.")
