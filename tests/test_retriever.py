"""
Offline tests for src/retrieval/retriever.py::retrieve_relevant_chunks.

Mocks the Azure OpenAI embedder and Azure AI Search SearchClient so no real
endpoint/API key or network call is needed. Covers the hybrid-search happy
path (transcript_id filter always applied), missing/empty transcript_id
raising ValueError, the empty-query / non-positive top_k / no-match
"return [], no error" cases, and that a real SDK failure propagates rather
than being swallowed, per specs/retrieval-pipeline.md.
"""

import os
from unittest.mock import MagicMock, patch

os.environ.setdefault("AZURE_OPENAI_ENDPOINT", "https://fake.openai.azure.com")
os.environ.setdefault("AZURE_OPENAI_API_KEY", "fake-key")
os.environ.setdefault("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "fake-embedding-deployment")
os.environ.setdefault("AZURE_SEARCH_ENDPOINT", "https://fake.search.windows.net")
os.environ.setdefault("AZURE_SEARCH_API_KEY", "fake-search-key")
os.environ.setdefault("AZURE_SEARCH_INDEX_NAME", "fake-index")

from src.embeddings import embedder
from src.retrieval import retriever


def _fake_embedding_response(vectors):
    response = MagicMock()
    response.data = [MagicMock(embedding=v) for v in vectors]
    return response


def test_retrieve_relevant_chunks_returns_ranked_hits_with_transcript_filter():
    embedder._client = None
    retriever._search_client = None

    fake_openai_client = MagicMock()
    fake_openai_client.embeddings.create.return_value = _fake_embedding_response(
        [[0.1, 0.2]]
    )

    fake_search_client = MagicMock()
    fake_search_client.search.return_value = [
        {
            "transcript_id": "t1",
            "chunk_number": 2,
            "content": "most relevant",
            "@search.score": 0.91,
        },
        {
            "transcript_id": "t1",
            "chunk_number": 0,
            "content": "less relevant",
            "@search.score": 0.55,
        },
    ]

    with (
        patch.object(embedder, "AzureOpenAI", return_value=fake_openai_client),
        patch.object(retriever, "SearchClient", return_value=fake_search_client),
    ):
        result = retriever.retrieve_relevant_chunks(
            "what was decided?", transcript_id="t1", top_k=2
        )

    assert [c.chunk_number for c in result] == [2, 0]
    assert result[0].score == 0.91
    assert result[0].text == "most relevant"
    assert all(c.transcript_id == "t1" for c in result)

    search_kwargs = fake_search_client.search.call_args.kwargs
    assert search_kwargs["filter"] == "transcript_id eq 't1'"
    assert search_kwargs["top"] == 2
    print(
        "PASS: retrieve_relevant_chunks returns ranked hits filtered by transcript_id"
    )


def test_retrieve_relevant_chunks_missing_transcript_id_raises_value_error():
    fake_openai_client = MagicMock()
    fake_search_client = MagicMock()

    with (
        patch.object(embedder, "AzureOpenAI", return_value=fake_openai_client),
        patch.object(retriever, "SearchClient", return_value=fake_search_client),
    ):
        for bad_value in (None, "", "   "):
            try:
                retriever.retrieve_relevant_chunks(
                    "a real query", transcript_id=bad_value
                )
                raised = False
            except ValueError:
                raised = True
            assert (
                raised is True
            ), f"expected ValueError for transcript_id={bad_value!r}"

    fake_openai_client.embeddings.create.assert_not_called()
    fake_search_client.search.assert_not_called()
    print("PASS: missing/empty transcript_id raises ValueError without calling Azure")


def test_retrieve_relevant_chunks_empty_query_returns_empty_list_without_calling_azure():
    embedder._client = None
    retriever._search_client = None

    fake_openai_client = MagicMock()
    fake_search_client = MagicMock()

    with (
        patch.object(embedder, "AzureOpenAI", return_value=fake_openai_client),
        patch.object(retriever, "SearchClient", return_value=fake_search_client),
    ):
        result = retriever.retrieve_relevant_chunks("   ", transcript_id="t1", top_k=5)

    assert result == []
    fake_openai_client.embeddings.create.assert_not_called()
    fake_search_client.search.assert_not_called()
    print("PASS: empty/whitespace query returns [] without calling Azure")


def test_retrieve_relevant_chunks_non_positive_top_k_returns_empty_list():
    result = retriever.retrieve_relevant_chunks(
        "a real query", transcript_id="t1", top_k=0
    )
    assert result == []
    print("PASS: top_k <= 0 returns [] without error")


def test_retrieve_relevant_chunks_no_matches_returns_empty_list():
    embedder._client = None
    retriever._search_client = None

    fake_openai_client = MagicMock()
    fake_openai_client.embeddings.create.return_value = _fake_embedding_response(
        [[0.1, 0.2]]
    )

    fake_search_client = MagicMock()
    fake_search_client.search.return_value = []

    with (
        patch.object(embedder, "AzureOpenAI", return_value=fake_openai_client),
        patch.object(retriever, "SearchClient", return_value=fake_search_client),
    ):
        result = retriever.retrieve_relevant_chunks(
            "no chunks match this", transcript_id="t1", top_k=5
        )

    assert result == []
    search_kwargs = fake_search_client.search.call_args.kwargs
    assert search_kwargs["filter"] == "transcript_id eq 't1'"
    print("PASS: zero matches returns [], not an error")


def test_retrieve_relevant_chunks_propagates_search_failure():
    embedder._client = None
    retriever._search_client = None

    fake_openai_client = MagicMock()
    fake_openai_client.embeddings.create.return_value = _fake_embedding_response(
        [[0.1, 0.2]]
    )

    fake_search_client = MagicMock()
    fake_search_client.search.side_effect = RuntimeError("Azure Search is down")

    with (
        patch.object(embedder, "AzureOpenAI", return_value=fake_openai_client),
        patch.object(retriever, "SearchClient", return_value=fake_search_client),
    ):
        try:
            retriever.retrieve_relevant_chunks(
                "a real query", transcript_id="t1", top_k=5
            )
            raised = False
        except RuntimeError:
            raised = True

    assert raised is True
    print("PASS: a real Azure Search failure propagates rather than being swallowed")


if __name__ == "__main__":
    test_retrieve_relevant_chunks_returns_ranked_hits_with_transcript_filter()
    test_retrieve_relevant_chunks_missing_transcript_id_raises_value_error()
    test_retrieve_relevant_chunks_empty_query_returns_empty_list_without_calling_azure()
    test_retrieve_relevant_chunks_non_positive_top_k_returns_empty_list()
    test_retrieve_relevant_chunks_no_matches_returns_empty_list()
    test_retrieve_relevant_chunks_propagates_search_failure()
    print("\nAll retriever tests passed.")
