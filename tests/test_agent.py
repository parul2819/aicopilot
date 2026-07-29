"""
Offline tests for src/integration/azure_boards/agent.py.

Mocks at the `_get_agent` boundary — no real npx/MCP subprocess, no real
Azure DevOps API call, no real LLM call. `_get_agent` is patched to return
a fake agent whose `.ainvoke()` returns a hand-built `{"messages": [...]}`
dict simulating the react agent's tool-calling trace, so `push_to_boards`
(the public sync entrypoint) can be exercised end-to-end offline. Also unit
tests `_build_fields`, `_work_item_type`, and `_parse_json_content`
directly. See specs/test-boards-agent.md.
"""

import json
from unittest.mock import AsyncMock, MagicMock, patch

from langchain_core.messages import ToolMessage

from src.integration.azure_boards import agent
from src.models.schemas import ActionItem, ValidatedItem


def _make_item(
    task: str = "Fix refund bug",
    owner: str | None = "Alice",
    priority: str = "high",
    type_: str = "bug",
) -> ValidatedItem:
    return ValidatedItem(
        item=ActionItem(
            task=task,
            owner=owner,
            priority=priority,
            type=type_,
            source_snippet="Alice will fix the refund bug by Friday.",
        ),
        flags=[],
        confidence="high",
        needs_review=False,
    )


def _tool_message(name: str, payload: dict, tool_call_id: str = "1") -> ToolMessage:
    return ToolMessage(
        content=json.dumps(payload), name=name, tool_call_id=tool_call_id
    )


def _fake_agent(messages: list) -> MagicMock:
    fake = MagicMock()
    fake.ainvoke = AsyncMock(return_value={"messages": messages})
    return fake


def test_push_to_boards_created_path():
    item = _make_item()
    messages = [
        _tool_message("wit_query_by_wiql", {"workItems": []}, "1"),
        _tool_message("wit_create_work_item", {"id": 123, "fields": {}}, "2"),
    ]

    with patch.object(
        agent, "_get_agent", AsyncMock(return_value=_fake_agent(messages))
    ):
        result = agent.push_to_boards([item])

    assert result == [{"status": "created", "work_item": {"id": 123, "fields": {}}}]
    print(
        "PASS: push_to_boards returns created status when wit_create_work_item is called"
    )


def test_push_to_boards_duplicate_path():
    item = _make_item()
    messages = [
        _tool_message("wit_query_by_wiql", {"workItems": [{"id": 99}]}, "1"),
        _tool_message(
            "wit_get_work_item", {"id": 99, "fields": {"System.Title": "x"}}, "2"
        ),
    ]

    with patch.object(
        agent, "_get_agent", AsyncMock(return_value=_fake_agent(messages))
    ):
        result = agent.push_to_boards([item])

    assert result == [
        {
            "status": "duplicate",
            "work_item": {"id": 99, "fields": {"System.Title": "x"}},
        }
    ]
    print(
        "PASS: push_to_boards returns duplicate status when a matching work item is found"
    )


def test_push_to_boards_no_tool_call_raises_runtime_error():
    item = _make_item()
    messages = [_tool_message("some_other_tool", {"unrelated": True}, "1")]

    with patch.object(
        agent, "_get_agent", AsyncMock(return_value=_fake_agent(messages))
    ):
        try:
            agent.push_to_boards([item])
            raised = False
        except RuntimeError:
            raised = True

    assert raised is True
    print("PASS: push_to_boards raises RuntimeError when no relevant tool was called")


def test_push_to_boards_empty_input_returns_empty_and_skips_agent():
    with patch.object(agent, "_get_agent") as fake_get_agent:
        result = agent.push_to_boards([])

    assert result == []
    fake_get_agent.assert_not_called()
    print("PASS: push_to_boards([]) returns [] without ever calling _get_agent")


def test_build_fields_priority_mapping():
    for priority, expected in [("high", "1"), ("medium", "2"), ("low", "3")]:
        item = _make_item(priority=priority).item
        fields = agent._build_fields(item)
        priority_field = next(
            f for f in fields if f["name"] == "Microsoft.VSTS.Common.Priority"
        )
        assert priority_field["value"] == expected, f"priority={priority!r}"

    for unrecognized in ["urgent", ""]:
        item = _make_item(priority=unrecognized).item
        fields = agent._build_fields(item)
        priority_field = next(
            f for f in fields if f["name"] == "Microsoft.VSTS.Common.Priority"
        )
        assert priority_field["value"] == "3", f"priority={unrecognized!r}"
    print(
        "PASS: _build_fields maps priority high/medium/low to 1/2/3, else defaults to 3"
    )


def test_build_fields_owner_mapping():
    item_without_owner = _make_item(owner=None).item
    fields = agent._build_fields(item_without_owner)
    assigned_to = [f for f in fields if f["name"] == "System.AssignedTo"]
    assert len(assigned_to) == 0
    description = next(
        f for f in fields if f["name"] == "System.Description"
    )
    assert description["value"] == item_without_owner.source_snippet
    print(
        "PASS: _build_fields omits System.AssignedTo and adds no suggested-owner "
        "note when owner is None"
    )


def test_build_fields_owner_present_adds_suggested_owner_note():
    # The Azure DevOps MCP server exposes no member-lookup tool, so any
    # non-empty owner can never be confidently resolved to a real org
    # identity here — it always gets surfaced as a suggested-owner note
    # instead of being set on System.AssignedTo (see specs/fix-owner-assignment.md).
    item = _make_item(owner="Rahul").item
    fields = agent._build_fields(item)

    assigned_to = [f for f in fields if f["name"] == "System.AssignedTo"]
    assert len(assigned_to) == 0

    description = next(f for f in fields if f["name"] == "System.Description")
    assert description["value"] == (
        "[Suggested owner from transcript: Rahul — not found or ambiguous "
        "in Azure DevOps org, please assign manually]\n" + item.source_snippet
    )
    print(
        "PASS: _build_fields never sets System.AssignedTo and instead prepends "
        "a suggested-owner note to the description when owner is set"
    )


def test_build_fields_owner_present_no_match_and_ambiguous_both_get_note():
    # No lookup tool exists to distinguish "no match" from "ambiguous match"
    # (see spec's Required first step) — both collapse to the same
    # suggested-owner note path, exercised here with two different names.
    for owner in ["Parul", "Sam"]:
        item = _make_item(owner=owner).item
        fields = agent._build_fields(item)
        description = next(
            f for f in fields if f["name"] == "System.Description"
        )
        assert description["value"].startswith(
            f"[Suggested owner from transcript: {owner} — not found or "
            "ambiguous in Azure DevOps org, please assign manually]\n"
        )
        assert not any(f["name"] == "System.AssignedTo" for f in fields)
    print(
        "PASS: _build_fields adds the suggested-owner note for any non-empty "
        "owner, covering both no-match and ambiguous-match cases"
    )


def test_work_item_type_mapping():
    for type_value, expected in [("bug", "Bug"), (" BUG ", "Bug"), ("Bug", "Bug")]:
        item = _make_item(type_=type_value).item
        assert agent._work_item_type(item) == expected, f"type={type_value!r}"

    for other in ["task", "story", ""]:
        item = _make_item(type_=other).item
        assert agent._work_item_type(item) == "Task", f"type={other!r}"
    print("PASS: _work_item_type maps 'bug' (any case/whitespace) to Bug, else Task")


def test_parse_json_content_plain_json():
    payload = {"workItems": [{"id": 1}]}
    text = json.dumps(payload)
    assert agent._parse_json_content(text) == payload
    print("PASS: _parse_json_content parses plain unwrapped JSON")


def test_parse_json_content_untrusted_wrapper():
    payload = {"workItems": [{"id": 1}]}
    wrapped = (
        f"<<abc123>> [UNTRUSTED CONTENT] <<abc123>>{json.dumps(payload)}<</abc123>>"
    )
    assert agent._parse_json_content(wrapped) == payload
    print("PASS: _parse_json_content strips the untrusted-content wrapper around JSON")


def test_parse_json_content_malformed_returns_none():
    assert agent._parse_json_content("not json at all") is None
    assert agent._parse_json_content("{not valid json}") is None
    print("PASS: _parse_json_content returns None for malformed/non-JSON input")


if __name__ == "__main__":
    test_push_to_boards_created_path()
    test_push_to_boards_duplicate_path()
    test_push_to_boards_no_tool_call_raises_runtime_error()
    test_push_to_boards_empty_input_returns_empty_and_skips_agent()
    test_build_fields_priority_mapping()
    test_build_fields_owner_mapping()
    test_build_fields_owner_present_adds_suggested_owner_note()
    test_build_fields_owner_present_no_match_and_ambiguous_both_get_note()
    test_work_item_type_mapping()
    test_parse_json_content_plain_json()
    test_parse_json_content_untrusted_wrapper()
    test_parse_json_content_malformed_returns_none()
    print("\nAll Boards Agent tests passed.")
