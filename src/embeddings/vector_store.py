"""Vector store module: creates/uses the Azure AI Search index and upserts embedded chunks."""

import os

from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import ResourceNotFoundError
from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
from azure.search.documents.indexes.models import (
    HnswAlgorithmConfiguration,
    SearchableField,
    SearchField,
    SearchFieldDataType,
    SearchIndex,
    SimpleField,
    VectorSearch,
    VectorSearchProfile,
)
from dotenv import load_dotenv

from src.embeddings._retry import retry_with_backoff
from src.models.schemas import DocumentChunk

load_dotenv()

VECTOR_ALGORITHM_NAME = "embedd-and-vectordb-hnsw"
VECTOR_PROFILE_NAME = "embedd-and-vectordb-vector-profile"

_index_client: SearchIndexClient | None = None
_search_client: SearchClient | None = None


def _get_index_client() -> SearchIndexClient:
    global _index_client
    if _index_client is None:
        _index_client = SearchIndexClient(
            endpoint=os.environ["AZURE_SEARCH_ENDPOINT"],
            credential=AzureKeyCredential(os.environ["AZURE_SEARCH_API_KEY"]),
        )
    return _index_client


def _get_search_client() -> SearchClient:
    global _search_client
    if _search_client is None:
        _search_client = SearchClient(
            endpoint=os.environ["AZURE_SEARCH_ENDPOINT"],
            index_name=os.environ["AZURE_SEARCH_INDEX_NAME"],
            credential=AzureKeyCredential(os.environ["AZURE_SEARCH_API_KEY"]),
        )
    return _search_client


def make_chunk_id(transcript_id: str, chunk_number: int) -> str:
    """
    Build the idempotent Azure AI Search document key for a chunk.

    Input:
        transcript_id (str): Identifier of the parent transcript.
        chunk_number (int): The chunk's position within the transcript.

    Output:
        str: A stable key (transcript_id + chunk_number) so re-upserting
            the same chunk always overwrites the same document instead of
            creating a duplicate.
    """
    return f"{transcript_id}_{chunk_number}"


def ensure_index_exists(vector_dimensions: int) -> None:
    """
    Create the configured Azure AI Search index if it doesn't already exist.

    Input:
        vector_dimensions (int): Dimensionality of the embedding vectors
            that will be stored (must match the embedding deployment).

    Output:
        None.

    Purpose:
        Lazily provisions the vector index (id, transcript_id, chunk_number,
        content, content_vector fields + HNSW vector search config) the
        first time chunks are indexed, so callers don't need to set up the
        index out-of-band.
    """
    index_client = _get_index_client()
    index_name = os.environ["AZURE_SEARCH_INDEX_NAME"]

    try:
        index_client.get_index(index_name)
        return
    except ResourceNotFoundError:
        pass

    fields = [
        SimpleField(name="id", type=SearchFieldDataType.String, key=True),
        SimpleField(
            name="transcript_id", type=SearchFieldDataType.String, filterable=True
        ),
        SimpleField(
            name="chunk_number",
            type=SearchFieldDataType.Int32,
            filterable=True,
            sortable=True,
        ),
        SearchableField(name="content", type=SearchFieldDataType.String),
        SearchField(
            name="content_vector",
            type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
            searchable=True,
            vector_search_dimensions=vector_dimensions,
            vector_search_profile_name=VECTOR_PROFILE_NAME,
        ),
    ]

    vector_search = VectorSearch(
        algorithms=[HnswAlgorithmConfiguration(name=VECTOR_ALGORITHM_NAME)],
        profiles=[
            VectorSearchProfile(
                name=VECTOR_PROFILE_NAME,
                algorithm_configuration_name=VECTOR_ALGORITHM_NAME,
            )
        ],
    )

    index_client.create_index(
        SearchIndex(name=index_name, fields=fields, vector_search=vector_search)
    )


@retry_with_backoff()
def upsert_chunks(chunks: list[DocumentChunk], vectors: list[list[float]]) -> None:
    """
    Upsert a batch of embedded chunks into the Azure AI Search index.

    Input:
        chunks (list[DocumentChunk]): Chunks in the batch, in the same
            order as `vectors`.
        vectors (list[list[float]]): Embedding vector per chunk.

    Output:
        None.

    Purpose:
        Writes (or overwrites, via the idempotent chunk id) each chunk's
        text, metadata, and embedding into the vector index.

    Raises:
        RuntimeError: If Azure AI Search reports any document in the batch
            as failed, so the caller does not mark the batch as done.
    """
    search_client = _get_search_client()
    documents = [
        {
            "id": make_chunk_id(chunk.transcript_id, chunk.chunk_number),
            "transcript_id": chunk.transcript_id,
            "chunk_number": chunk.chunk_number,
            "content": chunk.text,
            "content_vector": vector,
        }
        for chunk, vector in zip(chunks, vectors)
    ]
    results = search_client.merge_or_upload_documents(documents=documents)
    failed = [r for r in results if not r.succeeded]
    if failed:
        raise RuntimeError(
            f"Azure AI Search upsert failed for {len(failed)} of {len(documents)} document(s)"
        )
