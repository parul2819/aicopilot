"""Status tracker: Azure Table Storage checkpoint recording which embedding batches are done."""

import json
import os
from datetime import datetime, timezone

from azure.core.credentials import AzureNamedKeyCredential
from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError
from azure.data.tables import TableServiceClient, UpdateMode
from dotenv import load_dotenv

load_dotenv()

STATUS_TABLE_NAME = "EmbeddingStatus"


class StatusTracker:
    """
    Azure Table Storage-backed checkpoint store for the embed-and-index pipeline.

    Purpose:
        Records which (transcript_id, batch_index) batches have already
        been embedded and upserted, so a retried/resumed run can skip
        batches that already succeeded instead of re-doing the whole job.
        This is an optimization on top of the idempotent upsert key
        (see vector_store.make_chunk_id) — correctness of the index does
        not depend on this table, only how much work a retry has to redo.

        Uses the same Azure Storage account as ingestion's Blob storage
        (AZURE_STORAGE_ACCOUNT_NAME / AZURE_STORAGE_ACCOUNT_KEY), so
        checkpoint state lives in Azure rather than on the local machine.
    """

    def __init__(self, table_name: str = STATUS_TABLE_NAME):
        credential = AzureNamedKeyCredential(
            os.environ["AZURE_STORAGE_ACCOUNT_NAME"],
            os.environ["AZURE_STORAGE_ACCOUNT_KEY"],
        )
        service_client = TableServiceClient(
            endpoint=f"https://{os.environ['AZURE_STORAGE_ACCOUNT_NAME']}.table.core.windows.net",
            credential=credential,
        )
        try:
            self._table_client = service_client.create_table(table_name)
        except ResourceExistsError:
            self._table_client = service_client.get_table_client(table_name)

    def is_batch_done(self, transcript_id: str, batch_index: int) -> bool:
        """
        Input:
            transcript_id (str): Transcript the batch belongs to.
            batch_index (int): Position of the batch within that transcript's run.

        Output:
            bool: True if this batch was already marked done in a prior run.
        """
        try:
            self._table_client.get_entity(
                partition_key=transcript_id, row_key=str(batch_index)
            )
            return True
        except ResourceNotFoundError:
            return False

    def mark_batch_done(
        self, transcript_id: str, batch_index: int, chunk_numbers: list[int]
    ) -> None:
        """
        Record a batch as successfully embedded and upserted.

        Input:
            transcript_id (str): Transcript the batch belongs to.
            batch_index (int): Position of the batch within that transcript's run.
            chunk_numbers (list[int]): chunk_number of every chunk in the batch.

        Output:
            None.

        Raises:
            azure.core.exceptions.HttpResponseError: On a table write failure.
                The caller must not treat that as the batch having failed
                (the upsert already succeeded) but must log it, since
                resumability for this batch is lost until re-run picks it
                up again idempotently.
        """
        entity = {
            "PartitionKey": transcript_id,
            "RowKey": str(batch_index),
            "chunk_numbers": json.dumps(chunk_numbers),
            "embedded_at": datetime.now(timezone.utc).isoformat(),
        }
        self._table_client.upsert_entity(entity, mode=UpdateMode.REPLACE)

    def close(self) -> None:
        self._table_client.close()
