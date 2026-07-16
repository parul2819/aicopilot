from src.preprocessing.cleaner import chunk_transcript

text = open("sample_transcript_01.txt", encoding="utf-8").read()
chunks = chunk_transcript("test-id", text)

print("total chunks:", len(chunks))
for c in chunks:
    print("---", c.chunk_number, len(c.text))
    print(c.text)
