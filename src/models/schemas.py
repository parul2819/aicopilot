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


class ExtractedItem:
    """
    Represents a single structured item extracted from source content
    (e.g., a candidate work item for Azure Boards).

    Purpose:
        Shared data structure passed between the extraction, validation,
        and integration stages of the pipeline.
    """

    pass
