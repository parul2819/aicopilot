"""
Offline tests for src/embeddings/embedder.py::embed_texts.

Mocks the Azure OpenAI client (src.embeddings.embedder.AzureOpenAI) so no
real endpoint/API key or network call is needed. Also exercises the
retry_with_backoff decorator applied to embed_texts, per the "Embedding
API failure ... retry with exponential backoff" edge case in
specs/embedd-and-vectordb.md.
"""

import os
from unittest.mock import MagicMock, patch

os.environ.setdefault("AZURE_OPENAI_ENDPOINT", "https://fake.openai.azure.com")
os.environ.setdefault("AZURE_OPENAI_API_KEY", "fake-key")
os.environ.setdefault("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "fake-embedding-deployment")

from src.embeddings import embedder


def _fake_response(vectors):
    response = MagicMock()
    response.data = [MagicMock(embedding=v) for v in vectors]
    return response


def test_embed_texts_returns_vectors_in_order():
    embedder._client = None
    fake_client = MagicMock()
    fake_client.embeddings.create.return_value = _fake_response(
        [[0.1, 0.2], [0.3, 0.4]]
    )

    with patch.object(embedder, "AzureOpenAI", return_value=fake_client):
        result = embedder.embed_texts(["hello", "world"])

    assert result == [[0.1, 0.2], [0.3, 0.4]]
    fake_client.embeddings.create.assert_called_once_with(
        model="fake-embedding-deployment", input=["hello", "world"]
    )
    print("PASS: embed_texts returns embeddings in the same order as the input texts")


def test_embed_texts_reuses_cached_client_across_calls():
    embedder._client = None
    fake_client = MagicMock()
    fake_client.embeddings.create.return_value = _fake_response([[0.5]])

    with patch.object(embedder, "AzureOpenAI", return_value=fake_client) as mock_ctor:
        embedder.embed_texts(["a"])
        embedder.embed_texts(["b"])

    assert mock_ctor.call_count == 1
    print("PASS: AzureOpenAI client is constructed once and reused across calls")


def test_embed_texts_retries_on_transient_failure_then_succeeds():
    embedder._client = None
    fake_client = MagicMock()
    call_count = {"n": 0}

    def flaky_create(model, input):
        call_count["n"] += 1
        if call_count["n"] < 2:
            raise RuntimeError("transient failure")
        return _fake_response([[1.0] for _ in input])

    fake_client.embeddings.create.side_effect = flaky_create

    with (
        patch.object(embedder, "AzureOpenAI", return_value=fake_client),
        patch("src.embeddings._retry.time.sleep", return_value=None),
    ):
        result = embedder.embed_texts(["x"])

    assert result == [[1.0]]
    assert call_count["n"] == 2
    print("PASS: embed_texts retries on a transient failure and eventually succeeds")


def test_embed_texts_raises_after_exhausting_retries():
    embedder._client = None
    fake_client = MagicMock()
    fake_client.embeddings.create.side_effect = RuntimeError("persistent failure")

    with (
        patch.object(embedder, "AzureOpenAI", return_value=fake_client),
        patch("src.embeddings._retry.time.sleep", return_value=None),
    ):
        try:
            embedder.embed_texts(["x"])
            raised = False
        except RuntimeError:
            raised = True

    assert raised is True
    assert fake_client.embeddings.create.call_count == 4  # default max_attempts
    print("PASS: embed_texts propagates the exception once retries are exhausted")


if __name__ == "__main__":
    test_embed_texts_returns_vectors_in_order()
    test_embed_texts_reuses_cached_client_across_calls()
    test_embed_texts_retries_on_transient_failure_then_succeeds()
    test_embed_texts_raises_after_exhausting_retries()
    print("\nAll embedder tests passed.")
