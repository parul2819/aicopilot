"""Manual smoke test: run_initial_review() end-to-end (Azure Table Storage backend).

Run from repo root (PowerShell):
    $env:PYTHONPATH="."
    poetry run python scripts/smoke_test_hitl_review.py

This will prompt you interactively (reviewer name, then y/n per item),
same as it would in real use. Suggested test plan:
    Item 1 -> answer 'y' (approve)  -> should push to Boards, status=approved
    Item 2 -> answer 'n' (defer)    -> should NOT touch Boards, status=pending

After running, run verify_hitl_db.py to confirm both rows landed in the
HitlReview Azure table with the right status/decided_by/decided_at/boards_result.
"""

import sys
import time

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

from src.hitl.review import run_initial_review
from src.models.schemas import ActionItem, ValidatedItem

timestamp = int(time.time())

items = [
    ValidatedItem(
        item=ActionItem(
            task=f"[HITL TEST] Approve-path item {timestamp}",
            owner="Rahul",
            priority="medium",
            type="task",
            source_snippet="This item is expected to be APPROVED during this test run.",
        ),
        flags=[],
        confidence="high",
        needs_review=False,
    ),
    ValidatedItem(
        item=ActionItem(
            task=f"[HITL TEST] Defer-path item {timestamp}",
            owner=None,
            priority="low",
            type="follow-up",
            source_snippet="This item is expected to be DEFERRED (pending) during this test run.",
        ),
        flags=["owner_missing"],
        confidence="medium",
        needs_review=True,
    ),
]

print(f"Running HITL initial review with {len(items)} sample items.")
print("Suggested answers: item 1 -> y (approve), item 2 -> n (defer)\n")

run_initial_review(items, transcript_id="smoke-test-hitl")

print("\nDone. Run verify_hitl_db.py to check the HitlReview table.")
