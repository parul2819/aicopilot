"""FastAPI route definitions.

Exposes the existing pipeline (run_end_to_end) and HITL review
(insert_items_for_review, decide_item) as HTTP endpoints. See
specs/api-layer.md for the full design.
"""

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from src.hitl.review import _get_table_client, decide_item, insert_items_for_review
from src.pipeline import run_end_to_end


class TranscriptRequest(BaseModel):
    text: str


class ReviewDecisionRequest(BaseModel):
    reviewer: str


def create_app():
    """
    Create and configure the FastAPI application instance.

    Input:
        None.

    Output:
        A configured FastAPI application object with routes registered.

    Purpose:
        Entry point for building the HTTP API layer that exposes the
        copilot's functionality (ingestion, retrieval, extraction, etc.)
        to external clients.
    """
    app = FastAPI(title="Enterprise AI Delivery Copilot")

    @app.post("/transcripts")
    def create_transcript(request: TranscriptRequest):
        try:
            result = run_end_to_end(request.text)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception as exc:
            print(f"Failed to process transcript: {exc}")
            raise HTTPException(status_code=500, detail="Failed to process transcript.")

        transcript_id = result["transcript_id"]
        items = insert_items_for_review(result["validated_items"], transcript_id)
        return {"transcript_id": transcript_id, "items": items}

    @app.get("/transcripts/{transcript_id}/items")
    def get_transcript_items(transcript_id: str):
        try:
            table_client = _get_table_client()
            entities = table_client.query_entities(
                query_filter="PartitionKey eq @transcript_id and status eq 'pending'",
                parameters={"transcript_id": transcript_id},
            )
            return list(entities)
        except Exception as exc:
            print(f"Failed to fetch items for transcript {transcript_id!r}: {exc}")
            raise HTTPException(status_code=500, detail="Failed to fetch items.")

    @app.post("/items/{partition_key}/{row_key}/approve")
    def approve_item(partition_key: str, row_key: str, request: ReviewDecisionRequest):
        return _decide(partition_key, row_key, "approve", request.reviewer)

    @app.post("/items/{partition_key}/{row_key}/reject")
    def reject_item(partition_key: str, row_key: str, request: ReviewDecisionRequest):
        return _decide(partition_key, row_key, "reject", request.reviewer)

    def _decide(partition_key: str, row_key: str, decision: str, reviewer: str):
        try:
            return decide_item(partition_key, row_key, decision, reviewer)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception as exc:
            print(f"Failed to {decision} item {partition_key}/{row_key}: {exc}")
            raise HTTPException(status_code=500, detail=f"Failed to {decision} item.")

    @app.get("/items/pending")
    def get_pending_items():
        try:
            table_client = _get_table_client()
            entities = table_client.query_entities(query_filter="status eq 'pending'")
            return list(entities)
        except Exception as exc:
            print(f"Failed to fetch pending items: {exc}")
            raise HTTPException(status_code=500, detail="Failed to fetch pending items.")

    return app
