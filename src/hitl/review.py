"""HITL Review: mandatory human-in-the-loop gate between validation and
Azure Boards.

No item — clean or flagged, new or duplicate — ever reaches Boards without
an explicit human decision. Every approve/reject decision here is made by a
person, not the LLM. `push_to_boards` must never be called anywhere except
inside `_confirm_and_push` below. See specs/hitl1-review.md for the full
design.
"""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from src.integration.azure_boards.agent import push_to_boards
from src.models.schemas import ActionItem, ValidatedItem

DB_PATH = Path("data/hitl_review.db")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS hitl_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    transcript_id TEXT,
    task TEXT,
    owner TEXT,
    priority TEXT,
    type TEXT,
    source_snippet TEXT,
    flags TEXT,
    confidence TEXT,
    status TEXT,
    decided_by TEXT,
    decided_at TEXT,
    review_stage TEXT,
    boards_result TEXT
)
"""


def _get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute(_SCHEMA)
    return conn


def _insert_row(
    conn: sqlite3.Connection,
    transcript_id: str,
    item: ValidatedItem,
    status: str,
    decided_by: str | None,
    decided_at: str | None,
    review_stage: str,
    boards_result: dict | None,
) -> None:
    conn.execute(
        """
        INSERT INTO hitl_items (
            transcript_id, task, owner, priority, type, source_snippet,
            flags, confidence, status, decided_by, decided_at,
            review_stage, boards_result
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            transcript_id,
            item.item.task,
            item.item.owner,
            item.item.priority,
            item.item.type,
            item.item.source_snippet,
            json.dumps(item.flags),
            item.confidence,
            status,
            decided_by,
            decided_at,
            review_stage,
            json.dumps(boards_result) if boards_result is not None else None,
        ),
    )
    conn.commit()


def _row_to_validated_item(row: sqlite3.Row) -> ValidatedItem:
    flags = json.loads(row["flags"])
    return ValidatedItem(
        item=ActionItem(
            task=row["task"],
            owner=row["owner"],
            priority=row["priority"],
            type=row["type"],
            source_snippet=row["source_snippet"],
        ),
        flags=flags,
        confidence=row["confidence"],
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
        None. Every item is persisted to hitl_items as either "approved"
        (pushed to Boards) or "pending" (deferred) — nothing is dropped.
        Neither status is returned; query the DB for a summary.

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
    conn = _get_connection()

    for item in items:
        _display_item(item)
        decision = input("Approve? (y/n): ").strip().lower()

        if decision == "y":
            try:
                boards_result = _confirm_and_push(item)
            except Exception as exc:
                print(f"Failed to push to Azure Boards: {exc}")
                print("Item left as pending.")
                _insert_row(
                    conn, transcript_id, item, "pending", None, None, "initial", None
                )
                continue

            _insert_row(
                conn,
                transcript_id,
                item,
                "approved",
                reviewer,
                datetime.now(timezone.utc).isoformat(),
                "initial",
                boards_result,
            )
        else:
            _insert_row(
                conn, transcript_id, item, "pending", None, None, "initial", None
            )

    conn.close()


def run_pending_review() -> None:
    """
    Review every currently-pending item, independent of the original
    process/session that deferred it.

    Input:
        None. Reads pending rows directly from hitl_items.

    Output:
        None. Each reviewed row is updated in place to "approved" (pushed to
        Boards) or "rejected" (permanently discarded, but retained for audit
        history) — nothing is returned; query the DB for a summary.

    Purpose:
        Stage 2 of the mandatory HITL gate: lets anyone resolve deferred
        items later, e.g. a teammate double-checking items nobody decided on
        in stage 1. See specs/hitl1-review.md.
    """
    conn = _get_connection()
    rows = conn.execute("SELECT * FROM hitl_items WHERE status = 'pending'").fetchall()

    if not rows:
        print("No pending items to review.")
        conn.close()
        return

    reviewer = input("Reviewer name: ").strip()

    for row in rows:
        item = _row_to_validated_item(row)
        _display_item(item)
        decision = input("Approve or Reject? (a/r): ").strip().lower()

        if decision == "a":
            try:
                boards_result = _confirm_and_push(item)
            except Exception as exc:
                print(f"Failed to push to Azure Boards: {exc}")
                print("Item left as pending.")
                continue

            conn.execute(
                """
                UPDATE hitl_items
                SET status = ?, decided_by = ?, decided_at = ?,
                    review_stage = ?, boards_result = ?
                WHERE id = ?
                """,
                (
                    "approved",
                    reviewer,
                    datetime.now(timezone.utc).isoformat(),
                    "pending_review",
                    json.dumps(boards_result),
                    row["id"],
                ),
            )
            conn.commit()
        elif decision == "r":
            conn.execute(
                """
                UPDATE hitl_items
                SET status = ?, decided_by = ?, decided_at = ?, review_stage = ?
                WHERE id = ?
                """,
                (
                    "rejected",
                    reviewer,
                    datetime.now(timezone.utc).isoformat(),
                    "pending_review",
                    row["id"],
                ),
            )
            conn.commit()

    conn.close()
