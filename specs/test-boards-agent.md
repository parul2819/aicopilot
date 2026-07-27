# Feature: Offline Tests for Boards Agent (src/integration/azure_boards/agent.py)

## Goal
No test coverage exists for the Boards Agent. Add offline tests that mock
the MCP client/tools and the chat model, following the same pattern as
tests/test_orchestrator_agent.py and tests/test_review.py — no real npx
subprocess, no real Azure DevOps API call, no real LLM call.

## Scope
Only tests/test_agent.py (new file). No changes to
src/integration/azure_boards/agent.py itself.

## Approach
Mock at the `_get_agent` boundary — patch it to return a fake agent object
whose `.ainvoke()` returns a hand-built `{"messages": [...]}` dict
simulating different LLM/tool-call outcomes. This avoids needing a real or
fake MCP server. Since `_push_item`/`_push_all`/`push_to_boards` are
async-driven via `asyncio.run`, tests can call `push_to_boards` directly
(it's the public sync entrypoint) with `_get_agent` mocked to return an
async-compatible fake (e.g. a MagicMock whose `.ainvoke` is an AsyncMock).

Cases to cover:
1. **Created path**: fake message history includes a ToolMessage named
   `wit_query_by_wiql` whose content JSON-encodes `{"workItems": []}`, and
   a ToolMessage named `wit_create_work_item` whose content JSON-encodes a
   work item dict → `push_to_boards([item])` returns
   `[{"status": "created", "work_item": {...}}]`.
2. **Duplicate path**: fake history has `wit_query_by_wiql` returning a
   non-empty `workItems` list, then `wit_get_work_item` returning the
   matched item's full details → `push_to_boards([item])` returns
   `[{"status": "duplicate", "work_item": {...}}]`.
3. **No-tool-call failure**: fake history has no matching ToolMessages at
   all → `push_to_boards([item])` raises `RuntimeError` (matches
   `_parse_agent_result`'s documented behavior — this is the scenario we
   hit for real during manual HITL testing, so lock it in as a regression
   test even without knowing the LLM-side root cause yet).
4. **Empty input**: `push_to_boards([])` returns `[]`, and `_get_agent` is
   never called (no wasted LLM/MCP setup for empty input).
5. **Field mapping** (`_build_fields`, `_work_item_type` — call directly,
   no agent involved):
   - priority "high"/"medium"/"low" → "1"/"2"/"3" (as strings, matching
     the real function's `str(...)` call); unrecognized/empty → "3"
   - type "bug" (any case/whitespace) → "Bug"; anything else → "Task"
   - `owner=None` → no `System.AssignedTo` entry in the returned fields
     list at all; `owner="Alice"` → `System.AssignedTo` present with
     value "Alice"
6. **`_parse_json_content`**: unit-tested directly against both the
   prompt-injection-wrapped format (a random-hash-delimited wrapper
   around JSON, per the function's docstring) and plain JSON with no
   wrapper — both should parse to the same dict. Also test malformed/
   non-JSON input returns None rather than raising.

## Success Criteria
- All new tests pass without any real network/subprocess/LLM call.
- Running `python tests/test_agent.py` directly prints a PASS line per
  test and "All Boards Agent tests passed." at the end, matching the
  existing test files' convention.

## Explicitly Out of Scope
- Any live/integration test against real Azure DevOps — that's what
  scripts/smoke_test_boards_agent.py already covers, kept separate.
- Diagnosing why the real LLM sometimes doesn't call any tool (case 3
  reproduces the symptom as a regression test; the root cause
  investigation via scripts/diagnose_boards_agent.py is a separate,
  still-open task).
