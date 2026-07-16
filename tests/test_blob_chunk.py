from src.ingestion.loader import download_transcript
from src.preprocessing.cleaner import chunk_transcript

transcript_id = "sample_transcript_01"
text = download_transcript(transcript_id)
print("downloaded chars:", len(text))

chunks = chunk_transcript(transcript_id, text)
print("total chunks:", len(chunks))
for c in chunks:
    print("---", c.chunk_number, len(c.text))
    print(c.text)
