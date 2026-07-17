"""Pipeline module: wires ingestion, preprocessing, and embeddings into one call."""

from src.embeddings.pipeline import embed_and_index_transcript
from src.ingestion.loader import download_transcript
from src.preprocessing.cleaner import chunk_transcript


def process_transcript(transcript_id: str) -> dict:
    """
    Run an already-ingested transcript through chunking, embedding, and
    indexing into Azure AI Search.

    Input:
        transcript_id (str): Identifier of a transcript previously ingested
            via ingestion.loader.ingest_transcript, whose raw text is
            retrievable from Azure Blob Storage via download_transcript.

    Output:
        dict: The result from embeddings.pipeline.embed_and_index_transcript
            (transcript_id, total_chunks, skipped_empty, indexed,
            failed_batches, success).

    Purpose:
        Single entry point for the ingestion -> preprocessing -> embeddings
        stages of the pipeline described in CLAUDE.md, so callers don't
        need to invoke chunk_transcript and embed_and_index_transcript
        separately.
    """
    text = download_transcript(transcript_id)
    chunks = chunk_transcript(transcript_id, text)
    return embed_and_index_transcript(transcript_id, chunks)
