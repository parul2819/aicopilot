"""
Offline tests for src/models/schemas.py::DocumentChunk.

DocumentChunk is the shared pydantic contract produced by
src/preprocessing/cleaner.py and consumed by the embeddings/retrieval
stages (see CLAUDE.md). No src/-external calls are involved, so this
needs no mocking, and no matching specs/*.md file exists for
src/models/ — these cases are derived from the model's own docstring
contract (fields: transcript_id: str, chunk_number: int, text: str)
and verified pydantic v2 behavior.

ExtractedItem in the same module is still a bare `pass` stub (not a
BaseModel yet), so it is intentionally not tested here.
"""

from pydantic import ValidationError

from src.models.schemas import DocumentChunk


def test_document_chunk_creates_with_valid_fields():
    chunk = DocumentChunk(transcript_id="t1", chunk_number=2, text="hello world")

    assert chunk.transcript_id == "t1"
    assert chunk.chunk_number == 2
    assert chunk.text == "hello world"
    print("PASS: DocumentChunk creates successfully with valid field values")


def test_document_chunk_missing_required_field_raises_validation_error():
    for kwargs in (
        {"chunk_number": 0, "text": "hi"},  # missing transcript_id
        {"transcript_id": "t1", "text": "hi"},  # missing chunk_number
        {"transcript_id": "t1", "chunk_number": 0},  # missing text
    ):
        try:
            DocumentChunk(**kwargs)
            raised = False
        except ValidationError:
            raised = True
        assert raised is True, f"expected ValidationError for kwargs={kwargs!r}"
    print("PASS: missing any required field raises ValidationError")


def test_document_chunk_non_numeric_chunk_number_raises_validation_error():
    try:
        DocumentChunk(transcript_id="t1", chunk_number="not-a-number", text="hi")
        raised = False
    except ValidationError:
        raised = True
    assert raised is True
    print("PASS: non-numeric chunk_number raises ValidationError")


def test_document_chunk_coerces_numeric_string_chunk_number_to_int():
    chunk = DocumentChunk(transcript_id="t1", chunk_number="3", text="hi")

    assert chunk.chunk_number == 3
    assert isinstance(chunk.chunk_number, int)
    print("PASS: numeric-string chunk_number is coerced to int")


def test_document_chunk_allows_empty_string_text():
    # The model itself does not forbid empty/whitespace text; skipping such
    # chunks is a responsibility of the embeddings pipeline
    # (see specs/embedd-and-vectordb.md), not of this schema.
    chunk = DocumentChunk(transcript_id="t1", chunk_number=0, text="")

    assert chunk.text == ""
    print("PASS: DocumentChunk allows empty-string text (filtering happens downstream)")


def test_document_chunk_equality_and_serialization():
    chunk_a = DocumentChunk(transcript_id="t1", chunk_number=0, text="dup")
    chunk_b = DocumentChunk(transcript_id="t1", chunk_number=0, text="dup")
    chunk_c = DocumentChunk(transcript_id="t1", chunk_number=1, text="dup")

    assert chunk_a == chunk_b
    assert chunk_a != chunk_c
    assert chunk_a.model_dump() == {
        "transcript_id": "t1",
        "chunk_number": 0,
        "text": "dup",
    }
    print(
        "PASS: DocumentChunk equality is field-based and model_dump round-trips correctly"
    )


def test_document_chunk_ignores_unknown_extra_fields():
    chunk = DocumentChunk(
        transcript_id="t1", chunk_number=0, text="x", unexpected_field="nope"
    )

    assert not hasattr(chunk, "unexpected_field")
    assert chunk.model_dump() == {
        "transcript_id": "t1",
        "chunk_number": 0,
        "text": "x",
    }
    print("PASS: unknown extra fields passed to DocumentChunk are ignored, not stored")


if __name__ == "__main__":
    test_document_chunk_creates_with_valid_fields()
    test_document_chunk_missing_required_field_raises_validation_error()
    test_document_chunk_non_numeric_chunk_number_raises_validation_error()
    test_document_chunk_coerces_numeric_string_chunk_number_to_int()
    test_document_chunk_allows_empty_string_text()
    test_document_chunk_equality_and_serialization()
    test_document_chunk_ignores_unknown_extra_fields()
    print("\nAll schemas tests passed.")
