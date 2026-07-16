import os

from azure.storage.blob import BlobServiceClient
from dotenv import load_dotenv

load_dotenv()

blob_service = BlobServiceClient(
    account_url=f"https://{os.environ['AZURE_STORAGE_ACCOUNT_NAME']}.blob.core.windows.net",
    credential=os.environ["AZURE_STORAGE_ACCOUNT_KEY"],
)
container_client = blob_service.get_container_client(
    os.environ["AZURE_STORAGE_CONTAINER_NAME"]
)

blobs = list(container_client.list_blobs())
print("blob count:", len(blobs))
for b in blobs:
    print("-", b.name)
