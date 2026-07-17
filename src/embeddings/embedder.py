"""Embeddings module: generates vector embeddings for chunk text via Azure OpenAI."""

import os

from dotenv import load_dotenv
from openai import AzureOpenAI

from src.embeddings._retry import retry_with_backoff

load_dotenv()

AZURE_OPENAI_API_VERSION = os.environ.get("AZURE_OPENAI_API_VERSION", "2024-06-01")

_client: AzureOpenAI | None = None


def _get_client() -> AzureOpenAI:
    global _client
    if _client is None:
        _client = AzureOpenAI(
            azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
            api_key=os.environ["AZURE_OPENAI_API_KEY"],
            api_version=AZURE_OPENAI_API_VERSION,
        )
    return _client


@retry_with_backoff()
def embed_texts(texts: list[str]) -> list[list[float]]:
    """
    Generate vector embeddings for a batch of chunk texts.

    Input:
        texts (list[str]): Non-empty chunk texts to embed, in order.

    Output:
        list[list[float]]: One embedding vector per input text, same order.

    Purpose:
        Wraps the Azure OpenAI embeddings API call for a single batch,
        so the pipeline can retry a whole batch on transient failures
        without re-embedding batches that already succeeded.

    Raises:
        Exception: Propagated (after internal retries are exhausted) from
            the underlying Azure OpenAI client on persistent failures.
    """
    client = _get_client()
    response = client.embeddings.create(
        model=os.environ["AZURE_OPENAI_EMBEDDING_DEPLOYMENT"],
        input=texts,
    )
    return [item.embedding for item in response.data]
