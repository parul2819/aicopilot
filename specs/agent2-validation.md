# Validation Agent (Layer)

Soft validation for the Extraction Agent's output. Runs after extraction,
before HITL review. Never rejects or drops an item — only flags issues so
a human can see and decide during HITL.

## Goal
Given the list of `ActionItem`s from the Extraction Agent, attach flags to
any item with a potential issue, so HITL review can surface "needs a closer
look" items instead of treating every extracted item as equally trustworthy.

## Why "soft" (flag, never reject)
Per project scope: fail-safe over fail-open, but never fail-closed either —
a flagged item still reaches the human. Auto-rejecting here would mean a
real action item silently never reaches Azure Boards, which is worse than
asking a human to glance at it. This layer only adds information; it never
removes an item from the list.

## Rules checked (per item)

1. **`owner_missing`** — `owner` is `None`. The most common and highest-
   signal flag: extraction already refuses to guess, so a null owner
   means a human needs to assign one before this becomes a Boards ticket.

2. **`type_not_recognized`** — `type` is not one of the known values:
   `{"task", "bug", "decision", "follow-up"}` (the same set the extraction
   prompt was told to use). Doesn't reject the item — the LLM may have
   used a reasonable synonym — just flags it so a human confirms/corrects
   the category.

3. **`source_snippet_missing`** — `source_snippet` is empty/blank. This
   is the grounding proof; an item without one has lost its traceability
   back to the transcript and should always be double-checked.

4. **`task_too_short`** — `task` is under a minimum length (fewer than 3
   words) after whitespace normalization. A very short task string
   ("Fix it", "Docs") is a signal the extraction may have under-specified
   the item.

## Confidence score
Rather than a separate LLM call to "guess" a confidence number (which
would itself be an ungrounded estimate), confidence is derived directly
from the flags above — deterministic, not another model call:
- 0 flags → `confidence = "high"`
- 1 flag → `confidence = "medium"`
- 2+ flags → `confidence = "low"`

`owner_missing` and `source_snippet_missing` are the two flags that most
directly affect whether the item is usable — if either fires alongside
any other flag, confidence is `"low"` regardless of total count.

## Input
`list[ActionItem]` — the Extraction Agent's output, unmodified.

## Output
`list[ValidatedItem]`, where each `ValidatedItem` wraps the original item:
```python
class ValidatedItem(BaseModel):
    item: ActionItem
    flags: list[str]        # e.g. ["owner_missing", "type_not_recognized"]
    confidence: str          # "high" | "medium" | "low"
    needs_review: bool       # True if flags is non-empty
```
Order is preserved from the input list. Every input item produces exactly
one output item — nothing is dropped, nothing is added.

## Edge Cases
- Empty input list → return `[]` (valid, not an error — extraction found
  no action items).
- Item passes all checks → `flags: []`, `confidence: "high"`,
  `needs_review: False`.
- Multiple flags on one item → all are listed in `flags`, not just the
  first one found.
- `type` value differs only in case/whitespace from a known value (e.g.
  `"Task "`) → normalize (strip + lowercase) before comparing, so this
  does NOT count as `type_not_recognized`. Trivial formatting shouldn't
  look like a real content issue.

## Success Criteria
- Every input item appears exactly once in the output, in the same order.
- No item is ever dropped, merged, or modified — only wrapped with
  flags/confidence/needs_review.
- Flag rules are deterministic — running validation twice on the same
  input always produces identical output.
- `needs_review` is `True` if and only if `flags` is non-empty.

## Explicitly Out of Scope (for now)
- Auto-correcting any field (e.g. guessing a missing owner) — validation
  only flags, never edits.
- HITL UI/endpoints that consume this output — separate feature.
- A model-based confidence score (e.g. asking the LLM how sure it is) —
  the deterministic flag-count approach above is intentional, so
  confidence is explainable and reproducible rather than another
  ungrounded estimate.
