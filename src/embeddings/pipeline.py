"""Pipeline module: orchestrates batched, resumable embedding + indexing of chunks."""

import logging

from src.embeddings.embedder import embed_texts
from src.embeddings.status_tracker import StatusTracker
from src.embeddings.vector_store import ensure_index_exists, upsert_chunks
from src.models.schemas import DocumentChunk

logger = logging.getLogger(__name__)

DEFAULT_BATCH_SIZE = 15


def embed_and_index_transcript(
    transcript_id: str,
    chunks: list[DocumentChunk],
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> dict:
    """
    Embed a transcript's chunks and upsert them into the Azure AI Search
    vector index, in resumable batches.

    Input:
        transcript_id (str): Identifier of the transcript the chunks belong to.
        chunks (list[DocumentChunk]): Chunks produced by
            preprocessing.cleaner.chunk_transcript for this transcript.
        batch_size (int): Number of chunks embedded/upserted per batch
            (10-20 recommended; default 15).

    Output:
        dict: {
            "transcript_id": str,
            "total_chunks": int,
            "skipped_empty": int,
            "indexed": int,
            "failed_batches": list[int],
            "success": bool,
        }
        `success` is True only when every non-empty chunk was indexed and
        no batch failed.

    Purpose:
        Implements the embed-and-index approach from
        specs/embedd-and-vectordb.md: batch the chunks, embed each batch,
        upsert it, and only then checkpoint it as done — so a failed or
        interrupted run can be retried and will skip already-completed
        batches (via StatusTracker) while never producing duplicate index
        entries (via the idempotent chunk id in vector_store).
    """
    non_empty_chunks = [c for c in chunks if c.text and c.text.strip()]
    skipped_empty = len(chunks) - len(non_empty_chunks)

    batches = [
        non_empty_chunks[i : i + batch_size]
        for i in range(0, len(non_empty_chunks), batch_size)
    ]

    status = StatusTracker()
    indexed = 0
    failed_batches: list[int] = []
    index_ready = False

    try:
        for batch_index, batch in enumerate(batches):
            if status.is_batch_done(transcript_id, batch_index):
                indexed += len(batch)
                continue

            chunk_numbers = [c.chunk_number for c in batch]

            try:
                vectors = embed_texts([c.text for c in batch])
            except Exception:
                logger.error(
                    "Embedding failed for transcript=%s batch=%d after retries",
                    transcript_id,
                    batch_index,
                    exc_info=True,
                )
                failed_batches.append(batch_index)
                continue

            if not index_ready:
                ensure_index_exists(vector_dimensions=len(vectors[0]))
                index_ready = True

            try:
                upsert_chunks(batch, vectors)
            except Exception:
                logger.error(
                    "Azure AI Search upsert failed for transcript=%s batch=%d after retries",
                    transcript_id,
                    batch_index,
                    exc_info=True,
                )
                failed_batches.append(batch_index)
                continue

            try:
                status.mark_batch_done(transcript_id, batch_index, chunk_numbers)
            except Exception:
                logger.error(
                    "Status DB write failed for transcript=%s batch=%d — batch IS "
                    "indexed but not checkpointed; a re-run will safely redo it",
                    transcript_id,
                    batch_index,
                    exc_info=True,
                )

            indexed += len(batch)
    finally:
        status.close()

    return {
        "transcript_id": transcript_id,
        "total_chunks": len(chunks),
        "skipped_empty": skipped_empty,
        "indexed": indexed,
        "failed_batches": failed_batches,
        "success": indexed == len(non_empty_chunks) and not failed_batches,
    }
