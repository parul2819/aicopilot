# Orchestrator Agent

LangGraph agent that routes a transcript through the full pipeline:
Extraction Agent → Validation Layer → (future: HITL → Boards Agent).
Ties together the three pieces already built as independent functions.

## Goal
Given a `transcript_id`, run extraction and validation in sequence and
return the validated, review-ready list of action items — the single
entrypoint the rest of the system (API layer, CLI, HITL step) will call,
instead of each caller wiring extraction + validation together itself.

## Scope for this pass
Boards Agent does not exist yet (Azure DevOps PAT pending). The
orchestrator stops after validation and returns the validated list. Wiring
in HITL confirmation and the Boards Agent call is a separate, later step —
this spec explicitly does not build them, just leaves the graph in a shape
where adding a node after validation is straightforward.

## Approach
Simple two-node sequential graph (no branching/decision-making needed yet
— this is intentionally a pipeline, not a decision-making agent):

```
START → extract → validate → END
```

1. **extract node** — calls `extract_action_items(transcript_id)` from
   src/extraction/agent.py, unchanged.
2. **validate node** — calls `validate_action_items(items)` from
   src/validation/validator.py, unchanged.

Both existing functions are reused as-is — the orchestrator does not
reimplement their logic, only sequences them.

## Input
- `transcript_id` (str, required): same mandatory-parameter convention as
  extraction/retrieval — raise `ValueError` if missing/empty.

## Output
`list[ValidatedItem]` — same as `validate_action_items`'s output, passed
through unchanged. Empty list is valid (transcript had no action items).

## Edge Cases
- `transcript_id` missing/empty → `ValueError`, same as extraction/
  retrieval (fail fast, don't call extraction at all).
- Extraction returns `[]` (no action items in transcript) → validation
  still runs (on an empty list, itself returns `[]`) — don't special-case
  this, let it flow through naturally.
- Extraction raises a real error (e.g. malformed LLM output for a batch,
  Azure Search/OpenAI failure) → propagate as-is, do not catch and
  swallow. The orchestrator doesn't add its own error handling on top of
  what extraction/validation already do correctly.

## Success Criteria
- `orchestrate_transcript(transcript_id)` produces identical output to
  manually calling `validate_action_items(extract_action_items(transcript_id))`
  — the orchestrator is purely a sequencing wrapper, no behavior changes.
- Adding a node after `validate` (for HITL/Boards) later requires no
  changes to the extract/validate nodes themselves — just a new edge from
  `validate` to the new node instead of to `END`.

## Explicitly Out of Scope (for now)
- HITL confirmation step.
- Boards Agent call / Azure Boards ticket creation.
- Any branching logic (e.g. skip Boards call if all items are low
  confidence) — the graph is a straight line for now; branching is a
  later concern once HITL/Boards nodes exist to branch toward.
