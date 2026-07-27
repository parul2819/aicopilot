"""
Offline tests for src/validation/validator.py::validate_action_items.

Pure/deterministic module with no external calls, so no mocking is
needed. Covers each flag rule individually, the multi-flag/confidence
mapping (0/1/2+ -> high/medium/low), order/count preservation, the empty-
input edge case, and the type normalization (case/whitespace) edge case,
per specs/agent2-validation.md.
"""

from src.models.schemas import ActionItem
from src.validation.validator import validate_action_items


def _item(**overrides):
    defaults = dict(
        task="Fix the refund bug",
        owner="Alice",
        priority="high",
        type="bug",
        source_snippet="Alice will fix the refund bug",
    )
    defaults.update(overrides)
    return ActionItem(**defaults)


def test_empty_input_returns_empty_list():
    assert validate_action_items([]) == []
    print("PASS: empty input list returns []")


def test_clean_item_has_no_flags_and_high_confidence():
    result = validate_action_items([_item()])

    assert len(result) == 1
    validated = result[0]
    assert validated.item == _item()
    assert validated.flags == []
    assert validated.confidence == "high"
    assert validated.needs_review is False
    print(
        "PASS: item passing all checks has no flags, high confidence, needs_review False"
    )


def test_owner_missing_flag():
    validated = validate_action_items([_item(owner=None)])[0]

    assert validated.flags == ["owner_missing"]
    assert validated.confidence == "medium"
    assert validated.needs_review is True
    print("PASS: null owner produces owner_missing flag with medium confidence")


def test_type_not_recognized_flag():
    validated = validate_action_items([_item(type="epic")])[0]

    assert validated.flags == ["type_not_recognized"]
    assert validated.confidence == "medium"
    print("PASS: unrecognized type produces type_not_recognized flag")


def test_type_normalization_case_and_whitespace_does_not_flag():
    validated = validate_action_items([_item(type="Task ")])[0]

    assert validated.flags == []
    assert validated.confidence == "high"
    print(
        "PASS: type differing only in case/whitespace from a known value is not flagged"
    )


def test_source_snippet_missing_flag_empty_string():
    validated = validate_action_items([_item(source_snippet="")])[0]

    assert validated.flags == ["source_snippet_missing"]
    print("PASS: empty source_snippet produces source_snippet_missing flag")


def test_source_snippet_missing_flag_whitespace_only():
    validated = validate_action_items([_item(source_snippet="   ")])[0]

    assert validated.flags == ["source_snippet_missing"]
    print("PASS: whitespace-only source_snippet produces source_snippet_missing flag")


def test_task_too_short_flag():
    validated = validate_action_items([_item(task="Fix it")])[0]

    assert validated.flags == ["task_too_short"]
    assert validated.confidence == "medium"
    print("PASS: task under 3 words produces task_too_short flag")


def test_task_exactly_three_words_not_flagged():
    validated = validate_action_items([_item(task="Fix the bug")])[0]

    assert "task_too_short" not in validated.flags
    print("PASS: task with exactly 3 words is not flagged as too short")


def test_multiple_flags_all_listed_and_low_confidence():
    validated = validate_action_items(
        [_item(owner=None, type="epic", source_snippet="", task="Fix it")]
    )[0]

    assert validated.flags == [
        "owner_missing",
        "type_not_recognized",
        "source_snippet_missing",
        "task_too_short",
    ]
    assert validated.confidence == "low"
    assert validated.needs_review is True
    print(
        "PASS: multiple flags are all listed (not just the first) with low confidence"
    )


def test_owner_missing_alongside_one_other_flag_is_low_confidence():
    validated = validate_action_items([_item(owner=None, task="Fix it")])[0]

    assert validated.flags == ["owner_missing", "task_too_short"]
    assert validated.confidence == "low"
    print("PASS: owner_missing alongside another flag forces low confidence")


def test_order_and_count_preserved_across_multiple_items():
    items = [
        _item(task="First clean item here"),
        _item(owner=None, task="Second item missing owner"),
        _item(task="Third clean item too"),
    ]

    result = validate_action_items(items)

    assert len(result) == 3
    assert [v.item.task for v in result] == [i.task for i in items]
    assert result[0].flags == []
    assert result[1].flags == ["owner_missing"]
    assert result[2].flags == []
    print("PASS: every input item appears exactly once, in the same order")


if __name__ == "__main__":
    test_empty_input_returns_empty_list()
    test_clean_item_has_no_flags_and_high_confidence()
    test_owner_missing_flag()
    test_type_not_recognized_flag()
    test_type_normalization_case_and_whitespace_does_not_flag()
    test_source_snippet_missing_flag_empty_string()
    test_source_snippet_missing_flag_whitespace_only()
    test_task_too_short_flag()
    test_task_exactly_three_words_not_flagged()
    test_multiple_flags_all_listed_and_low_confidence()
    test_owner_missing_alongside_one_other_flag_is_low_confidence()
    test_order_and_count_preserved_across_multiple_items()
    print("\nAll validator tests passed.")
