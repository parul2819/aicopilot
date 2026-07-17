"""Embeddings module: generates vector embeddings and indexes them into Azure AI Search."""

from src.embeddings.pipeline import embed_and_index_transcript

__all__ = ["embed_and_index_transcript"]
