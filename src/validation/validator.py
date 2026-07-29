"""Validation Agent: soft validation for the Extraction Agent's output.

See specs/agent2-validation.md for the full design. Never rejects or
modifies an item — only attaches flags/confidence so HITL review can see
which items need a closer look.
"""

import re

from src.models.schemas import ActionItem, ValidatedItem

KNOWN_TYPES = {"task", "bug", "decision", "follow-up"}
MIN_TASK_WORDS = 3


def _normalize(value: str) -> str:
    return value.strip().lower()


def _task_word_count(task: str) -> int:
    return len(re.findall(r"\S+", task))


def _flags_for_item(item: ActionItem) -> list[str]:
    flags = []

    if item.owner is None:
        flags.append("owner_missing")

    if _normalize(item.type) not in KNOWN_TYPES:
        flags.append("type_not_recognized")

    if not item.source_snippet or not item.source_snippet.strip():
        flags.append("source_snippet_missing")

    if _task_word_count(item.task) < MIN_TASK_WORDS:
        flags.append("task_too_short")

    return flags


def _confidence_for_flags(flags: list[str]) -> str:
    if len(flags) == 0:
        return "high"
    if len(flags) == 1:
        return "medium"
    return "low"


def validate_action_items(items: list[ActionItem]) -> list[ValidatedItem]:
    """
    Attach soft-validation flags to each extracted action item.

    Input:
        items (list[ActionItem]): The Extraction Agent's output, unmodified.

    Output:
        list[ValidatedItem]: One ValidatedItem per input item, same order,
            nothing dropped or added. Each wraps the original item with
            flags, a deterministic confidence level, and needs_review.

    Purpose:
        Flags potential issues (missing owner, unrecognized type, missing
        source snippet, too-short task) so HITL review can surface items
        that need a closer look, without ever rejecting or editing an item.
        See specs/agent2-validation.md.
    """
    validated = []
    for item in items:
        flags = _flags_for_item(item)
        validated.append(
            ValidatedItem(
                item=item,
                flags=flags,
                confidence=_confidence_for_flags(flags),
                needs_review=len(flags) > 0,
            )
        )
    return validated
