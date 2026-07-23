"""
Offline tests for src/retrieval/retriever.py::retrieve_with_threshold.

Mocks the Azure OpenAI embedder, Azure AI Search SearchClient, and the
CrossEncoder reranker so no real endpoint/API key, network call, or model
download is needed. Covers: trying thresholds 0.5 -> 0.4 -> 0.3 in
order and stopping at the first level with matches, the "nothing clears
0.3" not-an-error case (found=False, empty chunks, threshold_used=None),
the 10-chunk cap (truncated by rerank_score descending), the 30-candidate
hybrid-search pool with the same mandatory transcript_id filter as top_k
mode, missing/empty transcript_id raising ValueError, empty query
returning found=False without calling Azure, the reranker loading only
once (module-level singleton) with a sigmoid activation function so
predict() returns 0-1 normalized scores (not raw logits) comparable
against the 0.5/0.4/0.3 thresholds (calibrated from real testing showing
ms-marco-MiniLM-L-6-v2 scores conversational transcript content around
0.5-0.6 at most, well below the search-engine-style 0.85+ scores it
produces for typical query/passage pairs), and reranker failures
propagating rather than being swallowed, per
specs/retrieval-threshold-mode.md.
"""

import os
from unittest.mock import MagicMock, patch

from torch.nn import Sigmoid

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


def _fake_hit(chunk_number, content="some chunk text", score=0.5):
    return {
        "transcript_id": "t1",
        "chunk_number": chunk_number,
        "content": content,
        "@search.score": score,
    }


def _fake_reranker(scores):
    """A fake CrossEncoder instance whose .predict returns `scores` in order."""
    reranker = MagicMock()
    reranker.predict.return_value = scores
    return reranker


def _reset_singletons():
    embedder._client = None
    retriever._search_client = None
    retriever._reranker = None


def test_retrieve_with_threshold_stops_at_first_level_that_matches():
    _reset_singletons()

    fake_openai_client = MagicMock()
    fake_openai_client.embeddings.create.return_value = _fake_embedding_response(
        [[0.1, 0.2]]
    )

    fake_search_client = MagicMock()
    fake_search_client.search.return_value = [_fake_hit(i) for i in range(5)]

    # 0.5 clears for two candidates -> should stop there, not fall through.
    reranker = _fake_reranker([0.6, 0.55, 0.45, 0.35, 0.2])

    with (
        patch.object(embedder, "AzureOpenAI", return_value=fake_openai_client),
        patch.object(retriever, "SearchClient", return_value=fake_search_client),
        patch.object(retriever, "CrossEncoder", return_value=reranker),
    ):
        result = retriever.retrieve_with_threshold("what was decided?", "t1")

    assert result.found is True
    assert result.threshold_used == 0.5
    assert len(result.chunks) == 2
    assert {c.rerank_score for c in result.chunks} == {0.6, 0.55}
    print("PASS: retrieve_with_threshold stops at the first threshold with matches")


def test_retrieve_with_threshold_falls_back_through_levels():
    _reset_singletons()

    fake_openai_client = MagicMock()
    fake_openai_client.embeddings.create.return_value = _fake_embedding_response(
        [[0.1, 0.2]]
    )

    fake_search_client = MagicMock()
    fake_search_client.search.return_value = [_fake_hit(i) for i in range(3)]

    # Nothing clears 0.5 or 0.4, but two clear 0.3.
    reranker = _fake_reranker([0.35, 0.32, 0.15])

    with (
        patch.object(embedder, "AzureOpenAI", return_value=fake_openai_client),
        patch.object(retriever, "SearchClient", return_value=fake_search_client),
        patch.object(retriever, "CrossEncoder", return_value=reranker),
    ):
        result = retriever.retrieve_with_threshold("a query", "t1")

    assert result.found is True
    assert result.threshold_used == 0.3
    assert len(result.chunks) == 2
    print("PASS: retrieve_with_threshold falls back 0.5 -> 0.4 -> 0.3 in order")


def test_retrieve_with_threshold_no_chunk_clears_03_returns_found_false():
    _reset_singletons()

    fake_openai_client = MagicMock()
    fake_openai_client.embeddings.create.return_value = _fake_embedding_response(
        [[0.1, 0.2]]
    )

    fake_search_client = MagicMock()
    fake_search_client.search.return_value = [_fake_hit(i) for i in range(4)]

    reranker = _fake_reranker([0.29, 0.2, 0.15, 0.05])

    with (
        patch.object(embedder, "AzureOpenAI", return_value=fake_openai_client),
        patch.object(retriever, "SearchClient", return_value=fake_search_client),
        patch.object(retriever, "CrossEncoder", return_value=reranker),
    ):
        result = retriever.retrieve_with_threshold("a query", "t1")

    assert result.found is False
    assert result.chunks == []
    assert result.threshold_used is None
    print(
        "PASS: no chunk clearing 0.3 returns found=False with empty chunks, "
        "not an error"
    )


def test_retrieve_with_threshold_caps_at_10_sorted_by_rerank_score_desc():
    _reset_singletons()

    fake_openai_client = MagicMock()
    fake_openai_client.embeddings.create.return_value = _fake_embedding_response(
        [[0.1, 0.2]]
    )

    fake_search_client = MagicMock()
    fake_search_client.search.return_value = [_fake_hit(i) for i in range(15)]

    # 15 candidates all clear 0.3 but stay below 0.4, with distinct scores.
    scores = [0.3 + (i % 5) * 0.01 for i in range(15)]
    reranker = _fake_reranker(scores)

    with (
        patch.object(embedder, "AzureOpenAI", return_value=fake_openai_client),
        patch.object(retriever, "SearchClient", return_value=fake_search_client),
        patch.object(retriever, "CrossEncoder", return_value=reranker),
    ):
        result = retriever.retrieve_with_threshold("a query", "t1")

    assert result.found is True
    assert result.threshold_used == 0.3
    assert len(result.chunks) == 10
    rerank_scores = [c.rerank_score for c in result.chunks]
    assert rerank_scores == sorted(rerank_scores, reverse=True)
    assert rerank_scores[0] == max(scores)
    print("PASS: results capped at 10, truncated by rerank_score descending")


def test_retrieve_with_threshold_candidate_pool_is_30_with_transcript_filter():
    _reset_singletons()

    fake_openai_client = MagicMock()
    fake_openai_client.embeddings.create.return_value = _fake_embedding_response(
        [[0.1, 0.2]]
    )

    fake_search_client = MagicMock()
    fake_search_client.search.return_value = [_fake_hit(i) for i in range(1)]

    reranker = _fake_reranker([0.9])

    with (
        patch.object(embedder, "AzureOpenAI", return_value=fake_openai_client),
        patch.object(retriever, "SearchClient", return_value=fake_search_client),
        patch.object(retriever, "CrossEncoder", return_value=reranker),
    ):
        retriever.retrieve_with_threshold("a query", "t1")

    search_kwargs = fake_search_client.search.call_args.kwargs
    assert search_kwargs["top"] == 30
    assert search_kwargs["filter"] == "transcript_id eq 't1'"
    assert search_kwargs["vector_queries"][0].k_nearest_neighbors == 30
    print(
        "PASS: candidate pool fetches top=30 with the same mandatory "
        "transcript_id filter as top_k mode"
    )


def test_retrieve_with_threshold_missing_transcript_id_raises_value_error():
    fake_openai_client = MagicMock()
    fake_search_client = MagicMock()
    reranker = _fake_reranker([])

    with (
        patch.object(embedder, "AzureOpenAI", return_value=fake_openai_client),
        patch.object(retriever, "SearchClient", return_value=fake_search_client),
        patch.object(retriever, "CrossEncoder", return_value=reranker),
    ):
        for bad_value in (None, "", "   "):
            try:
                retriever.retrieve_with_threshold("a real query", bad_value)
                raised = False
            except ValueError:
                raised = True
            assert (
                raised is True
            ), f"expected ValueError for transcript_id={bad_value!r}"

    fake_openai_client.embeddings.create.assert_not_called()
    fake_search_client.search.assert_not_called()
    print("PASS: missing/empty transcript_id raises ValueError without calling Azure")


def test_retrieve_with_threshold_empty_query_returns_found_false_without_calling_azure():
    _reset_singletons()

    fake_openai_client = MagicMock()
    fake_search_client = MagicMock()
    reranker = _fake_reranker([])

    with (
        patch.object(embedder, "AzureOpenAI", return_value=fake_openai_client),
        patch.object(retriever, "SearchClient", return_value=fake_search_client),
        patch.object(retriever, "CrossEncoder", return_value=reranker),
    ):
        result = retriever.retrieve_with_threshold("   ", "t1")

    assert result.found is False
    assert result.chunks == []
    assert result.threshold_used is None
    fake_openai_client.embeddings.create.assert_not_called()
    fake_search_client.search.assert_not_called()
    print("PASS: empty/whitespace query returns found=False without calling Azure")


def test_retrieve_with_threshold_no_candidates_returns_found_false():
    _reset_singletons()

    fake_openai_client = MagicMock()
    fake_openai_client.embeddings.create.return_value = _fake_embedding_response(
        [[0.1, 0.2]]
    )

    fake_search_client = MagicMock()
    fake_search_client.search.return_value = []

    reranker = _fake_reranker([])

    with (
        patch.object(embedder, "AzureOpenAI", return_value=fake_openai_client),
        patch.object(retriever, "SearchClient", return_value=fake_search_client),
        patch.object(retriever, "CrossEncoder", return_value=reranker),
    ):
        result = retriever.retrieve_with_threshold(
            "no chunks for this transcript", "t1"
        )

    assert result.found is False
    assert result.chunks == []
    assert result.threshold_used is None
    reranker.predict.assert_not_called()
    print(
        "PASS: no candidates at all (empty transcript) returns found=False, "
        "not an error, without calling the reranker"
    )


def test_retrieve_with_threshold_propagates_reranker_failure():
    _reset_singletons()

    fake_openai_client = MagicMock()
    fake_openai_client.embeddings.create.return_value = _fake_embedding_response(
        [[0.1, 0.2]]
    )

    fake_search_client = MagicMock()
    fake_search_client.search.return_value = [_fake_hit(i) for i in range(3)]

    reranker = MagicMock()
    reranker.predict.side_effect = RuntimeError("reranker model failed to load")

    with (
        patch.object(embedder, "AzureOpenAI", return_value=fake_openai_client),
        patch.object(retriever, "SearchClient", return_value=fake_search_client),
        patch.object(retriever, "CrossEncoder", return_value=reranker),
    ):
        try:
            retriever.retrieve_with_threshold("a real query", "t1")
            raised = False
        except RuntimeError:
            raised = True

    assert raised is True
    print(
        "PASS: a reranker model load/predict failure propagates rather than "
        "being swallowed as 'no results'"
    )


def test_retrieve_with_threshold_loads_reranker_once_as_singleton():
    _reset_singletons()

    fake_openai_client = MagicMock()
    fake_openai_client.embeddings.create.return_value = _fake_embedding_response(
        [[0.1, 0.2]]
    )

    fake_search_client = MagicMock()
    fake_search_client.search.return_value = [_fake_hit(0)]

    reranker = _fake_reranker([0.9])
    cross_encoder_ctor = MagicMock(return_value=reranker)

    with (
        patch.object(embedder, "AzureOpenAI", return_value=fake_openai_client),
        patch.object(retriever, "SearchClient", return_value=fake_search_client),
        patch.object(retriever, "CrossEncoder", cross_encoder_ctor),
    ):
        retriever.retrieve_with_threshold("first query", "t1")
        retriever.retrieve_with_threshold("second query", "t1")

    assert cross_encoder_ctor.call_count == 1
    assert cross_encoder_ctor.call_args.args[0] == retriever.RERANKER_MODEL_NAME
    assert isinstance(
        cross_encoder_ctor.call_args.kwargs["default_activation_function"], Sigmoid
    )
    print("PASS: reranker model is loaded once as a module-level singleton")


def test_reranker_is_loaded_with_sigmoid_activation_for_0_to_1_scores():
    _reset_singletons()

    cross_encoder_ctor = MagicMock(return_value=_fake_reranker([]))

    with patch.object(retriever, "CrossEncoder", cross_encoder_ctor):
        retriever._get_reranker()

    assert cross_encoder_ctor.call_args.args[0] == retriever.RERANKER_MODEL_NAME
    assert isinstance(
        cross_encoder_ctor.call_args.kwargs["default_activation_function"], Sigmoid
    )
    print(
        "PASS: reranker is constructed with a sigmoid activation so predict() "
        "returns 0-1 normalized scores, not raw logits"
    )


if __name__ == "__main__":
    test_retrieve_with_threshold_stops_at_first_level_that_matches()
    test_retrieve_with_threshold_falls_back_through_levels()
    test_retrieve_with_threshold_no_chunk_clears_03_returns_found_false()
    test_retrieve_with_threshold_caps_at_10_sorted_by_rerank_score_desc()
    test_retrieve_with_threshold_candidate_pool_is_30_with_transcript_filter()
    test_retrieve_with_threshold_missing_transcript_id_raises_value_error()
    test_retrieve_with_threshold_empty_query_returns_found_false_without_calling_azure()
    test_retrieve_with_threshold_no_candidates_returns_found_false()
    test_retrieve_with_threshold_propagates_reranker_failure()
    test_retrieve_with_threshold_loads_reranker_once_as_singleton()
    test_reranker_is_loaded_with_sigmoid_activation_for_0_to_1_scores()
    print("\nAll retrieve_with_threshold tests passed.")
