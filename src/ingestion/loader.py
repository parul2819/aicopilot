"""Ingestion module: persists raw meeting transcript text to local storage."""

import os
import uuid
from pathlib import Path

from azure.storage.blob import BlobServiceClient
from dotenv import load_dotenv

load_dotenv()

RAW_TRANSCRIPTS_DIR = Path("data/raw_transcripts")


def _save_to_local_storage(transcript_id: str, text: str) -> Path:
    """
    Write transcript text to a local file named after the transcript_id.

    Input:
        transcript_id (str): Unique identifier for the transcript.
        text (str): Raw transcript text to persist.

    Output:
        Path: The path of the file that was written.

    Purpose:
        Isolates the actual storage mechanism from ingest_transcript, so
        this can be swapped for an Azure Blob upload later without
        changing the ingestion function's interface.
    """
    RAW_TRANSCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
    file_path = RAW_TRANSCRIPTS_DIR / f"{transcript_id}.txt"
    file_path.write_text(text, encoding="utf-8")
    return file_path


def ingest_transcript(text: str) -> dict:
    """
    Ingest a raw meeting transcript: assign it a unique transcript_id and
    persist the raw text to storage.

    Input:
        text (str): Raw transcript text, already read from its source
            (e.g. a local file or, later, an Azure Blob).

    Output:
        dict: {"transcript_id": str, "file_path": str} identifying and
            locating the saved transcript.

    Purpose:
        Entry point for bringing a raw transcript into the system before
        any preprocessing/chunking occurs. Storage is local disk for now;
        swapping to Azure Blob later only requires changing
        _save_to_local_storage.

    Raises:
        ValueError: If the input text is empty or blank.
    """
    if not text or not text.strip():
        raise ValueError("Transcript text must not be empty.")

    transcript_id = str(uuid.uuid4())
    file_path = _save_to_local_storage(transcript_id, text)

    return {"transcript_id": transcript_id, "file_path": str(file_path)}


def download_transcript(transcript_id: str) -> str:
    """
    Download a transcript's raw text from Azure Blob Storage.

    Input:
        transcript_id (str): Unique identifier of the transcript, used as
            the blob name (<transcript_id>.txt).

    Output:
        str: The transcript's raw text.

    Purpose:
        Inverse of the Blob upload path — lets downstream stages (e.g.
        preprocessing/chunking) fetch a previously ingested transcript by
        id without knowing the storage mechanism.
    """
    blob_service = BlobServiceClient(
        account_url=f"https://{os.environ['AZURE_STORAGE_ACCOUNT_NAME']}.blob.core.windows.net",
        credential=os.environ["AZURE_STORAGE_ACCOUNT_KEY"],
    )
    container_client = blob_service.get_container_client(
        os.environ["AZURE_STORAGE_CONTAINER_NAME"]
    )
    blob_client = container_client.get_blob_client(f"{transcript_id}.txt")
    return blob_client.download_blob().readall().decode("utf-8")
