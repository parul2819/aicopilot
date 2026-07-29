"""
Offline tests for src/preprocessing/cleaner.py::chunk_transcript.

Pure logic (RecursiveCharacterTextSplitter over a string), no Azure/network
calls involved, so nothing needs mocking. The two existing files that
touch this module -- tests/test_chunk.py and tests/test_blob_chunk.py --
are live smoke scripts (no asserts, no PASS output, and they depend on a
local sample_transcript_01.txt file / a real Azure Blob download), not
offline/assert-based coverage, so this file adds that missing offline
coverage.

No specs/*.md file matches src/preprocessing, so these cases are derived
from chunk_transcript's own docstring contract (Input/Output/Purpose) and
its module constants (CHUNK_SIZE=500, CHUNK_OVERLAP=50), verified against
the real RecursiveCharacterTextSplitter behavior.
"""

from src.models.schemas import DocumentChunk
from src.preprocessing.cleaner import CHUNK_SIZE, chunk_transcript


def test_chunk_transcript_empty_text_returns_empty_list():
    assert chunk_transcript("t1", "") == []
    print("PASS: empty text produces no chunks")


def test_chunk_transcript_whitespace_only_text_returns_empty_list():
    assert chunk_transcript("t1", "   \n\t  ") == []
    print("PASS: whitespace-only text produces no chunks")


def test_chunk_transcript_short_text_returns_single_chunk_unchanged():
    text = "Hello world. This is a short transcript."
    chunks = chunk_transcript("t1", text)

    assert len(chunks) == 1
    assert isinstance(chunks[0], DocumentChunk)
    assert chunks[0].transcript_id == "t1"
    assert chunks[0].chunk_number == 0
    assert chunks[0].text == text
    print("PASS: text shorter than CHUNK_SIZE returns exactly one unchanged chunk")


def test_chunk_transcript_tags_every_chunk_with_transcript_id():
    parts = [
        f"Paragraph {i} has several words for testing purposes here." for i in range(60)
    ]
    long_text = "\n\n".join(parts)

    chunks = chunk_transcript("transcript-xyz", long_text)

    assert len(chunks) > 1
    assert all(c.transcript_id == "transcript-xyz" for c in chunks)
    print("PASS: every chunk produced from long text carries the given transcript_id")


def test_chunk_transcript_assigns_sequential_zero_based_chunk_numbers():
    parts = [
        f"Paragraph {i} has several words for testing purposes here." for i in range(60)
    ]
    long_text = "\n\n".join(parts)

    chunks = chunk_transcript("t1", long_text)

    assert [c.chunk_number for c in chunks] == list(range(len(chunks)))
    print("PASS: chunk_number is sequential and zero-based across chunks")


def test_chunk_transcript_respects_chunk_size_upper_bound():
    parts = [
        f"Paragraph {i} has several words for testing purposes here." for i in range(60)
    ]
    long_text = "\n\n".join(parts)

    chunks = chunk_transcript("t1", long_text)

    assert len(chunks) > 1
    assert all(len(c.text) <= CHUNK_SIZE for c in chunks)
    print("PASS: no chunk exceeds CHUNK_SIZE characters")


def test_chunk_transcript_different_transcript_ids_are_independent():
    text = "Some shared transcript content here."
    chunks_a = chunk_transcript("a", text)
    chunks_b = chunk_transcript("b", text)

    assert chunks_a[0].transcript_id == "a"
    assert chunks_b[0].transcript_id == "b"
    assert chunks_a[0].text == chunks_b[0].text
    print(
        "PASS: chunking the same text for different transcript_ids tags them independently"
    )


if __name__ == "__main__":
    test_chunk_transcript_empty_text_returns_empty_list()
    test_chunk_transcript_whitespace_only_text_returns_empty_list()
    test_chunk_transcript_short_text_returns_single_chunk_unchanged()
    test_chunk_transcript_tags_every_chunk_with_transcript_id()
    test_chunk_transcript_assigns_sequential_zero_based_chunk_numbers()
    test_chunk_transcript_respects_chunk_size_upper_bound()
    test_chunk_transcript_different_transcript_ids_are_independent()
    print("\nAll chunk_transcript tests passed.")
