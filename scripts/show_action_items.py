"""
Quick display script — runs extraction + validation for a transcript and
prints a clean, readable table. Not part of the production pipeline;
just for eyeballing results during development.

Usage:
    poetry run python scripts/show_action_items.py sample_transcript_01
"""

import sys

from src.extraction.agent import extract_action_items
from src.validation.validator import validate_action_items


def main(transcript_id: str) -> None:
    items = extract_action_items(transcript_id)
    validated = validate_action_items(items)

    print(f"\nAction items for transcript: {transcript_id}\n")
    print(
        f"{'#':<3} {'Task':<55} {'Owner':<10} {'Priority':<8} {'Type':<10} {'Review?':<20}"
    )
    print("-" * 115)

    for i, v in enumerate(validated, start=1):
        owner = v.item.owner or "NOT ASSIGNED"
        review = "FLAGGED: " + ", ".join(v.flags) if v.needs_review else "Clean"
        task = v.item.task if len(v.item.task) <= 53 else v.item.task[:50] + "..."
        print(
            f"{i:<3} {task:<55} {owner:<10} {v.item.priority:<8} "
            f"{v.item.type:<10} {review:<20}"
        )

    print()


if __name__ == "__main__":
    transcript_id = sys.argv[1] if len(sys.argv) > 1 else "sample_transcript_01"
    main(transcript_id)
