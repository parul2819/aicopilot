"""Orchestrator Agent: sequences the Extraction Agent and Validation Layer.

See specs/agent3-orchestrator.md for the full design.
"""

from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from src.extraction.agent import extract_action_items
from src.models.schemas import ActionItem, ValidatedItem
from src.validation.validator import validate_action_items

_graph = None


class _OrchestratorState(TypedDict):
    transcript_id: str
    action_items: list[ActionItem]
    validated_items: list[ValidatedItem]


def _extract_node(state: _OrchestratorState) -> dict:
    return {"action_items": extract_action_items(state["transcript_id"])}


def _validate_node(state: _OrchestratorState) -> dict:
    return {"validated_items": validate_action_items(state["action_items"])}


def _build_graph():
    graph = StateGraph(_OrchestratorState)
    graph.add_node("extract", _extract_node)
    graph.add_node("validate", _validate_node)

    graph.add_edge(START, "extract")
    graph.add_edge("extract", "validate")
    graph.add_edge("validate", END)

    return graph.compile()


def _get_graph():
    global _graph
    if _graph is None:
        _graph = _build_graph()
    return _graph


def orchestrate_transcript(transcript_id: str) -> list[ValidatedItem]:
    """
    Run extraction and validation in sequence and return the validated,
    review-ready list of action items.

    Input:
        transcript_id (str): Same mandatory-parameter convention as
            extraction/retrieval. Required — raises ValueError if
            missing/empty.

    Output:
        list[ValidatedItem]: Same as validate_action_items's output,
            passed through unchanged. Empty list is valid (transcript had
            no action items).

    Purpose:
        Single entrypoint for the extraction -> validation pipeline so
        callers (API layer, CLI, HITL step) don't need to wire
        extract_action_items and validate_action_items together
        themselves. See specs/agent3-orchestrator.md.

    Raises:
        ValueError: If transcript_id is missing or empty.
        Exception: Propagated as-is from extract_action_items or
            validate_action_items — the orchestrator does not add its own
            error handling on top of what they already do correctly.
    """
    if not transcript_id or not transcript_id.strip():
        raise ValueError("transcript_id is required")

    result = _get_graph().invoke(
        {"transcript_id": transcript_id, "action_items": [], "validated_items": []}
    )
    return result["validated_items"]
