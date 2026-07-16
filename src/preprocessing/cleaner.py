"""Preprocessing module: splits raw transcript text into chunks."""

from langchain_text_splitters import RecursiveCharacterTextSplitter

from src.models.schemas import DocumentChunk

CHUNK_SIZE = 500
CHUNK_OVERLAP = 50


def chunk_transcript(transcript_id: str, text: str) -> list[DocumentChunk]:
    """
    Split raw transcript text into overlapping chunks for embedding/retrieval.

    Input:
        transcript_id (str): Identifier of the transcript being chunked.
        text (str): Raw transcript text, as produced by the ingestion module.

    Output:
        list[DocumentChunk]: Ordered chunks, each tagged with the
            transcript_id and its chunk_number.

    Purpose:
        Prepares raw ingested content (chunking) so it can be reliably
        indexed and retrieved later.
    """
    splitter = RecursiveCharacterTextSplitter(
        separators=["\n\n", "\n", ". ", " "],
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
    )
    pieces = splitter.split_text(text)

    return [
        DocumentChunk(transcript_id=transcript_id, chunk_number=i, text=piece)
        for i, piece in enumerate(pieces)
    ]
