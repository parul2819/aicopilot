"""
Offline tests for src/embeddings/status_tracker.py::StatusTracker.

Mocks Azure Table Storage's TableServiceClient so no real storage
account credentials or network call is needed. Covers table
creation/reuse, is_batch_done, mark_batch_done, and close(), per
specs/embedd-and-vectordb.md's checkpointing/resumability behavior.
"""

import os
from unittest.mock import MagicMock, patch

os.environ.setdefault("AZURE_STORAGE_ACCOUNT_NAME", "fakeaccount")
os.environ.setdefault("AZURE_STORAGE_ACCOUNT_KEY", "fakekey")

from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError

from src.embeddings.status_tracker import StatusTracker


def _make_tracker(fake_service_client):
    with patch(
        "src.embeddings.status_tracker.TableServiceClient",
        return_value=fake_service_client,
    ):
        return StatusTracker()


def test_init_creates_table_when_missing():
    fake_service_client = MagicMock()
    fake_table_client = MagicMock()
    fake_service_client.create_table.return_value = fake_table_client

    tracker = _make_tracker(fake_service_client)

    fake_service_client.create_table.assert_called_once_with("EmbeddingStatus")
    fake_service_client.get_table_client.assert_not_called()
    assert tracker._table_client is fake_table_client
    print("PASS: StatusTracker creates the table when it doesn't already exist")


def test_init_reuses_existing_table_when_already_created():
    fake_service_client = MagicMock()
    fake_service_client.create_table.side_effect = ResourceExistsError("already exists")
    fake_table_client = MagicMock()
    fake_service_client.get_table_client.return_value = fake_table_client

    tracker = _make_tracker(fake_service_client)

    fake_service_client.get_table_client.assert_called_once_with("EmbeddingStatus")
    assert tracker._table_client is fake_table_client
    print(
        "PASS: StatusTracker falls back to the existing table when create_table says it already exists"
    )


def test_is_batch_done_true_when_entity_found():
    fake_service_client = MagicMock()
    fake_table_client = MagicMock()
    fake_service_client.create_table.return_value = fake_table_client
    fake_table_client.get_entity.return_value = {"PartitionKey": "t1", "RowKey": "0"}

    tracker = _make_tracker(fake_service_client)
    assert tracker.is_batch_done("t1", 0) is True
    fake_table_client.get_entity.assert_called_once_with(
        partition_key="t1", row_key="0"
    )
    print("PASS: is_batch_done returns True when a checkpoint entity exists")


def test_is_batch_done_false_when_entity_missing():
    fake_service_client = MagicMock()
    fake_table_client = MagicMock()
    fake_service_client.create_table.return_value = fake_table_client
    fake_table_client.get_entity.side_effect = ResourceNotFoundError("missing")

    tracker = _make_tracker(fake_service_client)
    assert tracker.is_batch_done("t1", 5) is False
    print("PASS: is_batch_done returns False when no checkpoint entity exists")


def test_mark_batch_done_upserts_entity_with_expected_fields():
    fake_service_client = MagicMock()
    fake_table_client = MagicMock()
    fake_service_client.create_table.return_value = fake_table_client

    tracker = _make_tracker(fake_service_client)
    tracker.mark_batch_done("t1", 2, [4, 5, 6])

    args, _kwargs = fake_table_client.upsert_entity.call_args
    entity = args[0]
    assert entity["PartitionKey"] == "t1"
    assert entity["RowKey"] == "2"
    assert entity["chunk_numbers"] == "[4, 5, 6]"
    assert "embedded_at" in entity
    print(
        "PASS: mark_batch_done upserts an entity with partition/row keys and chunk numbers"
    )


def test_close_closes_underlying_table_client():
    fake_service_client = MagicMock()
    fake_table_client = MagicMock()
    fake_service_client.create_table.return_value = fake_table_client

    tracker = _make_tracker(fake_service_client)
    tracker.close()
    fake_table_client.close.assert_called_once()
    print("PASS: close() closes the underlying table client")


if __name__ == "__main__":
    test_init_creates_table_when_missing()
    test_init_reuses_existing_table_when_already_created()
    test_is_batch_done_true_when_entity_found()
    test_is_batch_done_false_when_entity_missing()
    test_mark_batch_done_upserts_entity_with_expected_fields()
    test_close_closes_underlying_table_client()
    print("\nAll status_tracker tests passed.")
