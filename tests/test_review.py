"""
Offline tests for src/hitl/review.py.

Mocks `_get_table_client` (so no real Azure Table Storage credentials or
network call is needed) and `push_to_boards` (imported into src.hitl.review
from src.integration.azure_boards.agent), plus `builtins.input` to simulate
a reviewer's keystrokes. Covers run_initial_review's approve/defer/push-
failure paths, run_pending_review's approve/reject/push-failure paths, and
the single-entry-point invariant that push_to_boards is only ever called
from within _confirm_and_push. See specs/hitl-review-tests.md.
"""

import json
from pathlib import Path
from unittest.mock import MagicMock, call, patch

from azure.data.tables import UpdateMode

from src.hitl import review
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


def _entity(id) -> dict:
    return {
        "PartitionKey": "t1",
        "RowKey": "row-1",
        "task": id,
        "owner": "Alice",
        "priority": "high",
        "type": "bug",
        "source_snippet": "Alice will fix the refund bug by Friday.",
        "flags": json.dumps([]),
        "confidence": "high",
        "status": "pending",
        "decided_by": "",
        "decided_at": "",
        "review_stage": "initial",
        "boards_result": "",
    }


def test_run_initial_review_approve_inserts_approved_entity():
    item = _make_item()
    fake_table_client = MagicMock()

    with (
        patch.object(review, "_get_table_client", return_value=fake_table_client),
        patch.object(
            review, "push_to_boards", return_value=[{"status": "created", "work_item": {"id": 1}}]
        ) as fake_push,
        patch("builtins.input", side_effect=["Reviewer1", "y"]),
    ):
        review.run_initial_review([item], "t1")

    fake_push.assert_called_once_with([item])
    args, kwargs = fake_table_client.upsert_entity.call_args
    entity = args[0]
    assert kwargs["mode"] == UpdateMode.REPLACE
    assert entity["status"] == "approved"
    assert entity["decided_by"] == "Reviewer1"
    assert entity["decided_at"] != ""
    assert entity["boards_result"] == json.dumps({"status": "created", "work_item": {"id": 1}})
    print("PASS: run_initial_review approve path inserts an approved entity")


def test_run_initial_review_defer_still_records_reviewer_and_timestamp():
    item = _make_item()
    fake_table_client = MagicMock()

    with (
        patch.object(review, "_get_table_client", return_value=fake_table_client),
        patch.object(review, "push_to_boards") as fake_push,
        patch("builtins.input", side_effect=["Reviewer1", "n"]),
    ):
        review.run_initial_review([item], "t1")

    fake_push.assert_not_called()
    args, _kwargs = fake_table_client.upsert_entity.call_args
    entity = args[0]
    assert entity["status"] == "pending"
    assert entity["decided_by"] == "Reviewer1"
    assert entity["decided_at"] != ""
    assert entity["boards_result"] == ""
    print("PASS: run_initial_review defer path still records decided_by/decided_at")


def test_run_initial_review_push_failure_still_records_reviewer_and_timestamp():
    item = _make_item()
    fake_table_client = MagicMock()

    with (
        patch.object(review, "_get_table_client", return_value=fake_table_client),
        patch.object(
            review, "push_to_boards", side_effect=RuntimeError("Boards down")
        ) as fake_push,
        patch("builtins.input", side_effect=["Reviewer1", "y"]),
    ):
        review.run_initial_review([item], "t1")

    fake_push.assert_called_once_with([item])
    args, _kwargs = fake_table_client.upsert_entity.call_args
    entity = args[0]
    assert entity["status"] == "pending"
    assert entity["decided_by"] == "Reviewer1"
    assert entity["decided_at"] != ""
    assert entity["boards_result"] == ""
    print(
        "PASS: run_initial_review approve-but-push-fails path still records decided_by/decided_at"
    )


def test_run_initial_review_empty_items_touches_nothing():
    with (
        patch.object(review, "_get_table_client") as fake_get_client,
        patch.object(review, "push_to_boards") as fake_push,
        patch("builtins.input") as fake_input,
    ):
        review.run_initial_review([], "t1")

    fake_get_client.assert_not_called()
    fake_push.assert_not_called()
    fake_input.assert_not_called()
    print("PASS: run_initial_review with an empty list touches nothing")


def test_run_pending_review_no_pending_items_returns_immediately():
    fake_table_client = MagicMock()
    fake_table_client.query_entities.return_value = []

    with (
        patch.object(review, "_get_table_client", return_value=fake_table_client),
        patch("builtins.input") as fake_input,
    ):
        review.run_pending_review()

    fake_input.assert_not_called()
    fake_table_client.update_entity.assert_not_called()
    print("PASS: run_pending_review with no pending entities returns without prompting")


def test_run_pending_review_approve_updates_entity():
    entity = _entity("Fix refund bug")
    fake_table_client = MagicMock()
    fake_table_client.query_entities.return_value = [entity]

    with (
        patch.object(review, "_get_table_client", return_value=fake_table_client),
        patch.object(
            review, "push_to_boards", return_value=[{"status": "created", "work_item": {"id": 2}}]
        ) as fake_push,
        patch("builtins.input", side_effect=["Reviewer2", "a"]),
    ):
        review.run_pending_review()

    fake_push.assert_called_once()
    pushed_item = fake_push.call_args[0][0][0]
    assert pushed_item.item.task == "Fix refund bug"

    _args, kwargs = fake_table_client.update_entity.call_args
    assert kwargs["mode"] == UpdateMode.MERGE
    updated = kwargs["entity"]
    assert updated["PartitionKey"] == entity["PartitionKey"]
    assert updated["RowKey"] == entity["RowKey"]
    assert updated["status"] == "approved"
    assert updated["decided_by"] == "Reviewer2"
    assert updated["decided_at"] != ""
    assert updated["boards_result"] == json.dumps({"status": "created", "work_item": {"id": 2}})
    print("PASS: run_pending_review approve path updates the entity to approved")


def test_run_pending_review_reject_updates_entity_without_pushing():
    entity = _entity("Fix refund bug")
    fake_table_client = MagicMock()
    fake_table_client.query_entities.return_value = [entity]

    with (
        patch.object(review, "_get_table_client", return_value=fake_table_client),
        patch.object(review, "push_to_boards") as fake_push,
        patch("builtins.input", side_effect=["Reviewer3", "r"]),
    ):
        review.run_pending_review()

    fake_push.assert_not_called()
    _args, kwargs = fake_table_client.update_entity.call_args
    updated = kwargs["entity"]
    assert updated["status"] == "rejected"
    assert updated["decided_by"] == "Reviewer3"
    assert updated["decided_at"] != ""
    print("PASS: run_pending_review reject path updates the entity without calling push_to_boards")


def test_run_pending_review_push_failure_still_records_reviewer_and_timestamp():
    entity = _entity("Fix refund bug")
    fake_table_client = MagicMock()
    fake_table_client.query_entities.return_value = [entity]

    with (
        patch.object(review, "_get_table_client", return_value=fake_table_client),
        patch.object(
            review, "push_to_boards", side_effect=RuntimeError("Boards down")
        ) as fake_push,
        patch("builtins.input", side_effect=["Reviewer4", "a"]),
    ):
        review.run_pending_review()

    fake_push.assert_called_once()
    _args, kwargs = fake_table_client.update_entity.call_args
    assert kwargs["mode"] == UpdateMode.MERGE
    updated = kwargs["entity"]
    assert updated["PartitionKey"] == entity["PartitionKey"]
    assert updated["RowKey"] == entity["RowKey"]
    assert updated["status"] == "pending"
    assert updated["decided_by"] == "Reviewer4"
    assert updated["decided_at"] != ""
    assert updated["review_stage"] == "pending_review"
    print(
        "PASS: run_pending_review approve-but-push-fails now records decided_by/decided_at, "
        "consistent with run_initial_review's failure-path behavior"
    )


def test_push_to_boards_only_called_from_confirm_and_push():
    source = Path(review.__file__).read_text()
    call_sites = [
        i for i in range(len(source)) if source.startswith("push_to_boards(", i)
    ]
    assert len(call_sites) == 1, (
        f"expected exactly one push_to_boards( call site, found {len(call_sites)}"
    )

    call_index = call_sites[0]
    confirm_def_index = source.index("def _confirm_and_push")
    next_def_index = source.index("\ndef ", confirm_def_index + 1)
    assert confirm_def_index < call_index < next_def_index, (
        "push_to_boards must only be called from within _confirm_and_push"
    )
    print("PASS: push_to_boards is called only from within _confirm_and_push")


if __name__ == "__main__":
    test_run_initial_review_approve_inserts_approved_entity()
    test_run_initial_review_defer_still_records_reviewer_and_timestamp()
    test_run_initial_review_push_failure_still_records_reviewer_and_timestamp()
    test_run_initial_review_empty_items_touches_nothing()
    test_run_pending_review_no_pending_items_returns_immediately()
    test_run_pending_review_approve_updates_entity()
    test_run_pending_review_reject_updates_entity_without_pushing()
    test_run_pending_review_push_failure_still_records_reviewer_and_timestamp()
    test_push_to_boards_only_called_from_confirm_and_push()
    print("\nAll HITL review tests passed.")
