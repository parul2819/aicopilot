# Feature: Simple Web UI (2 pages) for Transcript Upload and HITL Review

## Goal
A minimal, no-build-step web UI (plain HTML/CSS/JS) that lets a non-technical
user do the full flow without touching Swagger/curl: submit a transcript,
see pending items, and approve/reject each one.

## Scope
New static files served by the existing FastAPI app. No changes to any
existing endpoint logic (POST /transcripts, GET /items/pending,
POST /items/{pk}/{rk}/approve, POST /items/{pk}/{rk}/reject) — the UI is
purely a client of these, calling them exactly as they exist today.

## Approach

### Files
Create a new folder `static/` at the repo root:
- `static/index.html` — Home page
- `static/pending.html` — Pending Items page
- `static/style.css` — shared, simple, clean styling (no framework needed)
- `static/app.js` — shared JS: a configurable `API_BASE_URL` constant at
  the top of the file (default `""`, meaning same-origin — works whether
  the UI is served by this same FastAPI app or opened separately pointing
  at a deployed URL by changing this one constant), plus fetch-wrapper
  helper functions used by both pages.

### Wire static files into FastAPI (src/api/routes.py)
Mount `static/` as a static file directory in `create_app()` (FastAPI's
`StaticFiles`), so the UI is reachable at `/static/index.html` and
`/static/pending.html` once the app is running — no separate server needed.
Do not change any existing route definitions.

### Page 1: index.html (Home)
- A `<textarea>` for pasting transcript text, and a "Submit" button.
- On submit: POST to `/transcripts` with `{"text": <textarea value>}`.
  While the request is in flight, disable the button and show a loading
  message (this call can take a while — it runs the full pipeline).
- On success: show a confirmation message with the number of items
  extracted (`response.items.length`) and a link/button "View Pending
  Items" → navigates to `pending.html`.
- On error: show the error message returned by the API (`detail` field)
  in a visible, non-alarming way (e.g. a red text block, not a raw
  browser alert()).

### Page 2: pending.html (Pending Items)
- On page load, GET `/items/pending` and render each item as a card/row
  showing: task, owner (or "Unassigned" if empty), priority, type.
- Each item has two buttons: "Approve" and "Reject".
- Approve → prompt the user once for a reviewer name (a simple
  `prompt()` is fine for this — this project's existing CLI flow already
  asks for reviewer name once per session, so a lightweight prompt here
  is consistent), then POST to `/items/{partition_key}/{row_key}/approve`
  with `{"reviewer": <name>}`. On success, remove that item's card from
  the page (it's no longer pending) and show a brief success note. On
  failure, show the error but do NOT remove the card (it's still
  pending — matches actual backend state).
- Reject → same reviewer-name prompt, POST to
  `/items/{partition_key}/{row_key}/reject`, same success/failure
  handling.
- An empty state ("No pending items right now.") when the list is empty.
- A "Refresh" button to re-fetch the list without reloading the page.

### Styling
Clean and simple — readable font, adequate spacing, a card-based layout
for pending items, a clear visual distinction between Approve (green-ish)
and Reject (red-ish) buttons. No need for a CSS framework; plain CSS is
fine given the small scope.

## Success Criteria
- Starting the app (`poetry run python src/main.py`) and opening
  `http://localhost:8000/static/index.html` shows the Home page.
- Submitting a transcript text successfully extracts items and offers
  navigation to the Pending Items page.
- The Pending Items page correctly lists items from `GET /items/pending`,
  and clicking Approve/Reject correctly calls the corresponding endpoint
  and updates the visible list.
- Works against the already-deployed testing/staging Container Apps too,
  by changing only the `API_BASE_URL` constant in app.js (manual config
  change, not a build step).

## Explicitly Out of Scope
- File upload (transcript-from-file) — separate future feature, this UI
  only supports pasting text, matching POST /transcripts' current text-
  only contract.
- Any authentication/login on the UI itself.
- Any styling framework, build tooling (webpack/vite/npm), or React —
  plain HTML/CSS/JS only, per this feature's "simple, no-build-step" goal.
- Viewing approved/rejected history — only the pending queue, matching
  GET /items/pending's current scope.
