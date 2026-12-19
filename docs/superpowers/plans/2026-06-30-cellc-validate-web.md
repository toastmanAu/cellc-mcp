# cellc validate web inspector — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local, always-on web page (`http://127.0.0.1:8765`) that uploads/edits a `.cell` contract and validates it via the real `cellc` compiler, showing diagnostics, metadata, and constraints.

**Architecture:** A thin stdlib `http.server` (`web.py`) exposes four JSON routes that delegate to the *existing, tested* `runner.py` + `format.py`. A single self-contained `static/index.html` (vanilla JS, no build) is the UI. A `cellc-validate` console script starts the server.

**Tech Stack:** Python 3.10+ stdlib only (`http.server`, `json`, `urllib.parse`, `pathlib`); HTML/CSS/vanilla JS. No new dependencies.

## Global Constraints

- No new runtime dependencies — stdlib only (project keeps its single dep `mcp`).
- Server binds loopback only; `serve()` MUST reject any host not in `{"127.0.0.1", "localhost", "::1"}`.
- Default host/port `127.0.0.1` / `8765`; overridable via `CELLC_VALIDATE_HOST` / `CELLC_VALIDATE_PORT`.
- Reuse `runner.run_check` / `run_inspect` / `run_explain` and `format.summarize_*` / `tool_error` — do not reimplement validation or diagnostic shaping.
- `target_profile="ckb"` for all check/inspect calls (matches the MCP server default).
- Tests are offline (NOT marked `needs_cellc`): monkeypatch the `runner` functions imported into `web`.
- Python style: `from __future__ import annotations`, type annotations on signatures, PEP 8.

---

### Task 1: Validation glue functions

Thin wrappers that turn a source string into a result dict, mirroring `server.py`'s `_run_or_error` pattern but calling `format.summarize_*(full=True)`.

**Files:**
- Create: `src/cellc_mcp/web.py`
- Test: `tests/test_web.py`

**Interfaces:**
- Consumes: `runner.run_check`, `runner.run_inspect`, `runner.run_explain`, `runner.CellcError`, `runner.CellcResult`; `format.summarize_check/summarize_metadata/summarize_constraints/tool_error`.
- Produces:
  - `validate_check(source: str) -> dict`
  - `validate_metadata(source: str) -> dict`
  - `validate_constraints(source: str) -> dict`
  - `explain(code: str) -> dict`  (success → `{"data": <explain payload>}`)
  - `_run_or_error(fn, *args, **kwargs) -> CellcResult | dict`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_web.py
import json
from unittest import mock

from cellc_mcp import web
from cellc_mcp.runner import CellcResult, CellcNotFound


def _check_failed() -> CellcResult:
    return CellcResult(
        exit_code=1, stdout="", stderr="",
        data={
            "status": "failed", "error_count": 1, "warning_count": 0,
            "diagnostics": [{"message": "boom", "severity": "error", "code": "E1",
                             "span": {"line": 3, "column": 2}}],
        },
    )


def test_validate_check_summarizes_full():
    with mock.patch.object(web, "run_check", return_value=_check_failed()) as run:
        out = web.validate_check("module x")
    run.assert_called_once_with(source="module x", target_profile="ckb")
    assert out["ok"] is False
    assert out["diagnostics"][0]["code"] == "E1"
    assert out["diagnostics"][0]["line"] == 3


def test_validate_metadata_calls_run_inspect():
    fake = CellcResult(exit_code=0, stdout="", stderr="", data={"compiler_version": "0.20.0"})
    with mock.patch.object(web, "run_inspect", return_value=fake) as run:
        out = web.validate_metadata("module x")
    run.assert_called_once_with("metadata", source="module x", target_profile="ckb")
    assert out["compiler_version"] == "0.20.0"


def test_validate_constraints_calls_run_inspect():
    fake = CellcResult(exit_code=0, stdout="", stderr="", data={"obligations": []})
    with mock.patch.object(web, "run_inspect", return_value=fake) as run:
        out = web.validate_constraints("module x")
    run.assert_called_once_with("constraints", source="module x", target_profile="ckb")
    assert out["obligations_count"] == 0


def test_explain_wraps_data():
    fake = CellcResult(exit_code=0, stdout="", stderr="", data={"code": "E1", "title": "boom"})
    with mock.patch.object(web, "run_explain", return_value=fake):
        out = web.explain("E1")
    assert out == {"data": {"code": "E1", "title": "boom"}}


def test_run_or_error_converts_cellc_not_found():
    def boom(*a, **k):
        raise CellcNotFound("cellc not found: set CELLC_BIN")
    with mock.patch.object(web, "run_check", side_effect=boom):
        out = web.validate_check("module x")
    assert out["tool_error"] is True
    assert out["ok"] is False
    assert "cellc not found" in out["stderr"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_web.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'cellc_mcp.web'`

- [ ] **Step 3: Write minimal implementation**

```python
# src/cellc_mcp/web.py
from __future__ import annotations

from . import format as fmt
from .runner import (
    CellcError,
    CellcResult,
    run_check,
    run_explain,
    run_inspect,
)


def _run_or_error(fn, *args, **kwargs) -> CellcResult | dict:
    try:
        return fn(*args, **kwargs)
    except (CellcError, ValueError, OSError) as exc:
        return {"ok": False, "tool_error": True, "exit_code": -1, "stderr": str(exc)}


def validate_check(source: str) -> dict:
    result = _run_or_error(run_check, source=source, target_profile="ckb")
    if isinstance(result, dict):
        return result
    return fmt.summarize_check(result, full=True)


def validate_metadata(source: str) -> dict:
    result = _run_or_error(run_inspect, "metadata", source=source, target_profile="ckb")
    if isinstance(result, dict):
        return result
    return fmt.summarize_metadata(result, full=True)


def validate_constraints(source: str) -> dict:
    result = _run_or_error(run_inspect, "constraints", source=source, target_profile="ckb")
    if isinstance(result, dict):
        return result
    return fmt.summarize_constraints(result, full=True)


def explain(code: str) -> dict:
    result = _run_or_error(run_explain, code)
    if isinstance(result, dict):
        return result
    if result.data is not None:
        return {"data": result.data}
    return fmt.tool_error(result)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_web.py -v`
Expected: PASS (5 passed)

- [ ] **Step 5: Commit**

```bash
git add src/cellc_mcp/web.py tests/test_web.py
git commit -m "feat: validation glue for cellc web inspector"
```

---

### Task 2: Request dispatcher (`handle`) + index loader

A pure function mapping `(method, path, body)` to an HTTP response triple, plus the static-file reader. Pure so it is testable without sockets.

**Files:**
- Modify: `src/cellc_mcp/web.py`
- Test: `tests/test_web.py`

**Interfaces:**
- Consumes: `validate_check/validate_metadata/validate_constraints/explain` (Task 1).
- Produces:
  - `read_index() -> bytes`
  - `handle(method: str, path: str, body: bytes) -> tuple[int, str, bytes]` — returns `(status, content_type, body_bytes)`.

- [ ] **Step 1: Write the failing tests**

```python
# append to tests/test_web.py

def test_handle_check_route():
    with mock.patch.object(web, "run_check", return_value=_check_failed()):
        status, ctype, body = web.handle("POST", "/api/check", b'{"source":"module x"}')
    assert status == 200
    assert ctype == "application/json"
    assert json.loads(body)["diagnostics"][0]["code"] == "E1"


def test_handle_check_bad_json():
    status, _ctype, body = web.handle("POST", "/api/check", b"not json")
    assert status == 400
    assert "error" in json.loads(body)


def test_handle_check_missing_source():
    status, _ctype, body = web.handle("POST", "/api/check", b'{"nope":1}')
    assert status == 400
    assert "error" in json.loads(body)


def test_handle_explain_route():
    fake = CellcResult(exit_code=0, stdout="", stderr="", data={"code": "E1"})
    with mock.patch.object(web, "run_explain", return_value=fake):
        status, _ctype, body = web.handle("GET", "/api/explain?code=E1", b"")
    assert status == 200
    assert json.loads(body)["data"]["code"] == "E1"


def test_handle_explain_missing_code():
    status, _ctype, body = web.handle("GET", "/api/explain", b"")
    assert status == 400


def test_handle_unknown_path_404():
    status, _ctype, body = web.handle("GET", "/nope", b"")
    assert status == 404
    assert "error" in json.loads(body)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_web.py -k handle -v`
Expected: FAIL — `AttributeError: module 'cellc_mcp.web' has no attribute 'handle'`

- [ ] **Step 3: Write minimal implementation**

Add imports at the top of `web.py` (alongside existing imports):

```python
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
```

Append to `web.py`:

```python
_STATIC_DIR = Path(__file__).resolve().parent / "static"

_POST_ROUTES = {
    "/api/check": validate_check,
    "/api/metadata": validate_metadata,
    "/api/constraints": validate_constraints,
}


def read_index() -> bytes:
    return (_STATIC_DIR / "index.html").read_bytes()


def _json(obj: dict, status: int = 200) -> tuple[int, str, bytes]:
    return status, "application/json", json.dumps(obj).encode("utf-8")


def handle(method: str, path: str, body: bytes) -> tuple[int, str, bytes]:
    parts = urlsplit(path)
    route = parts.path

    if method == "GET" and route == "/":
        return 200, "text/html; charset=utf-8", read_index()

    if method == "GET" and route == "/api/explain":
        codes = parse_qs(parts.query).get("code")
        if not codes or not codes[0]:
            return _json({"error": "missing 'code'"}, 400)
        return _json(explain(codes[0]))

    if method == "POST" and route in _POST_ROUTES:
        try:
            payload = json.loads(body or b"")
        except (json.JSONDecodeError, ValueError):
            return _json({"error": "body must be JSON"}, 400)
        if not isinstance(payload, dict) or not isinstance(payload.get("source"), str):
            return _json({"error": "missing 'source'"}, 400)
        return _json(_POST_ROUTES[route](payload["source"]))

    return _json({"error": "not found"}, 404)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_web.py -v`
Expected: PASS (11 passed)

- [ ] **Step 5: Commit**

```bash
git add src/cellc_mcp/web.py tests/test_web.py
git commit -m "feat: HTTP request dispatcher for cellc web inspector"
```

---

### Task 3: HTTP server, console script, packaging

The socket layer (`Handler` + `serve` + `main`), the loopback guard, and the `cellc-validate` entry point with `static/` shipped as package data.

**Files:**
- Modify: `src/cellc_mcp/web.py`
- Modify: `pyproject.toml`
- Test: `tests/test_web.py`

**Interfaces:**
- Consumes: `handle` (Task 2).
- Produces:
  - `Handler` (a `BaseHTTPRequestHandler` subclass)
  - `serve(host: str = "127.0.0.1", port: int = 8765) -> None`
  - `main() -> None`
  - Console script `cellc-validate = "cellc_mcp.web:main"`.

- [ ] **Step 1: Write the failing test**

```python
# append to tests/test_web.py
import pytest


def test_serve_rejects_non_loopback_host():
    with pytest.raises(ValueError, match="loopback"):
        web.serve(host="0.0.0.0", port=8765)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_web.py::test_serve_rejects_non_loopback_host -v`
Expected: FAIL — `AttributeError: module 'cellc_mcp.web' has no attribute 'serve'`

- [ ] **Step 3: Write minimal implementation**

Add imports at the top of `web.py`:

```python
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
```

Append to `web.py`:

```python
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class Handler(BaseHTTPRequestHandler):
    def _dispatch(self, method: str) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        try:
            status, ctype, payload = handle(method, self.path, body)
        except FileNotFoundError:
            status, ctype, payload = _json({"error": "index.html missing"}, 500)
        except Exception:  # never leak a stack trace to the browser
            status, ctype, payload = _json({"error": "internal error"}, 500)
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def log_message(self, *args) -> None:  # keep the console quiet
        pass


def serve(host: str = "127.0.0.1", port: int = 8765) -> None:
    if host not in _LOOPBACK_HOSTS:
        raise ValueError(
            f"refusing non-loopback host {host!r}; bind 127.0.0.1 only "
            "(this service runs the compiler on input)"
        )
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"cellc validate → http://{host}:{port}  (Ctrl-C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main() -> None:
    host = os.environ.get("CELLC_VALIDATE_HOST", "127.0.0.1")
    port = int(os.environ.get("CELLC_VALIDATE_PORT", "8765"))
    serve(host, port)
```

Edit `pyproject.toml` — add the console script and package data. Under `[project.scripts]`:

```toml
[project.scripts]
cellc-mcp = "cellc_mcp.server:main"
cellc-validate = "cellc_mcp.web:main"
```

After the `[tool.setuptools.packages.find]` block, add:

```toml
[tool.setuptools.package-data]
cellc_mcp = ["static/index.html"]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_web.py::test_serve_rejects_non_loopback_host -v`
Expected: PASS

- [ ] **Step 5: Reinstall so the console script registers, then commit**

```bash
pip install -e . >/dev/null && which cellc-validate
git add src/cellc_mcp/web.py pyproject.toml tests/test_web.py
git commit -m "feat: cellc-validate HTTP server + console script"
```
Expected: `which cellc-validate` prints a path under `.venv/bin`.

---

### Task 4: The UI (`static/index.html`)

The single-file page. Verified by a routing test for `GET /` plus a manual smoke step.

**Files:**
- Create: `src/cellc_mcp/static/index.html`
- Test: `tests/test_web.py`

**Interfaces:**
- Consumes: the `GET /`, `POST /api/check|/api/metadata|/api/constraints`, `GET /api/explain` routes.
- Produces: a browser UI (no Python interface).

- [ ] **Step 1: Write the failing test**

```python
# append to tests/test_web.py
def test_handle_serves_index_html():
    status, ctype, body = web.handle("GET", "/", b"")
    assert status == 200
    assert ctype.startswith("text/html")
    assert b"cellc validate" in body.lower() if False else b"cellc validate" in body
```

(Simpler: assert the title bytes are present.)

```python
def test_index_has_title():
    status, ctype, body = web.handle("GET", "/", b"")
    assert status == 200
    assert b"cellc validate" in body
```

Keep only `test_index_has_title` (delete the scratch `test_handle_serves_index_html`).

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_web.py::test_index_has_title -v`
Expected: FAIL — `FileNotFoundError` (no `static/index.html`) surfacing as the test error.

- [ ] **Step 3: Create the page**

```bash
mkdir -p src/cellc_mcp/static
```

```html
<!-- src/cellc_mcp/static/index.html -->
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>cellc validate</title>
<style>
  :root { --bg:#0f1115; --panel:#171a21; --ink:#e6e8eb; --muted:#9aa3ad;
          --ok:#2ecc71; --err:#e74c3c; --warn:#f1c40f; --line:#262b34; --accent:#5b9dff; }
  * { box-sizing: border-box; }
  body { margin:0; font:14px/1.5 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
         background:var(--bg); color:var(--ink); }
  header { padding:14px 20px; border-bottom:1px solid var(--line); display:flex;
           align-items:baseline; gap:12px; }
  header h1 { font-size:16px; margin:0; }
  header .sub { color:var(--muted); font-size:12px; }
  main { display:grid; grid-template-columns:1fr 1fr; gap:16px; padding:16px 20px; }
  .panel { background:var(--panel); border:1px solid var(--line); border-radius:8px;
           display:flex; flex-direction:column; min-height:60vh; }
  .panel h2 { font-size:12px; text-transform:uppercase; letter-spacing:.08em;
              color:var(--muted); margin:0; padding:10px 12px; border-bottom:1px solid var(--line); }
  .bar { display:flex; gap:8px; align-items:center; padding:8px 12px; border-bottom:1px solid var(--line); flex-wrap:wrap; }
  button { font:inherit; background:#222834; color:var(--ink); border:1px solid var(--line);
           border-radius:6px; padding:6px 12px; cursor:pointer; }
  button:hover { border-color:var(--accent); }
  button.primary { background:var(--accent); color:#06101f; border-color:var(--accent); font-weight:600; }
  #drop { flex:1; display:flex; }
  textarea { flex:1; width:100%; resize:none; border:0; outline:0; padding:12px;
             background:transparent; color:var(--ink); font:inherit; tab-size:2; }
  #drop.drag { outline:2px dashed var(--accent); outline-offset:-6px; }
  .banner { padding:10px 12px; font-weight:600; border-bottom:1px solid var(--line); }
  .banner.ok { color:var(--ok); }
  .banner.err { color:var(--err); }
  .banner.neutral { color:var(--warn); }
  .banner.stale { color:var(--muted); font-weight:400; }
  .tabs { display:flex; gap:4px; padding:8px 12px 0; }
  .tabs button { border-bottom:0; border-radius:6px 6px 0 0; }
  .tabs button.active { background:var(--panel); border-color:var(--accent); color:var(--accent); }
  .tabpane { padding:12px; overflow:auto; flex:1; }
  .diag { padding:8px 10px; border:1px solid var(--line); border-radius:6px; margin-bottom:8px; }
  .diag .sev { font-weight:700; }
  .diag .sev.error { color:var(--err); }
  .diag .sev.warning { color:var(--warn); }
  .diag .code { color:var(--accent); cursor:pointer; text-decoration:underline dotted; }
  .diag .loc { color:var(--muted); }
  .diag .explain { margin-top:8px; padding:8px; background:#10141b; border-radius:6px;
                   white-space:pre-wrap; color:var(--muted); }
  pre.kv { white-space:pre-wrap; margin:0; }
  .hidden { display:none; }
  footer { color:var(--muted); font-size:11px; padding:6px 20px 16px; }
</style>
</head>
<body>
<header>
  <h1>cellc validate</h1>
  <span class="sub">upload or paste a .cell contract and validate against the cellc compiler</span>
</header>
<main>
  <section class="panel">
    <h2>Source</h2>
    <div class="bar">
      <input type="file" id="file" accept=".cell">
      <button id="run" class="primary">Validate</button>
    </div>
    <div id="drop"><textarea id="src" placeholder="// drop a .cell file here, or paste source…" spellcheck="false"></textarea></div>
  </section>
  <section class="panel">
    <h2>Result</h2>
    <div id="banner" class="banner neutral">Validate to see results.</div>
    <div class="tabs">
      <button data-tab="diagnostics" class="active">Diagnostics</button>
      <button data-tab="metadata">Metadata</button>
      <button data-tab="constraints">Constraints</button>
    </div>
    <div id="diagnostics" class="tabpane"></div>
    <div id="metadata" class="tabpane hidden"></div>
    <div id="constraints" class="tabpane hidden"></div>
  </section>
</main>
<footer>local only · 127.0.0.1 · runs the compiler on your machine</footer>
<script>
const $ = (id) => document.getElementById(id);
const src = $("src");
const cache = { metadata: null, constraints: null };   // keyed to current source
let lastValidatedSource = null;
const explainCache = {};

// ---- file load ----
$("file").addEventListener("change", (e) => {
  const f = e.target.files[0];
  if (f) f.text().then((t) => { src.value = t; markStale(); });
});
const drop = $("drop");
["dragover", "dragenter"].forEach((ev) =>
  drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("drag"); }));
["dragleave", "drop"].forEach((ev) =>
  drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("drag"); }));
drop.addEventListener("drop", (e) => {
  const f = e.dataTransfer.files[0];
  if (f) f.text().then((t) => { src.value = t; markStale(); });
});
src.addEventListener("input", markStale);

function markStale() {
  cache.metadata = null; cache.constraints = null;
  if (lastValidatedSource !== null && src.value !== lastValidatedSource) {
    const b = $("banner"); b.className = "banner stale"; b.textContent = "Source changed — re-validate.";
  }
}

// ---- tabs ----
document.querySelectorAll(".tabs button").forEach((btn) =>
  btn.addEventListener("click", () => selectTab(btn.dataset.tab)));

function selectTab(name) {
  document.querySelectorAll(".tabs button").forEach((b) =>
    b.classList.toggle("active", b.dataset.tab === name));
  ["diagnostics", "metadata", "constraints"].forEach((p) =>
    $(p).classList.toggle("hidden", p !== name));
  if (name === "metadata") loadInspect("metadata");
  if (name === "constraints") loadInspect("constraints");
}

// ---- validate ----
$("run").addEventListener("click", validate);

async function post(path, source) {
  const r = await fetch(path, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source }),
  });
  return r.json();
}

async function validate() {
  const source = src.value;
  lastValidatedSource = source;
  cache.metadata = null; cache.constraints = null;
  const data = await post("/api/check", source);
  renderBanner(data);
  renderDiagnostics(data);
  selectTab("diagnostics");
}

function renderBanner(d) {
  const b = $("banner");
  if (d.tool_error) {
    b.className = "banner neutral";
    b.textContent = (d.stderr || "compiler error").split("\n")[0];
    return;
  }
  if (d.ok) {
    b.className = "banner ok";
    b.textContent = "✓ valid" + (d.warning_count ? `  (${d.warning_count} warning(s))` : "");
  } else {
    b.className = "banner err";
    b.textContent = `✗ ${d.error_count || 0} error(s)` +
      (d.warning_count ? `, ${d.warning_count} warning(s)` : "");
  }
}

function renderDiagnostics(d) {
  const pane = $("diagnostics");
  pane.innerHTML = "";
  if (d.tool_error) { pane.textContent = d.stderr || "compiler error"; return; }
  const diags = d.diagnostics || [];
  if (!diags.length) { pane.textContent = d.ok ? "No problems found." : "No diagnostics."; return; }
  for (const dg of diags) {
    const row = document.createElement("div");
    row.className = "diag";
    const loc = (dg.line != null) ? `${dg.line}:${dg.column ?? 0}` : "";
    row.innerHTML =
      `<span class="sev ${dg.severity}">${dg.severity}</span> ` +
      (dg.code ? `<span class="code" data-code="${dg.code}">${dg.code}</span> ` : "") +
      `<span class="loc">${loc}</span> ${escapeHtml(dg.message || "")}`;
    const codeEl = row.querySelector(".code");
    if (codeEl) codeEl.addEventListener("click", () => toggleExplain(row, dg.code));
    pane.appendChild(row);
  }
}

async function toggleExplain(row, code) {
  const open = row.querySelector(".explain");
  if (open) { open.remove(); return; }
  const box = document.createElement("div");
  box.className = "explain";
  box.textContent = "loading…";
  row.appendChild(box);
  if (!explainCache[code]) {
    const r = await fetch("/api/explain?code=" + encodeURIComponent(code));
    explainCache[code] = await r.json();
  }
  const payload = explainCache[code];
  box.textContent = payload.data
    ? JSON.stringify(payload.data, null, 2)
    : (payload.error || "no explanation");
}

async function loadInspect(kind) {
  const pane = $(kind);
  if (cache[kind]) { renderKV(pane, cache[kind]); return; }
  if (lastValidatedSource === null) { pane.textContent = "Validate first."; return; }
  pane.textContent = "loading…";
  const data = await post("/api/" + kind, lastValidatedSource);
  cache[kind] = data;
  renderKV(pane, data);
}

function renderKV(pane, data) {
  if (data.tool_error) { pane.textContent = data.stderr || "compiler error"; return; }
  const pre = document.createElement("pre");
  pre.className = "kv";
  pre.textContent = JSON.stringify(data, null, 2);
  pane.innerHTML = "";
  pane.appendChild(pre);
}

function escapeHtml(s) {
  return s.replace(/[&<>"]/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}
</script>
</body>
</html>
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_web.py::test_index_has_title -v`
Expected: PASS

- [ ] **Step 5: Manual smoke (requires a real `cellc`)**

```bash
cellc-validate &      # starts on http://127.0.0.1:8765
```
Open `http://127.0.0.1:8765`, drop a known-good `.cell` → green "✓ valid"; check Metadata + Constraints tabs render JSON. Drop a known-bad `.cell` → red banner + diagnostics; click an `E####` code → explanation expands. Then `kill %1`.

- [ ] **Step 6: Commit**

```bash
git add src/cellc_mcp/static/index.html tests/test_web.py
git commit -m "feat: cellc validate web UI (upload, diagnostics, inspector tabs)"
```

---

### Task 5: README documentation

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Add a "Web validator" section**

Insert after the `## Tools` section:

```markdown
## Web validator

A local page to upload/paste a `.cell` and validate it against `cellc`
(diagnostics + metadata + constraints + inline error explanations):

    cellc-validate              # serves http://127.0.0.1:8765

Bookmark it in your local launchpad. Loopback-only by design (it runs the
compiler on input). Override with `CELLC_VALIDATE_HOST` / `CELLC_VALIDATE_PORT`.
```

- [ ] **Step 2: Run the full suite**

Run: `python -m pytest -v`
Expected: PASS (all offline tests, including the new `tests/test_web.py`).

- [ ] **Step 3: Commit**

```bash
git add README.md
git commit -m "docs: document the cellc-validate web validator"
```

---

## Self-Review

**Spec coverage:**
- Always-on loopback service on 8765 → Task 3 (`serve`/`main`, guard, env overrides). ✓
- Console script `cellc-validate` → Task 3 (pyproject). ✓
- Four routes (`/`, `/api/check`, `/api/metadata`, `/api/constraints`, `/api/explain`) → Task 2 (`handle`). ✓
- Reuse runner + format, `full=True` → Task 1. ✓
- Full Inspector UI: upload+edit, banner, three tabs, inline explain → Task 4. ✓
- Error handling (tool_error banner, 400, 404, loopback refusal) → Tasks 2 & 3 + tests. ✓
- Offline tests with fake runner → Tasks 1–4. ✓
- README → Task 5. ✓
- Package-data shipping of `static/` → Task 3. ✓

**Placeholder scan:** No TBD/TODO; all code blocks complete. (Task 4 Step 1 shows a scratch test then says to keep only `test_index_has_title` — explicit, not a placeholder.)

**Type consistency:** `validate_check/validate_metadata/validate_constraints` take `source: str` → `dict`; `explain(code)` → `{"data": ...}`; `handle(method, path, body) -> (int, str, bytes)`; `serve(host, port)`; route table `_POST_ROUTES` keys match the `handle` checks and the UI `fetch` paths (`/api/check`, `/api/metadata`, `/api/constraints`, `/api/explain`). Consistent across tasks.
