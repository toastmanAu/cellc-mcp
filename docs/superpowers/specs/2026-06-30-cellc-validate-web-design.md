# cellc validate — local web inspector

**Date:** 2026-06-30
**Status:** Approved design, pre-implementation
**Repo:** `~/cellc-mcp` (branch `feat/validate-web`)
**Consumed by:** Phill, via a local-launchpad bookmark to `http://127.0.0.1:8765`.

## Purpose

Provide a browser page — reachable from the local launchpad — that lets Phill
upload a `.cell` contract and validate it, without dropping into the MCP/agent
loop or a terminal. "Validate" means running the real `cellc` compiler and
showing the result: diagnostics, and for a passing contract, its metadata and
verifier constraints.

A browser cannot execute the native `cellc` Rust binary, so the page is backed by
a tiny **always-on local HTTP service** that runs `cellc` on the machine and
returns structured JSON. The service is a thin web adapter over code that already
exists and is already tested:

- `runner.py` — `run_check`, `run_inspect`, `run_explain` (shell out to `cellc`)
- `format.py` — `summarize_check`, `summarize_metadata`, `summarize_constraints`,
  `tool_error`

The web validator and the MCP agent loop therefore call the **same** validation
core and can never disagree on what "valid" means.

## Scope (YAGNI)

In scope:
- One always-on service on `127.0.0.1:8765`, started via a `cellc-validate`
  console script.
- One static page: upload/drag-drop a `.cell`, edit it inline, validate.
- A "Full Inspector": **Diagnostics** (default), **Metadata**, **Constraints**
  tabs, plus inline per-error `explain`.

Out of scope (deferred):
- Auth / non-localhost binding.
- Syntax highlighting / a real code editor (plain monospace textarea only).
- Multi-file packages (single `main.cell`, as the runner already assumes).
- Persistence, history, or saved sessions.
- Loading bundled examples into the page (could be a later add).

## Architecture

Three layers; only the top one is new. The bottom two are reused unchanged.

```
Browser  —  src/cellc_mcp/static/index.html  (HTML + CSS + vanilla JS, no build)
   │  fetch() JSON over http://127.0.0.1:8765
   ▼
src/cellc_mcp/web.py   (stdlib http.server, binds 127.0.0.1:8765)   ← NEW
   │  calls
   ▼
runner.py  +  format.py   (EXISTING, tested)
   │  subprocess
   ▼
cellc binary
```

**Why stdlib `http.server` (not Flask/FastAPI):** the project deliberately has a
single runtime dependency (`mcp`). Four endpoints do not justify a framework or
new deps. `http.server` keeps the footprint at zero new dependencies.

### `src/cellc_mcp/web.py` (new)

- A `BaseHTTPRequestHandler` subclass dispatching on `(method, path)`.
- A `serve(host: str = "127.0.0.1", port: int = 8765) -> None` entry point and a
  `main()` wired to the `cellc-validate` console script. `main()` may read
  `CELLC_VALIDATE_HOST` / `CELLC_VALIDATE_PORT` env overrides (default
  `127.0.0.1` / `8765`); it MUST refuse to bind anything other than a loopback
  host (reject non-`127.0.0.1`/`localhost`) since it runs the compiler on input.
- Routes:
  - `GET  /`                       → serve `static/index.html` (`text/html`)
  - `POST /api/check`       `{source}` → `summarize_check(run_check(source=source), full=True)`
  - `POST /api/metadata`    `{source}` → `summarize_metadata(run_inspect("metadata", source=source), full=True)`
  - `POST /api/constraints` `{source}` → `summarize_constraints(run_inspect("constraints", source=source), full=True)`
  - `GET  /api/explain?code=E####`     → `{ "data": run_explain(code).data }`
- All `/api/*` responses are JSON. The handler catches `CellcError`
  (`CellcNotFound` / `CellcTimeout`) and returns a JSON body shaped like
  `tool_error` (`ok: false`, `tool_error: true`, plus a `message`) with HTTP 200,
  so the page renders a friendly banner rather than a 500.
- Request validation: non-JSON body, missing `source`, or missing `code` →
  HTTP 400 with `{ "error": "<reason>" }`. Unknown path → 404.

### `src/cellc_mcp/static/index.html` (new)

Self-contained — inline `<style>` and `<script>`, no external assets, no build
step. Sections:

- **Source panel:** a file input + drag-drop target over an editable monospace
  `<textarea>`. Dropping or selecting a file reads it client-side (`FileReader`) and fills
  the textarea. The textarea is the single source of truth thereafter.
- **Validate button:** posts the current textarea contents to `/api/check`.
- **Result banner:** green "✓ valid" or red "✗ N error(s), M warning(s)" derived
  from the `/api/check` response (`ok`, `error_count`, `warning_count`), or a
  neutral banner for `tool_error` (e.g. "cellc not found — set `CELLC_BIN`").
- **Tabs:** Diagnostics (default) · Metadata · Constraints.
  - **Diagnostics:** one row per diagnostic —
    `severity · CODE · line:column · message`. Clicking `CODE` toggles an inline
    panel that lazy-fetches `/api/explain?code=CODE` (cached per code).
  - **Metadata / Constraints:** fetched on first open for the *current* source;
    rendered as readable key/value + lists from the `full` summary JSON. Cache is
    invalidated whenever the source text changes.

## Data flow

1. Upload/drop → `FileReader` → textarea (client-side only; no upload endpoint).
2. **Validate** → `POST /api/check` → banner + Diagnostics tab populated.
3. Switching to Metadata/Constraints → if cache miss for current source, fetch
   the corresponding endpoint; else use cache.
4. Editing the textarea clears the Metadata/Constraints cache (and visually marks
   results stale until re-validated).
5. Clicking an error code → `GET /api/explain?code=` (cached per code, source-
   independent since explanations are static).

## Error handling

| Condition                        | Server                          | Page                                              |
|----------------------------------|---------------------------------|---------------------------------------------------|
| `cellc` missing (`CellcNotFound`)| JSON `tool_error` + 200         | Banner: "cellc not found — set `CELLC_BIN`"        |
| `cellc` timeout (`CellcTimeout`) | JSON `tool_error` + 200         | Banner: "cellc timed out"                          |
| Non-JSON / missing `source`      | `{error}` + 400                 | Banner: "bad request"                              |
| Missing `code` on explain        | `{error}` + 400                 | Inline: "no explanation"                           |
| Unknown path                     | 404                             | n/a                                                |
| Non-loopback bind requested      | refuse at startup, exit nonzero | n/a (never starts)                                 |

The server binds `127.0.0.1` only and never `0.0.0.0`: it executes the compiler
on arbitrary input, so it must stay off the network.

## Testing

`tests/test_web.py`, offline (NOT marked `needs_cellc`), using a fake runner /
monkeypatched `runner` functions so no real `cellc` is required — matching the
existing offline/integration split:

- `GET /` returns 200 and HTML containing the page title.
- `POST /api/check` with valid `{source}` → 200 and the `summarize_check` shape
  (fake runner returns a canned `CellcResult`).
- `POST /api/check` with a non-JSON body or missing `source` → 400.
- `GET /api/explain` without `code` → 400; with `code` → 200 + `data`.
- `CellcNotFound` raised by the fake runner → 200 with `tool_error: true`.
- Unknown path → 404.
- `serve()`/`main()` rejects a non-loopback host.

The handler should accept an injectable dispatch target (e.g. a module-level
reference to the runner/format functions, or a small `Validator` seam) so tests
exercise routing without a subprocess. Manual smoke (`cellc-validate`, open the
page, validate a known-good and known-bad `.cell`) is a separate by-hand step.

## Files touched

- `src/cellc_mcp/web.py` — new (server + routing + `serve`/`main`).
- `src/cellc_mcp/static/index.html` — new (single-file UI).
- `pyproject.toml` — add `cellc-validate = "cellc_mcp.web:main"` under
  `[project.scripts]`; ensure the `static/` dir ships as package data.
- `tests/test_web.py` — new (offline route tests).
- `README.md` — add a short "Web validator" section
  (`cellc-validate` → open `http://127.0.0.1:8765`).
