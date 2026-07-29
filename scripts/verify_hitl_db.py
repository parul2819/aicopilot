"""Print all entities in the HitlReview Azure Table for manual verification.

Run from repo root (PowerShell):
    $env:PYTHONPATH="."
    poetry run python scripts/verify_hitl_db.py
"""

import os
import sys

from azure.core.credentials import AzureNamedKeyCredential
from azure.data.tables import TableServiceClient
from dotenv import load_dotenv

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")

load_dotenv()

TABLE_NAME = "HitlReview"

credential = AzureNamedKeyCredential(
    os.environ["AZURE_STORAGE_ACCOUNT_NAME"],
    os.environ["AZURE_STORAGE_ACCOUNT_KEY"],
)
service_client = TableServiceClient(
    endpoint=f"https://{os.environ['AZURE_STORAGE_ACCOUNT_NAME']}.table.core.windows.net",
    credential=credential,
)
table_client = service_client.get_table_client(TABLE_NAME)

entities = list(table_client.list_entities())

if not entities:
    print(f"No entities found in {TABLE_NAME}.")
else:
    fields = [
        "PartitionKey", "RowKey", "task", "owner", "status",
        "decided_by", "decided_at", "review_stage", "boards_result",
    ]
    for entity in entities:
        print("-" * 60)
        for key in fields:
            print(f"{key}: {entity.get(key)}")
