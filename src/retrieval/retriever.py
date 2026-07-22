"""Retrieval module: embeds a query and runs hybrid search against Azure AI Search."""

import os

from azure.core.credentials import AzureKeyCredential
from azure.search.documents import SearchClient
from azure.search.documents.models import VectorizedQuery
from dotenv import load_dotenv
from pydantic import BaseModel

from src.embeddings.embedder import embed_texts

load_dotenv()

_search_client: SearchClient | None = None


def _get_search_client() -> SearchClient:
    global _search_client
    if _search_client is None:
        _search_client = SearchClient(
            endpoint=os.environ["AZURE_SEARCH_ENDPOINT"],
            index_name=os.environ["AZURE_SEARCH_INDEX_NAME"],
            credential=AzureKeyCredential(os.environ["AZURE_SEARCH_API_KEY"]),
        )
    return _search_client


class RetrievedChunk(BaseModel):
    """A DocumentChunk-shaped search hit with its relevance score attached."""

    transcript_id: str
    chunk_number: int
    text: str
    score: float


def retrieve_relevant_chunks(
    query: str, transcript_id: str, top_k: int = 5
) -> list[RetrievedChunk]:
    """
    Retrieve the most relevant document chunks for a given query using
    the configured Azure AI Search index.

    Input:
        query (str): The natural language query or search text.
        transcript_id (str): Restricts results to chunks from this
            transcript only. Required — always applied as a filter.
        top_k (int): Maximum number of relevant chunks to return.

    Output:
        list[RetrievedChunk]: Ranked list (descending relevance score) of
            relevant document chunks, each carrying transcript_id,
            chunk_number, text, and score. Empty list if nothing matches.

    Purpose:
        Provides the retrieval step of a RAG pipeline, fetching context
        relevant to a user query or downstream extraction task.

    Raises:
        ValueError: If transcript_id is missing or empty.
        Exception: Propagated as-is from the Azure OpenAI or Azure AI
            Search SDKs if the query/index is unavailable or misconfigured
            — not swallowed, since that's an infrastructure failure rather
            than a normal "no results" case.
    """
    if not transcript_id or not transcript_id.strip():
        raise ValueError("transcript_id is required")

    if not query or not query.strip() or top_k <= 0:
        return []

    vector = embed_texts([query])[0]

    search_kwargs = {
        "search_text": query,
        "vector_queries": [
            VectorizedQuery(
                vector=vector, k_nearest_neighbors=top_k, fields="content_vector"
            )
        ],
        "top": top_k,
        "select": ["transcript_id", "chunk_number", "content"],
        "filter": f"transcript_id eq '{transcript_id}'",
    }

    results = _get_search_client().search(**search_kwargs)

    return [
        RetrievedChunk(
            transcript_id=r["transcript_id"],
            chunk_number=r["chunk_number"],
            text=r["content"],
            score=r["@search.score"],
        )
        for r in results
    ]
