# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Enterprise AI Delivery Copilot — a RAG-based backend that ingests meeting transcripts, chunks and embeds them, indexes them in Azure AI Search, retrieves relevant context for a query, extracts structured items (e.g. work items) via an LLM, validates them, and pushes them into Azure Boards.

## Commands

Dependency management is via Poetry. `poetry.toml` sets `virtualenvs.in-project = true`, so the venv lives at `.venv/` inside the repo (not in the global Poetry cache) — keep it that way.

```
poetry install                          # install dependencies into .venv
poetry add <package>                    # add a new dependency
poetry run python <path/to/script.py>   # run any script inside the venv
```

There is no test framework wired up yet (no pytest dependency, no lint/format config). `tests/` contains standalone smoke-test scripts (not pytest-discoverable), run directly:

```
PYTHONPATH=. poetry run python tests/test_chunk.py
```

`PYTHONPATH=.` (or the PowerShell equivalent, `$env:PYTHONPATH="."`) is required when invoking a script directly by path — Python adds the *script's* directory to `sys.path`, not the current working directory, so `from src...` imports fail without it.

## Environment

Config is read from a `.env` file (see `.env.example` for the required keys) via `python-dotenv`. Real key names in use — do not rename without updating both `.env` and the code that reads them:

- `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_CHAT_DEPLOYMENT`, `AZURE_OPENAI_EMBEDDING_DEPLOYMENT`
- `AZURE_SEARCH_ENDPOINT`, `AZURE_SEARCH_API_KEY`, `AZURE_SEARCH_INDEX_NAME`
- `AZURE_STORAGE_ACCOUNT_NAME`, `AZURE_STORAGE_ACCOUNT_KEY`, `AZURE_STORAGE_CONTAINER_NAME`
- `AZURE_DEVOPS_ORG`, `AZURE_DEVOPS_PROJECT`, `AZURE_DEVOPS_PAT` (for the Azure Boards integration; not yet consumed by any code)

`src/config/settings.py` is currently an unimplemented placeholder — modules that need Azure credentials today (e.g. `src/ingestion/loader.py`) call `load_dotenv()` and read `os.environ` directly rather than going through it.

## Architecture

The pipeline is organized as one `src/` subpackage per stage, wired in this order:

```
ingestion → preprocessing → embeddings (not yet created) → retrieval → extraction → validation → integration/azure_boards
```

- **`src/ingestion/loader.py`** — `ingest_transcript(text)` assigns a `transcript_id` (uuid4) and persists raw text; `download_transcript(transcript_id)` fetches raw text back out. These two are currently asymmetric: `ingest_transcript` still writes to **local disk** (`data/raw_transcripts/`), while `download_transcript` reads from **Azure Blob Storage**. Migrating the write path to Blob (so both sides use the same storage) is a known open gap, not yet done.
- **`src/preprocessing/cleaner.py`** — `chunk_transcript(transcript_id, text)` splits text with `RecursiveCharacterTextSplitter` (separators `["\n\n", "\n", ". ", " "]`, `chunk_size=500`, `chunk_overlap=50`, set as module constants) and returns `DocumentChunk` objects tagged with `transcript_id` and `chunk_number`.
- **`src/models/schemas.py`** — `DocumentChunk` (a real pydantic `BaseModel`) is the shared contract produced by preprocessing and consumed by embeddings/retrieval. `ExtractedItem` is still a bare stub class, not yet a `BaseModel`.
- **`src/retrieval/`**, **`src/extraction/`**, **`src/validation/`**, **`src/integration/azure_boards/`**, **`src/api/`**, **`src/main.py`** — all still placeholder signatures (`pass` bodies) describing the intended contract via docstrings; no implementation or Azure SDK wiring exists in these yet. There is no `src/embeddings/` package at all yet.

When implementing a stub, match the docstring contract already written in the file (Input/Output/Purpose sections) unless there's a reason to change it — these were written as the intended interface for the next stage to consume.
