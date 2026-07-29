"""
Offline tests for src/orchestrator/agent.py::orchestrate_transcript.

Mocks extract_action_items and validate_action_items directly (the
orchestrator is purely a sequencing wrapper, per specs/agent3-orchestrator.md)
so no real Azure Search/OpenAI call is needed. Covers: the happy path
(extract's output flows into validate unchanged), missing/empty
transcript_id raising ValueError without calling extraction, an empty
extraction result flowing through validation naturally, and an extraction
error propagating rather than being swallowed.
"""

from unittest.mock import patch

from src.models.schemas import ActionItem, ValidatedItem
from src.orchestrator import agent


def _reset_singletons():
    agent._graph = None


def test_orchestrate_transcript_happy_path_chains_extract_and_validate():
    _reset_singletons()

    item = ActionItem(
        task="Fix refund bug",
        owner="Alice",
        priority="high",
        type="bug",
        source_snippet="Alice will fix the refund bug by Friday.",
    )
    validated = ValidatedItem(
        item=item, flags=[], confidence="high", needs_review=False
    )

    with (
        patch.object(
            agent, "extract_action_items", return_value=[item]
        ) as fake_extract,
        patch.object(
            agent, "validate_action_items", return_value=[validated]
        ) as fake_validate,
    ):
        result = agent.orchestrate_transcript("t1")

    assert result == [validated]
    fake_extract.assert_called_once_with("t1")
    fake_validate.assert_called_once_with([item])
    print("PASS: happy path chains extract_action_items into validate_action_items")


def test_orchestrate_transcript_missing_transcript_id_raises_value_error():
    _reset_singletons()

    with (
        patch.object(agent, "extract_action_items") as fake_extract,
        patch.object(agent, "validate_action_items") as fake_validate,
    ):
        for bad_value in (None, "", "   "):
            try:
                agent.orchestrate_transcript(bad_value)
                raised = False
            except ValueError:
                raised = True
            assert (
                raised is True
            ), f"expected ValueError for transcript_id={bad_value!r}"

    fake_extract.assert_not_called()
    fake_validate.assert_not_called()
    print(
        "PASS: missing/empty transcript_id raises ValueError without calling extraction"
    )


def test_orchestrate_transcript_no_action_items_flows_through_validation():
    _reset_singletons()

    with (
        patch.object(agent, "extract_action_items", return_value=[]) as fake_extract,
        patch.object(agent, "validate_action_items", return_value=[]) as fake_validate,
    ):
        result = agent.orchestrate_transcript("empty-transcript")

    assert result == []
    fake_extract.assert_called_once_with("empty-transcript")
    fake_validate.assert_called_once_with([])
    print("PASS: no action items still runs validation on [] and returns []")


def test_orchestrate_transcript_propagates_extraction_error():
    _reset_singletons()

    with (
        patch.object(
            agent, "extract_action_items", side_effect=RuntimeError("Azure Search down")
        ),
        patch.object(agent, "validate_action_items") as fake_validate,
    ):
        try:
            agent.orchestrate_transcript("t1")
            raised = False
        except RuntimeError:
            raised = True

    assert raised is True
    fake_validate.assert_not_called()
    print("PASS: an extraction error propagates as-is, not caught/swallowed")


if __name__ == "__main__":
    test_orchestrate_transcript_happy_path_chains_extract_and_validate()
    test_orchestrate_transcript_missing_transcript_id_raises_value_error()
    test_orchestrate_transcript_no_action_items_flows_through_validation()
    test_orchestrate_transcript_propagates_extraction_error()
    print("\nAll orchestrator agent tests passed.")
