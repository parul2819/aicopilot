# Feature: Boards Agent

## Goal
Push already-approved action items into Azure Boards as work items, so
validated output from the pipeline actually lands in the team's delivery
tracking system instead of staying inside this app. This is the final
step referenced (but explicitly deferred) in specs/agent3-orchestrator.md.

## Scope for this pass
HITL confirmation does not exist yet. This spec does **not** design HITL.
The Boards Agent takes a list of already-approved items as input — where
that approval comes from (a future HITL step, or a manually curated list
for now) is a separate concern, same as how the orchestrator left the
Boards call itself for later. `AZURE_DEVOPS_ORG`, `AZURE_DEVOPS_PROJECT`,
and `AZURE_DEVOPS_PAT` are available now (see `.env`), so this is a real
implementation against the live Azure DevOps REST API, not a stub.

## Input
- `items` (`list[ValidatedItem]`, required): already-approved items — the
  caller is responsible for having filtered out anything not approved
  (e.g. `needs_review` items a human hasn't signed off on yet). Empty
  list is valid input (nothing to push), not an error.

## Output
`list[dict]`, one entry per input item, each either:
- `{"status": "created", "work_item": {...}}` — the Azure DevOps work
  item as returned by `create_work_item`, including its ID and URL.
- `{"status": "duplicate", "work_item": {...}}` — the existing work item
  found via the duplicate check; no new item was created.

Same order as the input list, one output entry per input item (nothing
dropped or added), matching the convention `validate_action_items` uses.

## Approach
This uses Microsoft's official Azure DevOps MCP server
(github.com/microsoft/azure-devops-mcp, package `@azure-devops/mcp`),
launched via `npx` over stdio transport. No custom MCP server is written
for this project — we connect to Microsoft's existing, maintained server
as a client instead of reimplementing Azure Boards operations ourselves.
The old `client.py` stub (`create_work_item`/`get_work_item` placeholders)
is superseded and not wired into this flow.

1. **Prerequisite — Node.js** — the official server runs via `npx`, so
   Node.js must be installed on the machine running this agent (check
   `node --version`; install from nodejs.org if missing). This is a new
   runtime dependency alongside the existing Python/Poetry stack.

2. **MCP client setup** — in `src/integration/azure_boards/agent.py`:
   ```python
   from langchain_mcp_adapters.client import MultiServerMCPClient

   mcp_client = MultiServerMCPClient({
       "azure_boards": {
           "command": "npx",
           "args": ["-y", "@azure-devops/mcp", settings.AZURE_DEVOPS_ORG],
           "transport": "stdio",
       }
   })
   tools = await mcp_client.get_tools()
   ```
   Auth: the official server reads Azure DevOps credentials from the
   environment. Confirm the exact expected env var name from the
   server's own docs/README during implementation — it may not be
   exactly `AZURE_DEVOPS_PAT` (our existing `.env` name); document
   whatever the real variable is once confirmed, and add it to `.env`
   alongside (not instead of) the existing entry if the names differ.

3. **Discover the real tool names/schemas first** — before writing the
   agent's prompt or any field-mapping code, connect to the server and
   inspect `tools` (names + input schemas) to see exactly what Microsoft's
   server exposes for creating and searching work items. Do not assume
   tool names like `create_work_item`/`find_work_item_by_title` — those
   were this project's own naming for a custom server that is no longer
   being built; adapt field-mapping and the agent prompt to whatever the
   real server provides.

4. **Field mapping** — same mapping rules as before, applied as arguments
   to whichever real "create work item" tool the server exposes (exact
   parameter names confirmed in step 3):
   - Title ← `item.task`
   - Assigned-to ← `item.owner` (omit if `None` — don't guess or default)
   - Description ← `item.source_snippet` (grounds the item back to the
     transcript text it came from)
   - Priority ← map `item.priority` string to Azure Boards' 1–4 scale
     (`high`→1, `medium`→2, `low`→3; unrecognized → 3, safest default,
     don't fail the push over it)
   - Work item type ← map `item.type`: `"bug"` → `Bug`, everything else
     (`task`, `decision`, `follow-up`, unrecognized) → `Task` (Azure
     Boards has no native "decision"/"follow-up" type — deliberate
     simplification, not an oversight)

5. **Genuine tool-calling agent** — `langgraph.prebuilt.create_react_agent`
   with `gpt-5-mini` and the tools loaded in step 2. System prompt
   instructs: for each item, first use the server's search/query tool to
   look for an existing work item with a matching title, and only call
   the create tool if no match is found. The agent decides which tool to
   call based on the search result — genuine decision-making, not a
   fixed sequence, unlike the extraction/validation/orchestrator pipeline.

6. **Public entrypoint** — `push_to_boards(items: list[ValidatedItem]) ->
   list[dict]` in `agent.py`: drives the react agent per item (or batch,
   if the prompt handles a batch in one run), and normalizes whatever the
   agent/tools returned into this spec's output shape —
   `{"status": "created", "work_item": {...}}` or
   `{"status": "duplicate", "work_item": {...}}` per item, same order as
   input.
   - No retry/backoff logic beyond what the MCP server/SDK already
     provides — same "don't add error handling that isn't needed"
     principle as the orchestrator.

## Edge Cases
- `items` is `[]` → return `[]` immediately, no API calls made.
- An item's `owner` is `None` → create the work item unassigned (omit
  `System.AssignedTo`), don't fail and don't guess an owner.
- An item's `priority` or `type` doesn't match a known value → fall back
  to the safe defaults above (priority 3, type `Task`) rather than
  raising.
- Duplicate found for one item in a batch, not others → each item is
  handled independently; one duplicate doesn't block the rest of the
  batch from being created.
- Azure DevOps API call fails (auth, network, rate limit) → propagate
  the exception as-is; do not catch and swallow, same convention as
  extraction/validation.

## Success Criteria
- `push_to_boards([])` returns `[]` without making any API calls.
- For a batch with no existing duplicates, every item results in a
  `"created"` entry with a real work item ID/URL from Azure DevOps.
- Re-running `push_to_boards` with the same items a second time returns
  `"duplicate"` for all of them (via title match) instead of creating
  copies.
- An item with `owner=None` creates successfully with no assignee set,
  rather than raising or defaulting to a guessed owner.

## Explicitly Out of Scope (for now)
- HITL confirmation / approval mechanism itself (this spec assumes its
  output is already available as this feature's input).
- Updating or closing existing work items (only create + duplicate-check
  are in scope; `get_work_item` already exists for future lookup needs).
- Any branching on confidence/flags — that's HITL's job upstream, not
  this agent's.
