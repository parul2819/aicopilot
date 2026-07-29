# Feature: Fix Owner/AssignedTo Silent-Drop Limitation

## Problem
Currently, ActionItem.owner (extracted from the transcript, a free-text
name) is passed directly to Azure Boards' System.AssignedTo field via
_build_fields. If that name doesn't match a real, registered member of
the shivansh19june org, Azure DevOps silently ignores the assignment —
the work item is created but shows "No one selected," with no error, no
warning, and no record that an owner was even extracted. This has been
observed directly (owner="Rahul", owner="Parul" both silently dropped
in manual testing).

## Goal
Never silently lose the extracted owner information. Either assign it
correctly to a real org member, or make it visibly clear in the work
item that an owner was extracted but couldn't be matched/assigned.

## Scope
Only src/integration/azure_boards/agent.py. No changes to extraction,
validation, or HITL — the owner value they produce is unchanged; only
how the Boards Agent uses it changes.

## Required first step — do not guess
Before writing any matching logic, connect to the official Azure DevOps
MCP server (same npx/stdio setup already in place) and inspect its full
tool list for anything that can look up org/project members (identities,
users, team members). Do not assume a tool name — list actual available
tools and report what's found before proceeding. If no such tool exists
in this MCP server's toolset, fall back to the "Explicitly Out of Scope"
note below rather than inventing a REST call outside the MCP boundary.

## Approach (once the right lookup tool is confirmed to exist)
1. When building fields for an item with a non-empty owner, have the
   agent attempt to resolve it: search project/org members for a
   display-name match (case-insensitive, allow partial/fuzzy match on
   first name — e.g. "Rahul" should match "Rahul Sharma" if that's the
   only Rahul in the org). Use the LLM's own judgment for this fuzzy
   match by including the member list and the extracted owner name in
   the agent's prompt/context, rather than writing custom fuzzy-string-
   matching code — this keeps the "genuine agent decision" character of
   this component intact, consistent with how it already decides
   search-vs-create.
2. Confident match (exactly one plausible member) → set
   System.AssignedTo to that member's real identity (email/descriptor,
   whatever the lookup tool returns as the correct value for
   AssignedTo — confirm the exact field format needed from the tool's
   response, don't assume it's the same as display name).
3. No match, or multiple equally-plausible matches (ambiguous) → do NOT
   set System.AssignedTo. Instead, prepend to System.Description:
   "[Suggested owner from transcript: <name> — not found or ambiguous
   in Azure DevOps org, please assign manually]" followed by the
   original source_snippet-derived description, so the information is
   preserved and visible to whoever triages the backlog.
4. owner=None (already the case today) → no change, System.AssignedTo
   omitted, no suggested-owner note needed since there was nothing
   extracted.

## Success Criteria
- An item with an owner name that matches exactly one real org member
  gets correctly assigned in Azure Boards (AssignedTo shows that
  person, not "No one selected").
- An item with an owner name that doesn't match anyone gets created
  unassigned, but its description visibly says who was suggested — no
  more silent data loss.
- Existing field-mapping tests (priority, type, owner=None omission) in
  tests/test_agent.py continue to pass unchanged. Add new test cases
  for: confident-match assignment, no-match suggested-owner note,
  ambiguous-match suggested-owner note.

## Explicitly Out of Scope
- If the MCP server's toolset genuinely has no member-lookup capability
  at all, do not build a custom Azure DevOps REST call outside MCP to
  compensate (that would reintroduce the custom-server problem we just
  fixed). In that case, stop and report back what's actually available
  so we can decide the fallback together, rather than silently
  defaulting to the "always add suggested-owner note, never attempt
  assignment" behavior without confirming that's acceptable.
- Maintaining/caching a local copy of the org member list — look it up
  fresh via the tool each time (this project's scale doesn't need
  caching optimization yet).
