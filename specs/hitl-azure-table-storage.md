# Feature: Migrate HITL Review Storage from SQLite to Azure Table Storage

## Goal
`src/hitl/review.py` currently persists review decisions to a local SQLite
file (`data/hitl_review.db`). This means review state lives only on one
machine and won't survive deployment (Azure Container Apps, step 10) or be
visible to other teammates. Migrate to Azure Table Storage, using the same
account and credential pattern already established in
`src/embeddings/status_tracker.py` (`StatusTracker` class) — no new Azure
resource type, just a new table in the existing storage account.

## Scope
Only `src/hitl/review.py`. `push_to_boards` (Boards Agent), `ValidatedItem`/
`ActionItem` schemas, and all HITL function signatures
(`run_initial_review`, `run_pending_review`) stay exactly as they are —
only the storage backend underneath changes.

## Approach
1. **Table**: new table `HitlReview` in the same storage account as
   `EmbeddingStatus` (`AZURE_STORAGE_ACCOUNT_NAME` / `AZURE_STORAGE_ACCOUNT_KEY`).
   Follow `StatusTracker`'s exact client-setup pattern (`AzureNamedKeyCredential`,
   `TableServiceClient`, `create_table` with `ResourceExistsError` fallback
   to `get_table_client`).
2. **Entity keys**:
   - `PartitionKey` = `transcript_id`
   - `RowKey` = a new `uuid.uuid4()` string generated per item at insert
     time (there is no other natural unique key per item)
3. **Entity fields** (flat — Table Storage has no nested objects):
   `task`, `owner` (empty string if `None` — Table Storage entities can't
   store `None` cleanly, so use `""` and treat empty string as `None` on
   read-back), `priority`, `type`, `source_snippet`, `flags` (JSON-encoded
   string, same as SQLite version), `confidence`, `status`, `decided_by`
   (empty string if not yet decided), `decided_at` (empty string if not
   yet decided), `review_stage`, `boards_result` (JSON-encoded string,
   empty string if `None`).
4. **`run_initial_review`**: same logic/flow as today (display item, ask
   y/n, push+insert as `approved` or insert as `pending`) — only the
   insert call changes from a SQLite `INSERT` to `upsert_entity`.
5. **`run_pending_review`**: today's `SELECT * WHERE status = 'pending'`
   becomes `table_client.query_entities(query_filter="status eq 'pending'")`.
   This is a full-table scan under the hood (Table Storage doesn't index
   non-key properties) — acceptable at this project's scale; do not add
   a secondary partition/index for this now.
   Update: `update_entity` with `mode=UpdateMode.MERGE` on the matching
   `PartitionKey`/`RowKey`, same fields SQLite's `UPDATE` touched
   (`status`, `decided_by`, `decided_at`, `review_stage`, `boards_result`).
6. **Remove**: `sqlite3` import, `DB_PATH`, `_SCHEMA`, `_get_connection`,
   and all raw SQL. Delete `data/hitl_review.db` if it exists (it's now
   dead data — do not attempt to migrate its rows, this project has no
   real review history yet worth preserving).
7. **`_row_to_validated_item`**: adapt to read from a Table Storage entity
   dict instead of a `sqlite3.Row` — same field mapping, just a different
   input shape. Treat `""` as `None` for `owner`.

## Edge Cases
- `owner=None` on insert → stored as `""`, read back as `None` (not the
  literal string `"None"` or `""`).
- Table write/query failure (auth, network) → propagate as-is, same
  convention as `StatusTracker.mark_batch_done`'s documented behavior —
  don't catch and swallow.
- Empty `items` list to `run_initial_review` → same as today, print
  "No items to review." and return without touching the table.
- No pending rows for `run_pending_review` → same as today, print
  "No pending items to review." and return.

## Success Criteria
- `run_initial_review` with one approved + one deferred item creates two
  entities in `HitlReview`, correct `PartitionKey`/`status`/`boards_result`.
- `run_pending_review` finds and correctly updates a previously-deferred
  entity to `approved` or `rejected`.
- No `data/hitl_review.db` file is created by a fresh run.
- `_confirm_and_push` remains the only code path that calls
  `push_to_boards` — this invariant must not be broken by the migration.

## Explicitly Out of Scope
- Migrating any existing rows from the old SQLite file.
- Any UI/API for querying `HitlReview` — this spec only changes the
  storage backend behind the existing function signatures.
