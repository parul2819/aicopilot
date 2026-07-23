# Extraction Agent

LangGraph-based agent that converts a meeting transcript into a structured
list of action items. Combines chunk retrieval and LLM-based extraction in
one agent (per project scope — no separate Knowledge/Planning agents).

## Goal
Given a `transcript_id`, return every task, commitment, deadline, or
assignment discussed in that transcript as structured, grounded JSON —
without missing any and without hallucinating fields that weren't actually
said.

## Why not similarity-based retrieval for this step
Retrieval (top_k / threshold mode, built earlier) answers "what's most
relevant to this specific query" — it's a best-match tool, not a coverage
tool. Extraction needs the opposite guarantee: every action item in the
transcript must be found, not just the ones that best match some query.
So this agent does NOT call retrieve_relevant_chunks / retrieve_with_threshold.
It reads every chunk of the transcript directly, in order.

(Retrieval functions remain available/reusable for future features that
genuinely need best-match search — e.g. "find what was said about X" —
just not for this exhaustive-extraction step.)

## Approach

1. **Fetch all chunks for the transcript**
   Query Azure AI Search filtered by `transcript_id` only (no vector/hybrid
   search, no query text) — just fetch every chunk belonging to this
   transcript, ordered by `chunk_number`.

2. **Batch chunks by token count, not by chunk count or time**
   Concatenate chunks in order into batches, each batch capped at
   `SAFE_TOKEN_LIMIT = 30,000` tokens (well under gpt-5-mini's ~272,000
   token context window, leaving comfortable room for the prompt +
   structured output).
   - Short transcripts (e.g. a single sprint-planning meeting) naturally
     produce exactly one batch — no special-casing needed.
   - Long transcripts (e.g. a multi-hour meeting) naturally split into
     multiple batches, in the same code path.
   - Rejected alternatives: fixed chunk-count batching (doesn't bound
     token size, since chunks can vary and this project's chunks are
     already token-bounded but batch totals aren't) and time-window
     batching (transcripts have no per-utterance timestamps in this
     project's text-only format, and spoken pace doesn't correlate with
     token density anyway).

3. **One LLM call per batch — structured extraction**
   For each batch, call gpt-5-mini (Azure OpenAI) with the batch's
   concatenated chunk text and a prompt instructing it to extract action
   items into this schema per item:
   ```
   {"task": str, "owner": str | null, "priority": str, "type": str, "source_snippet": str}
   ```
   - Grounded extraction only — every field must trace back to actual
     transcript text. No inferred/guessed owners or deadlines.
   - If a field can't be determined from the text (e.g. no clear owner),
     the LLM returns null for that field rather than guessing — validation
     layer (separate feature) will flag these for human review.

4. **Merge results across batches**
   Concatenate the per-batch action item lists into one list.
   - Only one batch in the common case (short transcript) → merge is a
     no-op.
   - Multiple batches (long transcript) → simple de-duplication pass:
     if two items have the same `task` (case-insensitive, whitespace-
     normalized) and same `owner`, treat as a duplicate (can happen when
     a discussion spans a batch boundary via chunk overlap) and keep only
     one, preferring the one with a non-null owner if they differ.

## Input
- `transcript_id` (str, required): identifies the transcript whose chunks
  should be fetched from Azure AI Search. Same mandatory-filter convention
  as the retrieval functions — raise `ValueError` if missing/empty.

## Output
`list[ActionItem]`, where each `ActionItem` has:
- `task` (str)
- `owner` (str | None)
- `priority` (str)
- `type` (str)
- `source_snippet` (str)

Empty list is a valid outcome (transcript had no action items — e.g. a
purely informational meeting) — not an error.

## Edge Cases
- No chunks found for `transcript_id` → return `[]`, not an error (same
  "empty is valid" principle as retrieval).
- Transcript small enough for one batch → single LLM call, merge step is
  a pass-through.
- Transcript large enough to require multiple batches → each batch
  processed independently; merge step de-duplicates boundary-spanning
  items as described above.
- LLM returns malformed/non-schema JSON for a batch → treat as a real
  error for that batch (propagate, don't silently drop the batch's
  results) — this is an infrastructure/parsing failure, not "no action
  items."
- A chunk mentions a person's name without assigning them a task (e.g.
  referenced only in passing) → must not produce a spurious action item;
  the LLM prompt must make clear that mentions alone aren't action items.
- Same action item's owner is ambiguous from the text itself (e.g. task
  assigned to "someone from the team") → `owner: null`, not a guess.

## Success Criteria
- Every actual action item in the transcript appears in the output
  exactly once, regardless of transcript length or how many batches it
  took to process.
- No field is populated with information that isn't traceable to the
  transcript text (`source_snippet` must support every other field).
- Batch count scales automatically with transcript length — no manual
  tuning needed per transcript.
- Duplicate items caused by batch-boundary overlap are merged, not
  double-counted.

## Explicitly Out of Scope (for now)
- Validation layer (soft validation, confidence scoring) — separate
  feature, consumes this agent's output.
- Orchestrator wiring (Extraction Agent as a node in the larger LangGraph
  pipeline) — separate feature.
- Tuning the token limit or prompt based on real extraction-quality
  results — 20,000 is a starting point.
