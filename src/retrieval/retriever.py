"""Retrieval module: embeds a query and runs hybrid search against Azure AI Search."""

import os

from azure.core.credentials import AzureKeyCredential
from azure.search.documents import SearchClient
from azure.search.documents.models import VectorizedQuery
from dotenv import load_dotenv
from pydantic import BaseModel
from sentence_transformers import CrossEncoder
from torch.nn import Sigmoid

from src.embeddings.embedder import embed_texts

load_dotenv()

_search_client: SearchClient | None = None
_reranker: CrossEncoder | None = None

RERANKER_MODEL_NAME = "cross-encoder/ms-marco-MiniLM-L-6-v2"
THRESHOLD_CANDIDATE_POOL = 30
THRESHOLD_LEVELS = (0.5, 0.4, 0.3)
THRESHOLD_MAX_RESULTS = 10


def _get_search_client() -> SearchClient:
    global _search_client
    if _search_client is None:
        _search_client = SearchClient(
            endpoint=os.environ["AZURE_SEARCH_ENDPOINT"],
            index_name=os.environ["AZURE_SEARCH_INDEX_NAME"],
            credential=AzureKeyCredential(os.environ["AZURE_SEARCH_API_KEY"]),
        )
    return _search_client


def _get_reranker() -> CrossEncoder:
    global _reranker
    if _reranker is None:
        _reranker = CrossEncoder(
            RERANKER_MODEL_NAME, default_activation_function=Sigmoid()
        )
    return _reranker


class RetrievedChunk(BaseModel):
    """A DocumentChunk-shaped search hit with its relevance score attached."""

    transcript_id: str
    chunk_number: int
    text: str
    score: float
    rerank_score: float | None = None


class ThresholdRetrievalResult(BaseModel):
    """Result of confidence-threshold retrieval (see retrieve_with_threshold)."""

    found: bool
    chunks: list[RetrievedChunk]
    threshold_used: float | None


def _hybrid_search(query: str, transcript_id: str, top: int) -> list[RetrievedChunk]:
    """Run hybrid (vector + BM25) search scoped to transcript_id, fetching `top` hits."""
    vector = embed_texts([query])[0]

    search_kwargs = {
        "search_text": query,
        "vector_queries": [
            VectorizedQuery(
                vector=vector, k_nearest_neighbors=top, fields="content_vector"
            )
        ],
        "top": top,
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

    return _hybrid_search(query, transcript_id, top_k)


def retrieve_with_threshold(query: str, transcript_id: str) -> ThresholdRetrievalResult:
    """
    Retrieve chunks the system is confident are relevant, using a
    cross-encoder reranker over a broad hybrid-search candidate pool,
    instead of a fixed top_k cut.

    Input:
        query (str): The natural language query or search text.
        transcript_id (str): Restricts results to chunks from this
            transcript only. Required — always applied as a filter.

    Output:
        ThresholdRetrievalResult: `found` is True iff at least one chunk
            cleared 0.3 rerank score. `chunks` holds up to 10 chunks
            (each with `rerank_score` set), ranked by rerank_score
            descending. `threshold_used` is whichever of 0.5/0.4/0.3
            actually produced the result, or None if nothing cleared 0.3.

    Purpose:
        Confidence-based alternative to top_k retrieval: only returns
        chunks the reranker is genuinely confident about, so callers can
        show a graceful "not confident enough" message instead of forcing
        weak matches downstream. See specs/retrieval-threshold-mode.md.

    Raises:
        ValueError: If transcript_id is missing or empty.
        Exception: Propagated as-is from the Azure OpenAI / Azure AI
            Search SDKs, or from the cross-encoder reranker (model load
            or predict failure) — these are infrastructure failures, not
            a normal "no results" case.
    """
    if not transcript_id or not transcript_id.strip():
        raise ValueError("transcript_id is required")

    if not query or not query.strip():
        return ThresholdRetrievalResult(found=False, chunks=[], threshold_used=None)

    candidates = _hybrid_search(query, transcript_id, THRESHOLD_CANDIDATE_POOL)

    if not candidates:
        return ThresholdRetrievalResult(found=False, chunks=[], threshold_used=None)

    pairs = [(query, c.text) for c in candidates]
    scores = _get_reranker().predict(pairs)

    scored = [
        c.model_copy(update={"rerank_score": float(s)})
        for c, s in zip(candidates, scores)
    ]

    for threshold in THRESHOLD_LEVELS:
        matched = [c for c in scored if c.rerank_score >= threshold]
        if matched:
            matched.sort(key=lambda c: c.rerank_score, reverse=True)
            return ThresholdRetrievalResult(
                found=True,
                chunks=matched[:THRESHOLD_MAX_RESULTS],
                threshold_used=threshold,
            )

    return ThresholdRetrievalResult(found=False, chunks=[], threshold_used=None)
