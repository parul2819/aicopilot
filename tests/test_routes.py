"""
Offline tests for src/api/routes.py.

Uses FastAPI's TestClient and mocks run_end_to_end/insert_items_for_review/
decide_item/_get_table_client at the routes.py boundary (the names as
imported into that module) — no real Azure/LLM calls. See
specs/api-layer.md.
"""

from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from src.api import routes
from src.models.schemas import ActionItem, ValidatedItem


def _make_item(task: str = "Fix refund bug") -> ValidatedItem:
    return ValidatedItem(
        item=ActionItem(
            task=task,
            owner="Alice",
            priority="high",
            type="bug",
            source_snippet="Alice will fix the refund bug by Friday.",
        ),
        flags=[],
        confidence="high",
        needs_review=False,
    )


def _client() -> TestClient:
    return TestClient(routes.create_app())


def test_create_transcript_success_inserts_items_for_review():
    item = _make_item()
    with (
        patch.object(
            routes,
            "run_end_to_end",
            return_value={
                "transcript_id": "t1",
                "processing_result": {"indexed": 1},
                "validated_items": [item],
            },
        ) as fake_run,
        patch.object(
            routes,
            "insert_items_for_review",
            return_value=[{"partition_key": "t1", "row_key": "r1", "task": "Fix refund bug"}],
        ) as fake_insert,
    ):
        response = _client().post("/transcripts", json={"text": "meeting notes"})

    fake_run.assert_called_once_with("meeting notes")
    fake_insert.assert_called_once_with([item], "t1")
    assert response.status_code == 200
    assert response.json() == {
        "transcript_id": "t1",
        "items": [{"partition_key": "t1", "row_key": "r1", "task": "Fix refund bug"}],
    }
    print("PASS: POST /transcripts success inserts items for review")


def test_create_transcript_value_error_returns_400():
    with patch.object(routes, "run_end_to_end", side_effect=ValueError("Transcript text must not be empty.")):
        response = _client().post("/transcripts", json={"text": ""})

    assert response.status_code == 400
    assert response.json()["detail"] == "Transcript text must not be empty."
    print("PASS: POST /transcripts with bad input returns 400")


def test_create_transcript_unexpected_error_returns_500():
    with patch.object(routes, "run_end_to_end", side_effect=RuntimeError("Azure Search is down")):
        response = _client().post("/transcripts", json={"text": "meeting notes"})

    assert response.status_code == 500
    assert "Azure Search is down" not in response.text
    print("PASS: POST /transcripts with unexpected error returns 500 without leaking internals")


def test_get_transcript_items_queries_pending_for_partition():
    fake_table_client = MagicMock()
    fake_table_client.query_entities.return_value = [
        {"PartitionKey": "t1", "RowKey": "r1", "task": "Fix refund bug", "status": "pending"}
    ]

    with patch.object(routes, "_get_table_client", return_value=fake_table_client):
        response = _client().get("/transcripts/t1/items")

    fake_table_client.query_entities.assert_called_once_with(
        query_filter="PartitionKey eq @transcript_id and status eq 'pending'",
        parameters={"transcript_id": "t1"},
    )
    assert response.status_code == 200
    assert response.json() == [
        {"PartitionKey": "t1", "RowKey": "r1", "task": "Fix refund bug", "status": "pending"}
    ]
    print("PASS: GET /transcripts/{id}/items filters by partition and pending status")


def test_get_transcript_items_unexpected_error_returns_500():
    with patch.object(routes, "_get_table_client", side_effect=RuntimeError("table down")):
        response = _client().get("/transcripts/t1/items")

    assert response.status_code == 500
    print("PASS: GET /transcripts/{id}/items with unexpected error returns 500")


def test_approve_item_success_calls_decide_item():
    updated = {
        "PartitionKey": "t1",
        "RowKey": "r1",
        "task": "Fix refund bug",
        "status": "approved",
        "decided_by": "Alice",
    }
    with patch.object(routes, "decide_item", return_value=updated) as fake_decide:
        response = _client().post("/items/t1/r1/approve", json={"reviewer": "Alice"})

    fake_decide.assert_called_once_with("t1", "r1", "approve", "Alice")
    assert response.status_code == 200
    assert response.json() == updated
    print("PASS: POST /items/{pk}/{rk}/approve calls decide_item with 'approve'")


def test_reject_item_success_calls_decide_item():
    updated = {
        "PartitionKey": "t1",
        "RowKey": "r1",
        "task": "Fix refund bug",
        "status": "rejected",
        "decided_by": "Bob",
    }
    with patch.object(routes, "decide_item", return_value=updated) as fake_decide:
        response = _client().post("/items/t1/r1/reject", json={"reviewer": "Bob"})

    fake_decide.assert_called_once_with("t1", "r1", "reject", "Bob")
    assert response.status_code == 200
    assert response.json() == updated
    print("PASS: POST /items/{pk}/{rk}/reject calls decide_item with 'reject'")


def test_approve_item_boards_push_failure_returns_502():
    updated = {
        "PartitionKey": "t1",
        "RowKey": "r1",
        "task": "Fix refund bug",
        "status": "pending",
        "decided_by": "Alice",
    }
    with patch.object(routes, "decide_item", return_value=updated) as fake_decide:
        response = _client().post("/items/t1/r1/approve", json={"reviewer": "Alice"})

    fake_decide.assert_called_once_with("t1", "r1", "approve", "Alice")
    assert response.status_code == 502
    assert "Fix refund bug" in response.json()["detail"]
    print("PASS: approve where decide_item leaves status 'pending' returns 502, not 200")


def test_decide_item_value_error_returns_400():
    with patch.object(routes, "decide_item", side_effect=ValueError("Invalid decision: 'maybe'")):
        response = _client().post("/items/t1/r1/approve", json={"reviewer": "Alice"})

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid decision: 'maybe'"
    print("PASS: decide_item ValueError surfaces as 400")


def test_decide_item_unexpected_error_returns_500():
    with patch.object(routes, "decide_item", side_effect=RuntimeError("Boards down")):
        response = _client().post("/items/t1/r1/approve", json={"reviewer": "Alice"})

    assert response.status_code == 500
    assert "Boards down" not in response.text
    print("PASS: decide_item unexpected error returns 500 without leaking internals")


def test_get_pending_items_queries_without_partition_filter():
    fake_table_client = MagicMock()
    fake_table_client.query_entities.return_value = [
        {"PartitionKey": "t1", "RowKey": "r1", "task": "Fix refund bug", "status": "pending"},
        {"PartitionKey": "t2", "RowKey": "r2", "task": "Write docs", "status": "pending"},
    ]

    with patch.object(routes, "_get_table_client", return_value=fake_table_client):
        response = _client().get("/items/pending")

    fake_table_client.query_entities.assert_called_once_with(query_filter="status eq 'pending'")
    assert response.status_code == 200
    assert len(response.json()) == 2
    print("PASS: GET /items/pending returns pending items across all transcripts")


def test_get_all_items_no_filters_lists_everything():
    fake_table_client = MagicMock()
    fake_table_client.list_entities.return_value = [
        {"PartitionKey": "t1", "RowKey": "r1", "task": "Fix refund bug", "status": "pending"},
        {"PartitionKey": "t2", "RowKey": "r2", "task": "Write docs", "status": "approved"},
    ]

    with patch.object(routes, "_get_table_client", return_value=fake_table_client):
        response = _client().get("/items")

    fake_table_client.list_entities.assert_called_once_with()
    fake_table_client.query_entities.assert_not_called()
    assert response.status_code == 200
    assert len(response.json()) == 2
    print("PASS: GET /items with no filters lists every item")


def test_get_all_items_status_only_filters_by_status():
    fake_table_client = MagicMock()
    fake_table_client.query_entities.return_value = [
        {"PartitionKey": "t1", "RowKey": "r1", "task": "Fix refund bug", "status": "approved"}
    ]

    with patch.object(routes, "_get_table_client", return_value=fake_table_client):
        response = _client().get("/items", params={"status": "approved"})

    fake_table_client.query_entities.assert_called_once_with(query_filter="status eq 'approved'")
    assert response.status_code == 200
    assert response.json() == [
        {"PartitionKey": "t1", "RowKey": "r1", "task": "Fix refund bug", "status": "approved"}
    ]
    print("PASS: GET /items?status=approved filters by status across all transcripts")


def test_get_all_items_transcript_id_only_filters_by_partition():
    fake_table_client = MagicMock()
    fake_table_client.query_entities.return_value = [
        {"PartitionKey": "t1", "RowKey": "r1", "task": "Fix refund bug", "status": "pending"},
        {"PartitionKey": "t1", "RowKey": "r2", "task": "Write docs", "status": "approved"},
    ]

    with patch.object(routes, "_get_table_client", return_value=fake_table_client):
        response = _client().get("/items", params={"transcript_id": "t1"})

    fake_table_client.query_entities.assert_called_once_with(
        query_filter="PartitionKey eq @transcript_id",
        parameters={"transcript_id": "t1"},
    )
    assert response.status_code == 200
    assert len(response.json()) == 2
    print("PASS: GET /items?transcript_id=<id> returns all statuses for that transcript")


def test_get_all_items_both_filters_combine_with_and():
    fake_table_client = MagicMock()
    fake_table_client.query_entities.return_value = [
        {"PartitionKey": "t1", "RowKey": "r1", "task": "Fix refund bug", "status": "approved"}
    ]

    with patch.object(routes, "_get_table_client", return_value=fake_table_client):
        response = _client().get("/items", params={"status": "approved", "transcript_id": "t1"})

    fake_table_client.query_entities.assert_called_once_with(
        query_filter="PartitionKey eq @transcript_id and status eq 'approved'",
        parameters={"transcript_id": "t1"},
    )
    assert response.status_code == 200
    assert response.json() == [
        {"PartitionKey": "t1", "RowKey": "r1", "task": "Fix refund bug", "status": "approved"}
    ]
    print("PASS: GET /items?status=approved&transcript_id=<id> combines both filters")


def test_get_all_items_invalid_status_returns_400():
    fake_table_client = MagicMock()

    with patch.object(routes, "_get_table_client", return_value=fake_table_client):
        response = _client().get("/items", params={"status": "bogus"})

    fake_table_client.query_entities.assert_not_called()
    fake_table_client.list_entities.assert_not_called()
    assert response.status_code == 400
    assert "bogus" in response.json()["detail"]
    print("PASS: GET /items?status=bogus returns 400, not 500 or an empty list")


if __name__ == "__main__":
    test_create_transcript_success_inserts_items_for_review()
    test_create_transcript_value_error_returns_400()
    test_create_transcript_unexpected_error_returns_500()
    test_get_transcript_items_queries_pending_for_partition()
    test_get_transcript_items_unexpected_error_returns_500()
    test_approve_item_success_calls_decide_item()
    test_reject_item_success_calls_decide_item()
    test_approve_item_boards_push_failure_returns_502()
    test_decide_item_value_error_returns_400()
    test_decide_item_unexpected_error_returns_500()
    test_get_pending_items_queries_without_partition_filter()
    test_get_all_items_no_filters_lists_everything()
    test_get_all_items_status_only_filters_by_status()
    test_get_all_items_transcript_id_only_filters_by_partition()
    test_get_all_items_both_filters_combine_with_and()
    test_get_all_items_invalid_status_returns_400()
    print("\nAll API routes tests passed.")
