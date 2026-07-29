"""Manual smoke test: push_to_boards against real Azure Boards.

Run from repo root:
    poetry run python scripts/smoke_test_boards_agent.py

Creates ONE real work item in shivansh19june/rag-demo (unless a matching
title already exists, in which case it's found as a duplicate instead).

To test the duplicate path: set FIXED_TITLE below to a hardcoded string,
run once (expect "created"), then run again unchanged (expect "duplicate").
"""

import sys
import time

# Force UTF-8 stdout/stderr so console output never crashes with
# UnicodeEncodeError on Windows terminals defaulting to cp1252.
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

from src.integration.azure_boards.agent import push_to_boards
from src.models.schemas import ActionItem, ValidatedItem

# Unique title each run (timestamp) so first run always hits "created".
# Swap this for a fixed string to test the "duplicate" path instead.
FIXED_TITLE = None  # e.g. "[SMOKE TEST] Fixed duplicate-check title"
task_title = (
    FIXED_TITLE or f"[SMOKE TEST] Verify Boards Agent wiring {int(time.time())}"
)

item = ValidatedItem(
    item=ActionItem(
        task=task_title,
        owner=None,  # tests the "omit AssignedTo" path
        priority="high",
        type="task",
        source_snippet="This item was created by scripts/smoke_test_boards_agent.py "
        "to manually verify the Boards Agent end-to-end against real Azure Boards.",
    ),
    flags=[],
    confidence="high",
    needs_review=False,
)

print(f"Pushing item: {task_title}")
result = push_to_boards([item])[0]
print("\nResult:")
print(result)

if result["status"] == "created":
    work_item = result["work_item"]
    print(f"\nCreated work item #{work_item.get('id')}")
    print(f"   URL: {work_item.get('url', '(no url in response)')}")
elif result["status"] == "duplicate":
    work_item = result["work_item"]
    print(f"\nFound existing duplicate #{work_item.get('id')}")
    print("   (expected only if you're re-running with FIXED_TITLE set)")
