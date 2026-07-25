"""Placeholder for shared data models/schemas (e.g., pydantic models)."""

from pydantic import BaseModel


class DocumentChunk(BaseModel):
    """
    Represents a single chunk of a preprocessed document.

    Purpose:
        Shared data structure passed between preprocessing, retrieval,
        and extraction stages of the pipeline.
    """

    transcript_id: str
    chunk_number: int
    text: str


class ActionItem(BaseModel):
    """
    Represents a single task, commitment, deadline, or assignment
    extracted from a meeting transcript.

    Purpose:
        Output contract of the extraction agent (src/extraction/agent.py) —
        every field must be grounded in `source_snippet`, the actual
        transcript text the item was extracted from.
    """

    task: str
    owner: str | None
    priority: str
    type: str
    source_snippet: str


class ValidatedItem(BaseModel):
    """
    Wraps a single ActionItem with the Validation Agent's soft-validation
    results.

    Purpose:
        Output contract of the validation layer (src/validation/validator.py)
        — never rejects or modifies `item`, only attaches flags/confidence
        so HITL review can prioritize which items need a closer look.
        See specs/agent2-validation.md.
    """

    item: ActionItem
    flags: list[str]
    confidence: str
    needs_review: bool


class ExtractedItem:
    """
    Represents a single structured item extracted from source content
    (e.g., a candidate work item for Azure Boards).

    Purpose:
        Shared data structure passed between the extraction, validation,
        and integration stages of the pipeline.
    """

    pass
