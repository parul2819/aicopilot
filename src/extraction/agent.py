"""Extraction Agent: LangGraph agent that converts a transcript into structured action items.

See specs/agent1-extraction.md for the full design.
"""

import os
import re
from typing import TypedDict

import tiktoken
from azure.core.credentials import AzureKeyCredential
from azure.search.documents import SearchClient
from dotenv import load_dotenv
from langgraph.graph import END, START, StateGraph
from openai import AzureOpenAI
from pydantic import BaseModel

from src.embeddings._retry import retry_with_backoff
from src.embeddings.embedder import AZURE_OPENAI_API_VERSION
from src.models.schemas import ActionItem

load_dotenv()

SAFE_TOKEN_LIMIT = 30_000
TOKEN_ENCODING_NAME = "cl100k_base"

# Azure AI Search indexing is near-real-time, not instant: a search run right
# after embed_and_index_transcript's upsert can still return 0 results for a
# transcript that has chunks. Retry a few times with backoff before accepting
# 0 as the real answer.
FETCH_CHUNKS_MAX_RETRIES = 3
FETCH_CHUNKS_RETRY_BASE_DELAY = 1.0

_SYSTEM_PROMPT = (
    "You are an extraction agent for meeting transcripts. Read the transcript "
    "text below and extract every task, commitment, deadline, or assignment "
    "that was actually discussed.\n\n"
    "For each action item, extract:\n"
    "- task: what needs to be done.\n"
    "- owner: the person responsible, or null if the transcript does not "
    "clearly state who owns it. Never guess an owner.\n"
    "- priority: the priority as stated or reasonably implied by the "
    "discussion.\n"
    "- type: the kind of item (e.g. task, bug, decision, follow-up).\n"
    "- source_snippet: the exact transcript text this item is grounded in.\n\n"
    "Rules:\n"
    "- Every field must be traceable to the transcript text — do not invent "
    "or infer information that was not actually said.\n"
    "- Mentioning a person's name in passing is not an action item — only "
    "extract items where a task, commitment, deadline, or assignment was "
    "actually discussed.\n"
    '- If the owner is ambiguous (e.g. "someone from the team"), set '
    "owner to null rather than guessing.\n"
    "- If the transcript contains no action items, return an empty list."
)

_search_client: SearchClient | None = None
_chat_client: AzureOpenAI | None = None
_token_encoding = None
_graph = None


class _ChunksNotYetIndexed(Exception):
    """
    Internal signal only — never escapes _fetch_all_chunks.

    Raised to make retry_with_backoff retry a 0-result search: Azure AI
    Search indexing lag looks identical to "no chunks" from the search
    response alone, so this is how _fetch_all_chunks tells the decorator
    "try again" instead of accepting 0 immediately.
    """


class _BatchExtraction(BaseModel):
    """Wrapper schema for the LLM's structured-output response for one batch."""

    items: list[ActionItem]


class _AgentState(TypedDict):
    transcript_id: str
    chunks: list[dict]
    batches: list[str]
    batch_results: list[list[ActionItem]]
    action_items: list[ActionItem]


def _get_search_client() -> SearchClient:
    global _search_client
    if _search_client is None:
        _search_client = SearchClient(
            endpoint=os.environ["AZURE_SEARCH_ENDPOINT"],
            index_name=os.environ["AZURE_SEARCH_INDEX_NAME"],
            credential=AzureKeyCredential(os.environ["AZURE_SEARCH_API_KEY"]),
        )
    return _search_client


def _get_chat_client() -> AzureOpenAI:
    global _chat_client
    if _chat_client is None:
        _chat_client = AzureOpenAI(
            azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
            api_key=os.environ["AZURE_OPENAI_API_KEY"],
            api_version=AZURE_OPENAI_API_VERSION,
        )
    return _chat_client


def _get_token_encoding():
    global _token_encoding
    if _token_encoding is None:
        _token_encoding = tiktoken.get_encoding(TOKEN_ENCODING_NAME)
    return _token_encoding


def _fetch_all_chunks(transcript_id: str) -> list[dict]:
    """
    Fetch every chunk for transcript_id, ordered by chunk_number ascending.

    Azure AI Search indexing is near-real-time, not instant, so a search
    run immediately after embed_and_index_transcript's upsert can still
    return 0 results for a transcript that genuinely has chunks. Retries
    up to FETCH_CHUNKS_MAX_RETRIES times with backoff (reusing
    embeddings._retry.retry_with_backoff, this project's existing
    retry/backoff pattern) before accepting 0 as the real answer — a
    transcript that truly has no chunks still resolves to [] once every
    retry comes back empty.
    """
    attempts = 0

    @retry_with_backoff(
        max_attempts=FETCH_CHUNKS_MAX_RETRIES + 1,
        base_delay=FETCH_CHUNKS_RETRY_BASE_DELAY,
    )
    def _search_once() -> list[dict]:
        nonlocal attempts
        attempts += 1
        results = _get_search_client().search(
            search_text="*",
            filter=f"transcript_id eq '{transcript_id}'",
            select=["transcript_id", "chunk_number", "content"],
            order_by=["chunk_number asc"],
        )
        chunks = sorted(results, key=lambda r: r["chunk_number"])
        if not chunks:
            raise _ChunksNotYetIndexed(transcript_id)
        return chunks

    try:
        chunks = _search_once()
    except _ChunksNotYetIndexed:
        return []

    if attempts > 1:
        print(
            f"_fetch_all_chunks: transcript_id={transcript_id!r} found "
            f"{len(chunks)} chunk(s) after {attempts - 1} retry/retries "
            "(Azure AI Search indexing lag)"
        )
    return chunks


def _batch_chunks(chunks: list[dict]) -> list[str]:
    """Concatenate chunks in order into batches, each capped at SAFE_TOKEN_LIMIT tokens."""
    encoding = _get_token_encoding()
    batches: list[str] = []
    current_texts: list[str] = []
    current_tokens = 0

    for chunk in chunks:
        text = chunk["content"]
        text_tokens = len(encoding.encode(text))
        if current_texts and current_tokens + text_tokens > SAFE_TOKEN_LIMIT:
            batches.append("\n\n".join(current_texts))
            current_texts = []
            current_tokens = 0
        current_texts.append(text)
        current_tokens += text_tokens

    if current_texts:
        batches.append("\n\n".join(current_texts))

    return batches


def _extract_batch(batch_text: str) -> list[ActionItem]:
    """One structured-extraction LLM call for a single batch of transcript text."""
    completion = _get_chat_client().chat.completions.parse(
        model=os.environ["AZURE_OPENAI_CHAT_DEPLOYMENT"],
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": batch_text},
        ],
        response_format=_BatchExtraction,
    )
    parsed = completion.choices[0].message.parsed
    if parsed is None:
        raise ValueError(
            "LLM returned no parsed structured output for an extraction batch"
        )
    return parsed.items


def _normalize_task(task: str) -> str:
    return re.sub(r"\s+", " ", task.strip()).lower()


def _merge_batch_results(batch_results: list[list[ActionItem]]) -> list[ActionItem]:
    """
    Merge per-batch action items into one list, de-duplicating items that span
    a batch boundary (same normalized task, same or compatible owner).
    """
    merged: list[ActionItem] = []

    for batch in batch_results:
        for item in batch:
            normalized_task = _normalize_task(item.task)
            duplicate_index = None
            for i, existing in enumerate(merged):
                if _normalize_task(existing.task) != normalized_task:
                    continue
                if (
                    existing.owner == item.owner
                    or existing.owner is None
                    or item.owner is None
                ):
                    duplicate_index = i
                    break

            if duplicate_index is None:
                merged.append(item)
                continue

            existing = merged[duplicate_index]
            if existing.owner is None and item.owner is not None:
                merged[duplicate_index] = item

    return merged


def _fetch_chunks_node(state: _AgentState) -> dict:
    return {"chunks": _fetch_all_chunks(state["transcript_id"])}


def _route_after_fetch(state: _AgentState) -> str:
    return "batch_chunks" if state["chunks"] else "no_chunks"


def _batch_chunks_node(state: _AgentState) -> dict:
    return {"batches": _batch_chunks(state["chunks"])}


def _extract_batches_node(state: _AgentState) -> dict:
    return {
        "batch_results": [_extract_batch(batch_text) for batch_text in state["batches"]]
    }


def _merge_results_node(state: _AgentState) -> dict:
    return {"action_items": _merge_batch_results(state["batch_results"])}


def _no_chunks_node(state: _AgentState) -> dict:
    return {"action_items": []}


def _build_graph():
    graph = StateGraph(_AgentState)
    graph.add_node("fetch_chunks", _fetch_chunks_node)
    graph.add_node("batch_chunks", _batch_chunks_node)
    graph.add_node("extract_batches", _extract_batches_node)
    graph.add_node("merge_results", _merge_results_node)
    graph.add_node("no_chunks", _no_chunks_node)

    graph.add_edge(START, "fetch_chunks")
    graph.add_conditional_edges(
        "fetch_chunks",
        _route_after_fetch,
        {"batch_chunks": "batch_chunks", "no_chunks": "no_chunks"},
    )
    graph.add_edge("batch_chunks", "extract_batches")
    graph.add_edge("extract_batches", "merge_results")
    graph.add_edge("merge_results", END)
    graph.add_edge("no_chunks", END)

    return graph.compile()


def _get_graph():
    global _graph
    if _graph is None:
        _graph = _build_graph()
    return _graph


def extract_action_items(transcript_id: str) -> list[ActionItem]:
    """
    Extract every action item (task, commitment, deadline, or assignment)
    discussed in a transcript, as grounded structured data.

    Input:
        transcript_id (str): Identifies the transcript whose chunks should
            be fetched from Azure AI Search. Required — raises ValueError
            if missing/empty, same convention as the retrieval functions.

    Output:
        list[ActionItem]: Every action item found in the transcript, each
            grounded in a `source_snippet`. Empty list is a valid outcome
            (e.g. a purely informational meeting), not an error.

    Purpose:
        Reads every chunk of the transcript directly (not similarity-based
        retrieval, which optimizes for best-match rather than coverage) and
        extracts action items via an LLM, batching by token count so
        transcripts of any length are handled without manual tuning. See
        specs/agent1-extraction.md.

    Raises:
        ValueError: If transcript_id is missing or empty.
        Exception: Propagated as-is from the Azure AI Search or Azure
            OpenAI SDKs, or if the LLM fails to produce parseable
            structured output for a batch — these are infrastructure
            failures, not a normal "no action items" case.
    """
    if not transcript_id or not transcript_id.strip():
        raise ValueError("transcript_id is required")

    result = _get_graph().invoke(
        {
            "transcript_id": transcript_id,
            "chunks": [],
            "batches": [],
            "batch_results": [],
            "action_items": [],
        }
    )
    return result["action_items"]
