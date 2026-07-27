"""Pipeline module: wires ingestion, preprocessing, and embeddings into one call."""

from src.embeddings.pipeline import embed_and_index_transcript
from src.ingestion.loader import download_transcript, ingest_transcript
from src.orchestrator.agent import orchestrate_transcript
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


def run_end_to_end(transcript_text: str) -> dict:
    """
    Run a raw transcript through ingestion, processing (chunking/embedding/
    indexing), and extraction/validation in one call.

    Input:
        transcript_text (str): Raw transcript text, not yet ingested.

    Output:
        dict: {"transcript_id": str, "processing_result": dict,
            "validated_items": list[ValidatedItem]}.

    Purpose:
        Single entry point for the ingestion -> processing ->
        extraction/validation pipeline, so a future API layer has one call
        to make for "upload a transcript". Stops short of HITL review and
        pushing to Boards, which belong to a later, per-item step. See
        specs/end-to-end-pipeline.md.

    Raises:
        ValueError: Propagated as-is from ingest_transcript if
            transcript_text is empty or blank.
        Exception: Propagated as-is from process_transcript or
            orchestrate_transcript.
    """
    ingest_result = ingest_transcript(transcript_text)
    transcript_id = ingest_result["transcript_id"]

    processing_result = process_transcript(transcript_id)
    validated_items = orchestrate_transcript(transcript_id)

    return {
        "transcript_id": transcript_id,
        "processing_result": processing_result,
        "validated_items": validated_items,
    }
