# Feature: History Page in UI (consumes GET /items)

## Goal
Add a third UI page, "History", that shows all items (any status) with
filter controls for status and transcript_id, consuming the existing
GET /items endpoint.

## Scope
New file: static/history.html. No changes to index.html, pending.html,
app.js's existing functions, or any backend endpoint — this only adds a
new page that uses the already-existing apiGet helper from app.js.

## Approach

### static/history.html
- Same header/nav structure as index.html and pending.html (add a
  "History" link to the nav in all three files, so navigation stays
  consistent across pages).
- Filter controls at the top:
  - A dropdown for status: options "All", "Pending", "Approved",
    "Rejected" (default "All" — sends no status param when "All" is
    selected).
  - A text input for transcript_id (optional — empty means no filter).
  - An "Apply Filters" button.
- Below the filters, a list/table of items (reuse the same card-style
  rendering pattern already used in pending.html for visual consistency
  — task, owner, priority, type — plus, since this page shows all
  statuses, also display each item's status and decided_by/decided_at
  if present).
- No Approve/Reject buttons on this page — History is read-only (that
  action belongs to the Pending page only; don't duplicate it here).
- Build the query string from whichever filters are set (status if not
  "All", transcript_id if non-empty) and call
  `apiGet(`/items${queryString}`)`.
- An empty state ("No items match these filters.") when the result is
  empty.
- Loading and error states matching the existing pattern in
  pending.html (a message div, error text shown via the same
  `message`/`error` CSS classes already defined in style.css).

## Success Criteria
- Navigating to /static/history.html shows all items across all
  statuses by default (no filters applied).
- Selecting a status filter and clicking Apply shows only matching items.
- Entering a transcript_id and clicking Apply shows only that
  transcript's items (combinable with the status filter).
- The nav links (Home / Pending Items / History) are present and
  consistent across all three HTML pages.

## Explicitly Out of Scope
- Any backend changes — GET /items already exists and is unchanged.
- Approve/Reject actions on this page.
- Pagination — matches GET /items' own out-of-scope note.
