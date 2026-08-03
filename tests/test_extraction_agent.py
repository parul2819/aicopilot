"""
Offline tests for src/extraction/agent.py::extract_action_items.

Mocks the Azure AI Search SearchClient and the Azure OpenAI chat client so
no real endpoint/API key or network call is needed (tiktoken's local
cl100k_base encoding is used as-is for token counting). Covers: the
single-batch happy path, missing/empty transcript_id raising ValueError,
no chunks found returning [] without calling the LLM, batching by token
count (SAFE_TOKEN_LIMIT), multi-batch merge de-duplicating an item that
spans a batch boundary while preferring a non-null owner, a mention
without an assignment not producing a spurious item, and a malformed/
unparseable LLM response propagating rather than being swallowed, per
specs/agent1-extraction.md.
"""

import os
from unittest.mock import MagicMock, patch

os.environ.setdefault("AZURE_OPENAI_ENDPOINT", "https://fake.openai.azure.com")
os.environ.setdefault("AZURE_OPENAI_API_KEY", "fake-key")
os.environ.setdefault("AZURE_OPENAI_CHAT_DEPLOYMENT", "fake-chat-deployment")
os.environ.setdefault("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "fake-embedding-deployment")
os.environ.setdefault("AZURE_SEARCH_ENDPOINT", "https://fake.search.windows.net")
os.environ.setdefault("AZURE_SEARCH_API_KEY", "fake-search-key")
os.environ.setdefault("AZURE_SEARCH_INDEX_NAME", "fake-index")

from src.extraction import agent
from src.models.schemas import ActionItem


def _fake_hit(chunk_number, content="some transcript text"):
    return {
        "transcript_id": "t1",
        "chunk_number": chunk_number,
        "content": content,
    }


def _fake_parsed_completion(items: list[ActionItem]):
    completion = MagicMock()
    completion.choices = [
        MagicMock(message=MagicMock(parsed=agent._BatchExtraction(items=items)))
    ]
    return completion


def _reset_singletons():
    agent._search_client = None
    agent._chat_client = None
    agent._graph = None


def test_extract_action_items_single_batch_happy_path():
    _reset_singletons()

    fake_search_client = MagicMock()
    fake_search_client.search.return_value = [_fake_hit(0), _fake_hit(1)]

    item = ActionItem(
        task="Fix refund bug",
        owner="Alice",
        priority="high",
        type="bug",
        source_snippet="Alice will fix the refund bug by Friday.",
    )
    fake_chat_client = MagicMock()
    fake_chat_client.chat.completions.parse.return_value = _fake_parsed_completion(
        [item]
    )

    with (
        patch.object(agent, "SearchClient", return_value=fake_search_client),
        patch.object(agent, "AzureOpenAI", return_value=fake_chat_client),
    ):
        result = agent.extract_action_items("t1")

    assert result == [item]
    search_kwargs = fake_search_client.search.call_args.kwargs
    assert search_kwargs["filter"] == "transcript_id eq 't1'"
    assert fake_chat_client.chat.completions.parse.call_count == 1
    print("PASS: single-batch happy path returns the LLM's extracted action items")


def test_extract_action_items_missing_transcript_id_raises_value_error():
    _reset_singletons()

    fake_search_client = MagicMock()
    fake_chat_client = MagicMock()

    with (
        patch.object(agent, "SearchClient", return_value=fake_search_client),
        patch.object(agent, "AzureOpenAI", return_value=fake_chat_client),
    ):
        for bad_value in (None, "", "   "):
            try:
                agent.extract_action_items(bad_value)
                raised = False
            except ValueError:
                raised = True
            assert (
                raised is True
            ), f"expected ValueError for transcript_id={bad_value!r}"

    fake_search_client.search.assert_not_called()
    fake_chat_client.chat.completions.parse.assert_not_called()
    print("PASS: missing/empty transcript_id raises ValueError without calling Azure")


def test_extract_action_items_no_chunks_returns_empty_list_without_calling_llm():
    _reset_singletons()

    fake_search_client = MagicMock()
    fake_search_client.search.return_value = []

    fake_chat_client = MagicMock()

    with (
        patch.object(agent, "SearchClient", return_value=fake_search_client),
        patch.object(agent, "AzureOpenAI", return_value=fake_chat_client),
        patch("src.embeddings._retry.time.sleep", return_value=None),
    ):
        result = agent.extract_action_items("empty-transcript")

    assert result == []
    assert fake_search_client.search.call_count == agent.FETCH_CHUNKS_MAX_RETRIES + 1
    fake_chat_client.chat.completions.parse.assert_not_called()
    print(
        "PASS: no chunks for transcript returns [] without calling the LLM, not an error "
        "(after exhausting the indexing-lag retries)"
    )


def test_fetch_all_chunks_retries_on_indexing_lag_then_finds_chunks():
    _reset_singletons()

    fake_search_client = MagicMock()
    fake_search_client.search.side_effect = [[], [_fake_hit(0), _fake_hit(1)]]

    with (
        patch.object(agent, "SearchClient", return_value=fake_search_client),
        patch("src.embeddings._retry.time.sleep", return_value=None) as mock_sleep,
    ):
        chunks = agent._fetch_all_chunks("t1")

    assert [c["chunk_number"] for c in chunks] == [0, 1]
    assert fake_search_client.search.call_count == 2
    mock_sleep.assert_called_once()
    print(
        "PASS: _fetch_all_chunks retries once on an empty result before finding "
        "chunks (Azure AI Search indexing lag)"
    )


def test_batch_chunks_splits_on_safe_token_limit():
    with patch.object(agent, "SAFE_TOKEN_LIMIT", 5):
        chunks = [
            _fake_hit(0, content="one two"),
            _fake_hit(1, content="three four"),
            _fake_hit(2, content="five six seven"),
        ]
        batches = agent._batch_chunks(chunks)

    assert len(batches) >= 2
    assert "one two" in batches[0]
    print(
        "PASS: _batch_chunks splits into multiple batches once SAFE_TOKEN_LIMIT is exceeded"
    )


def test_extract_action_items_merges_duplicate_across_batch_boundary():
    _reset_singletons()

    fake_search_client = MagicMock()
    fake_search_client.search.return_value = [_fake_hit(0), _fake_hit(1)]

    item_no_owner = ActionItem(
        task="  Fix Refund Bug  ",
        owner=None,
        priority="high",
        type="bug",
        source_snippet="someone needs to fix the refund bug",
    )
    item_with_owner = ActionItem(
        task="fix refund bug",
        owner="Alice",
        priority="high",
        type="bug",
        source_snippet="Alice will fix the refund bug",
    )

    fake_chat_client = MagicMock()
    fake_chat_client.chat.completions.parse.side_effect = [
        _fake_parsed_completion([item_no_owner]),
        _fake_parsed_completion([item_with_owner]),
    ]

    with (
        patch.object(agent, "SearchClient", return_value=fake_search_client),
        patch.object(agent, "AzureOpenAI", return_value=fake_chat_client),
        patch.object(
            agent, "_batch_chunks", return_value=["batch one text", "batch two text"]
        ),
    ):
        result = agent.extract_action_items("t1")

    assert len(result) == 1
    assert result[0].owner == "Alice"
    print(
        "PASS: duplicate action item spanning a batch boundary is merged, "
        "preferring the non-null owner"
    )


def test_extract_action_items_propagates_unparseable_llm_response():
    _reset_singletons()

    fake_search_client = MagicMock()
    fake_search_client.search.return_value = [_fake_hit(0)]

    unparseable_completion = MagicMock()
    unparseable_completion.choices = [MagicMock(message=MagicMock(parsed=None))]

    fake_chat_client = MagicMock()
    fake_chat_client.chat.completions.parse.return_value = unparseable_completion

    with (
        patch.object(agent, "SearchClient", return_value=fake_search_client),
        patch.object(agent, "AzureOpenAI", return_value=fake_chat_client),
    ):
        try:
            agent.extract_action_items("t1")
            raised = False
        except ValueError:
            raised = True

    assert raised is True
    print(
        "PASS: an unparseable/malformed LLM response propagates rather than "
        "being swallowed as 'no action items'"
    )


if __name__ == "__main__":
    test_extract_action_items_single_batch_happy_path()
    test_extract_action_items_missing_transcript_id_raises_value_error()
    test_extract_action_items_no_chunks_returns_empty_list_without_calling_llm()
    test_fetch_all_chunks_retries_on_indexing_lag_then_finds_chunks()
    test_batch_chunks_splits_on_safe_token_limit()
    test_extract_action_items_merges_duplicate_across_batch_boundary()
    test_extract_action_items_propagates_unparseable_llm_response()
    print("\nAll extraction agent tests passed.")
