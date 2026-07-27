"""Ingestion module: persists raw meeting transcript text to Azure Blob Storage."""

import os
import uuid

from azure.storage.blob import BlobServiceClient
from dotenv import load_dotenv

load_dotenv()


def _upload_to_blob(transcript_id: str, text: str) -> str:
    """
    Upload transcript text to Azure Blob Storage, named after the transcript_id.

    Input:
        transcript_id (str): Unique identifier for the transcript.
        text (str): Raw transcript text to persist.

    Output:
        str: The URL of the blob that was written.

    Purpose:
        Isolates the actual storage mechanism from ingest_transcript, using
        the same Blob container that download_transcript reads from, so a
        transcript can be retrieved immediately after ingestion.
    """
    blob_service = BlobServiceClient(
        account_url=f"https://{os.environ['AZURE_STORAGE_ACCOUNT_NAME']}.blob.core.windows.net",
        credential=os.environ["AZURE_STORAGE_ACCOUNT_KEY"],
    )
    container_client = blob_service.get_container_client(
        os.environ["AZURE_STORAGE_CONTAINER_NAME"]
    )
    blob_client = container_client.get_blob_client(f"{transcript_id}.txt")
    blob_client.upload_blob(text, overwrite=True)
    return blob_client.url


def ingest_transcript(text: str) -> dict:
    """
    Ingest a raw meeting transcript: assign it a unique transcript_id and
    persist the raw text to storage.

    Input:
        text (str): Raw transcript text, already read from its source
            (e.g. a local file or, later, an Azure Blob).

    Output:
        dict: {"transcript_id": str, "file_path": str} identifying and
            locating the saved transcript. file_path is the Blob URL.

    Purpose:
        Entry point for bringing a raw transcript into the system before
        any preprocessing/chunking occurs. Persists to the same Azure Blob
        container that download_transcript reads from.

    Raises:
        ValueError: If the input text is empty or blank.
    """
    if not text or not text.strip():
        raise ValueError("Transcript text must not be empty.")

    transcript_id = str(uuid.uuid4())
    file_path = _upload_to_blob(transcript_id, text)

    return {"transcript_id": transcript_id, "file_path": file_path}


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
