"""HITL Review: mandatory human-in-the-loop gate between validation and
Azure Boards.

No item — clean or flagged, new or duplicate — ever reaches Boards without
an explicit human decision. Every approve/reject decision here is made by a
person, not the LLM. `push_to_boards` must never be called anywhere except
inside `_confirm_and_push` below. See specs/hitl1-review.md for the full
design.

Review decisions are persisted to Azure Table Storage (table `HitlReview`
in the same storage account as `EmbeddingStatus`, see
src/embeddings/status_tracker.py) rather than local SQLite, so review state
survives deployment and is visible to every teammate.
"""

import json
import os
import uuid
from datetime import datetime, timezone

from azure.core.credentials import AzureNamedKeyCredential
from azure.core.exceptions import ResourceExistsError
from azure.data.tables import TableServiceClient, UpdateMode
from dotenv import load_dotenv

from src.integration.azure_boards.agent import push_to_boards
from src.models.schemas import ActionItem, ValidatedItem

load_dotenv()

HITL_TABLE_NAME = "HitlReview"


def _get_table_client():
    credential = AzureNamedKeyCredential(
        os.environ["AZURE_STORAGE_ACCOUNT_NAME"],
        os.environ["AZURE_STORAGE_ACCOUNT_KEY"],
    )
    service_client = TableServiceClient(
        endpoint=f"https://{os.environ['AZURE_STORAGE_ACCOUNT_NAME']}.table.core.windows.net",
        credential=credential,
    )
    try:
        return service_client.create_table(HITL_TABLE_NAME)
    except ResourceExistsError:
        return service_client.get_table_client(HITL_TABLE_NAME)


def _insert_entity(
    table_client,
    transcript_id: str,
    item: ValidatedItem,
    status: str,
    decided_by: str | None,
    decided_at: str | None,
    review_stage: str,
    boards_result: dict | None,
) -> None:
    entity = {
        "PartitionKey": transcript_id,
        "RowKey": str(uuid.uuid4()),
        "task": item.item.task,
        "owner": item.item.owner or "",
        "priority": item.item.priority,
        "type": item.item.type,
        "source_snippet": item.item.source_snippet,
        "flags": json.dumps(item.flags),
        "confidence": item.confidence,
        "status": status,
        "decided_by": decided_by or "",
        "decided_at": decided_at or "",
        "review_stage": review_stage,
        "boards_result": json.dumps(boards_result) if boards_result is not None else "",
    }
    table_client.upsert_entity(entity, mode=UpdateMode.REPLACE)


def _row_to_validated_item(entity) -> ValidatedItem:
    flags = json.loads(entity["flags"])
    return ValidatedItem(
        item=ActionItem(
            task=entity["task"],
            owner=entity["owner"] or None,
            priority=entity["priority"],
            type=entity["type"],
            source_snippet=entity["source_snippet"],
        ),
        flags=flags,
        confidence=entity["confidence"],
        needs_review=len(flags) > 0,
    )


def _display_item(item: ValidatedItem) -> None:
    print("-" * 60)
    print(f"Task:           {item.item.task}")
    print(f"Owner:          {item.item.owner}")
    print(f"Priority:       {item.item.priority}")
    print(f"Type:           {item.item.type}")
    print(f"Source snippet: {item.item.source_snippet}")
    print(f"Flags:          {item.flags}")
    print(f"Confidence:     {item.confidence}")
    print("-" * 60)


def _confirm_and_push(item: ValidatedItem) -> dict:
    """The single code path that invokes push_to_boards. Both review stages
    call this and only this — never push_to_boards directly."""
    return push_to_boards([item])[0]


def run_initial_review(items: list[ValidatedItem], transcript_id: str) -> None:
    """
    Review each validated item right after validation, before anything
    touches Boards.

    Input:
        items (list[ValidatedItem]): Output of validate_action_items, in
            order. Empty list is valid (nothing to review).
        transcript_id (str): The transcript these items were extracted from,
            recorded alongside each row for traceability.

    Output:
        None. Every item is persisted to the HitlReview table as either
        "approved" (pushed to Boards) or "pending" (deferred) — nothing is
        dropped. Neither status is returned; query the table for a summary.

    Purpose:
        Stage 1 of the mandatory HITL gate: for each item, the reviewer
        approves (pushing it to Boards immediately) or defers it to the
        pending queue for later review via run_pending_review. See
        specs/hitl1-review.md.
    """
    if not items:
        print("No items to review.")
        return

    reviewer = input("Reviewer name: ").strip()
    table_client = _get_table_client()

    for item in items:
        _display_item(item)
        decision = input("Approve? (y/n): ").strip().lower()

        if decision == "y":
            try:
                boards_result = _confirm_and_push(item)
            except Exception as exc:
                print(f"Failed to push to Azure Boards: {exc}")
                print("Item left as pending.")
                _insert_entity(
                    table_client,
                    transcript_id,
                    item,
                    "pending",
                    reviewer,
                    datetime.now(timezone.utc).isoformat(),
                    "initial",
                    None,
                )
                continue

            _insert_entity(
                table_client,
                transcript_id,
                item,
                "approved",
                reviewer,
                datetime.now(timezone.utc).isoformat(),
                "initial",
                boards_result,
            )
        else:
            _insert_entity(
                table_client,
                transcript_id,
                item,
                "pending",
                reviewer,
                datetime.now(timezone.utc).isoformat(),
                "initial",
                None,
            )


def run_pending_review() -> None:
    """
    Review every currently-pending item, independent of the original
    process/session that deferred it.

    Input:
        None. Reads pending entities directly from the HitlReview table.

    Output:
        None. Each reviewed entity is updated in place to "approved" (pushed
        to Boards) or "rejected" (permanently discarded, but retained for
        audit history) — nothing is returned; query the table for a summary.

    Purpose:
        Stage 2 of the mandatory HITL gate: lets anyone resolve deferred
        items later, e.g. a teammate double-checking items nobody decided on
        in stage 1. See specs/hitl1-review.md.
    """
    table_client = _get_table_client()
    entities = list(table_client.query_entities(query_filter="status eq 'pending'"))

    if not entities:
        print("No pending items to review.")
        return

    reviewer = input("Reviewer name: ").strip()

    for entity in entities:
        item = _row_to_validated_item(entity)
        _display_item(item)
        decision = input("Approve or Reject? (a/r): ").strip().lower()

        if decision == "a":
            try:
                boards_result = _confirm_and_push(item)
            except Exception as exc:
                print(f"Failed to push to Azure Boards: {exc}")
                print("Item left as pending.")
                table_client.update_entity(
                    mode=UpdateMode.MERGE,
                    entity={
                        "PartitionKey": entity["PartitionKey"],
                        "RowKey": entity["RowKey"],
                        "status": "pending",
                        "decided_by": reviewer,
                        "decided_at": datetime.now(timezone.utc).isoformat(),
                        "review_stage": "pending_review",
                    },
                )
                continue

            table_client.update_entity(
                mode=UpdateMode.MERGE,
                entity={
                    "PartitionKey": entity["PartitionKey"],
                    "RowKey": entity["RowKey"],
                    "status": "approved",
                    "decided_by": reviewer,
                    "decided_at": datetime.now(timezone.utc).isoformat(),
                    "review_stage": "pending_review",
                    "boards_result": json.dumps(boards_result),
                },
            )
        elif decision == "r":
            table_client.update_entity(
                mode=UpdateMode.MERGE,
                entity={
                    "PartitionKey": entity["PartitionKey"],
                    "RowKey": entity["RowKey"],
                    "status": "rejected",
                    "decided_by": reviewer,
                    "decided_at": datetime.now(timezone.utc).isoformat(),
                    "review_stage": "pending_review",
                },
            )
