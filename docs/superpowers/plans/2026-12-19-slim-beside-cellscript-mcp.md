# Slim cellc-mcp beside upstream cellscript-mcp — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reduce cellc-mcp to the tools upstream `cellscript-mcp` lacks (source-string compiler tools, design notes, examples, certify), verified against `cellc` built from CellScript branch `0.40`.

**Architecture:** Unchanged shape — FastMCP server (`server.py`) over a subprocess runner (`runner.py`) plus static content (`design.py`, `reference.py`) and the `cellc-validate` web page (`web.py`). This plan deletes duplicate tools, makes the compiler tools source-only, makes example listing recursive, and re-verifies content against 0.40.

**Tech Stack:** Python ≥3.10, `mcp>=1.2.0` (FastMCP), pytest; Rust `cargo install` for the compiler.

**Spec:** `docs/superpowers/specs/2026-12-19-slim-beside-cellscript-mcp-design.md`

## Global Constraints

- Branch: `feat/slim-beside-cellscript-mcp` (already created off `feat/validate-web`).
- Target compiler: CellScript branch `0.40` (`origin/0.40`), Cargo version `0.33.0-alpha.2`.
- Install root: `~/.local/cellscript-0.40` (binaries at `~/.local/cellscript-0.40/bin/{cellc,cellscript-mcp}`). Do NOT overwrite `~/.cargo/bin/cellc` (0.20).
- All `needs_cellc` test runs use `CELLC_BIN=$HOME/.local/cellscript-0.40/bin/cellc`.
- Kept tool names, exactly: `cellc_check_source`, `cellc_metadata_source`, `cellc_constraints_source`, `cellc_design_notes`, `cellc_list_examples`, `cellc_get_example`, `cellc_certify`.
- Removed tools: `cellc_check`, `cellc_metadata`, `cellc_constraints` (old names), `cellc_explain`, `cellc_language_reference`. `runner.run_explain` stays (used by `web.py`).
- Tool error shape stays `{"ok": False, "tool_error": True, "exit_code": -1, "stderr": <str>}`.
- Python run from the repo venv: `. .venv/bin/activate`.

## Review Focus

1. **A stale 0.20 `cellc` on PATH silently used** — with `CELLC_BIN` unset, `shutil.which` finds `~/.cargo/bin/cellc` (0.20) and every result reflects the old language. Expected: the 0.40 integration suite proves which compiler it ran (Task 1 test asserts `compiler_version` starts with `0.33`).
2. **Empty or whitespace-only `source`** — passes the old `None` guard and type-checks an empty file. Expected: tool_error `"source is empty"` (Task 3).
3. **Example names escaping `examples/`** — `finance/../../etc/passwd`, `/etc/passwd`, a symlink inside `examples/` pointing outside. Expected: refused with ValueError → tool_error (Task 4).
4. **Example names with a `.cell` suffix or backslashes** (`token.cell`, `finance\\vault`). Expected: refused, not silently resolved to something else (Task 4).
5. **`cellc certify` on a build without the NovaSeal feature** — cellc exits with a plain "unavailable" error, no JSON. Expected: tool_error carrying that message, never an exception (Task 1 integration test).

---

### Task 1: Build cellc 0.40 and point the integration suite at it

**Files:**
- Modify: `tests/test_integration.py`
- No product code.

**Interfaces:**
- Produces: installed `~/.local/cellscript-0.40/bin/cellc` and `.../cellscript-mcp`; a recorded baseline of which existing `needs_cellc` tests fail on 0.40 (in the task report, consumed by Tasks 2 and 5).

- [ ] **Step 1: Switch the CellScript checkout to 0.40**

Run: `cd ~/CellScript && git status --porcelain && git switch -c 0.40 --track origin/0.40`
Expected: empty porcelain output, then `branch '0.40' set up to track 'origin/0.40'`. If porcelain is non-empty, stop and report.

- [ ] **Step 2: Install both binaries**

Run: `cd ~/CellScript && cargo install --locked --path . --root ~/.local/cellscript-0.40 --features cli,novaseal-certification`
Expected: installs `cellc` and `cellscript-mcp`. If the `novaseal-certification` feature fails to build, rerun with `--features cli` and record that certify will be unavailable.

- [ ] **Step 3: Smoke the binaries**

Run: `~/.local/cellscript-0.40/bin/cellc --version` → contains `0.33.0-alpha.2`.
Run: `printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"t","version":"0"}}}' | timeout 5 ~/.local/cellscript-0.40/bin/cellscript-mcp | head -c 300` → a JSON-RPC result naming `cellscript-mcp`.

- [ ] **Step 4: Add a compiler-version pin to the integration suite**

```python
@pytest.mark.skipif(not _HAS_CELLC, reason="cellc not installed")
def test_integration_runs_against_0_40_compiler():
    out = server.cellc_metadata(source=_GOOD, target_profile="ckb")  # renamed in Task 3
    assert str(out.get("compiler_version", "")).startswith("0.33"), out.get("compiler_version")
```

Also replace `test_certify_missing_profile_returns_tool_error`'s assertions with: `out["tool_error"] is True` and `out["stderr"]` non-empty (it holds either the missing-profile error or the "unavailable in this installation" message).

- [ ] **Step 5: Record the baseline**

Run: `CELLC_BIN=$HOME/.local/cellscript-0.40/bin/cellc python -m pytest -m needs_cellc -v 2>&1 | tail -30`
Expected: the version test PASSES. Record every other failure with its message in the task report — do not fix here.

- [ ] **Step 6: Commit**

```bash
git add tests/test_integration.py
git commit -m "test: pin the integration suite to the 0.40 compiler"
```

---

### Task 2: Runner works against 0.40, source-only

**Files:**
- Modify: `src/cellc_mcp/runner.py` (`run_check`, `run_inspect`)
- Test: `tests/test_runner.py`

**Interfaces:**
- Consumes: Task 1 baseline (whether the temp-package `Cell.toml` is accepted by 0.40).
- Produces: `run_check(*, source: str, target_profile: str | None = "ckb", timeout: float | None = None) -> CellcResult` and `run_inspect(subcommand: str, *, source: str, target_profile: str | None = "ckb", timeout: float | None = None) -> CellcResult`. The `path` parameter is removed from both. `run_explain` and `run_certify` unchanged.

- [ ] **Step 1: Update runner tests**

Delete `test_run_check_requires_exactly_one_input` and `test_run_inspect_requires_exactly_one_input`. Add:

```python
def test_run_check_has_no_path_param():
    import inspect
    assert "path" not in inspect.signature(runner.run_check).parameters
    assert "path" not in inspect.signature(runner.run_inspect).parameters
```

If the Task 1 baseline showed `cellc check` rejecting the temp `Cell.toml`, also update `test_run_check_builds_package_and_argv` to assert the manifest content 0.40 requires (take the minimal manifest shape from a single-package example on `origin/0.40`, e.g. `examples/token/Cell.toml`).

- [ ] **Step 2: Run to see them fail**

Run: `python -m pytest tests/test_runner.py -v`
Expected: `test_run_check_has_no_path_param` FAILS.

- [ ] **Step 3: Implement**

Drop `path` and the exactly-one guard from both functions; write `source` directly. Change the temp `Cell.toml` only if the baseline requires it. In `server.py`, drop the `path=path` keyword from the three `run_check`/`run_inspect` calls (tool names and parameters stay as they are until Task 3), so the suite stays green; update the three matching `assert_called_once_with` lines in `tests/test_server.py` to omit `path=None`.

- [ ] **Step 4: Run runner tests and the 0.40 check tests**

Run: `python -m pytest -m "not needs_cellc" -q` → all PASS, except `test_cellc_check_unreadable_path_returns_tool_error`, which Task 3 deletes (a path given to a source-only runner); mark it `@pytest.mark.skip(reason="removed in Task 3")` here.
Run: `CELLC_BIN=$HOME/.local/cellscript-0.40/bin/cellc python -m pytest tests/test_integration.py -v -k "check"` → the good/bad check tests PASS on 0.40.

- [ ] **Step 5: Commit**

```bash
git add src/cellc_mcp/runner.py src/cellc_mcp/server.py tests/test_runner.py tests/test_server.py
git commit -m "refactor: make the runner source-only and compatible with cellc 0.40"
```

---

### Task 3: Server keeps only the gap tools

**Files:**
- Modify: `src/cellc_mcp/server.py`, `src/cellc_mcp/reference.py` (delete `LANGUAGE_REFERENCE`, `language_reference()`)
- Test: `tests/test_server.py`, `tests/test_reference.py`, `tests/test_integration.py`, `tests/test_design_corpus.py` (call-site renames only)

**Interfaces:**
- Consumes: Task 2's `run_check(source=...)`, `run_inspect(sub, source=...)`.
- Produces: tools `cellc_check_source(source: str, target_profile: str | None = None, full: bool = False) -> dict`, `cellc_metadata_source(...)` and `cellc_constraints_source(...)` with the same parameters. Docstrings must say "source string only; for files or packages use cellscript-mcp's cellscript_check / cellscript_metadata / cellscript_constraints".

- [ ] **Step 1: Write the failing tests**

In `tests/test_server.py`: rename calls to the `_source` names; replace path/one-input tests with:

```python
def test_removed_tools_are_gone():
    for name in ("cellc_check", "cellc_metadata", "cellc_constraints",
                 "cellc_explain", "cellc_language_reference"):
        assert not hasattr(server, name), name

def test_registered_tool_names_exact():
    import asyncio
    names = {t.name for t in asyncio.run(server.mcp.list_tools())}
    assert names == {"cellc_check_source", "cellc_metadata_source", "cellc_constraints_source",
                     "cellc_design_notes", "cellc_list_examples", "cellc_get_example",
                     "cellc_certify"}

def test_source_tools_take_no_path():
    import inspect
    for fn in (server.cellc_check_source, server.cellc_metadata_source, server.cellc_constraints_source):
        assert "path" not in inspect.signature(fn).parameters

@pytest.mark.parametrize("src", ["", "   \n\t"])
def test_empty_source_is_tool_error(src):
    for fn in (server.cellc_check_source, server.cellc_metadata_source, server.cellc_constraints_source):
        out = fn(source=src)
        assert out["tool_error"] is True and out["stderr"] == "source is empty"
```

Mock assertions become e.g. `run.assert_called_once_with(source="module x", target_profile="ckb")`. Delete `test_cellc_explain_passes_code`, `test_language_reference_tool`, `test_cellc_check_unreadable_path_returns_tool_error`, and `test_language_reference_mentions_core_constructs`. In `test_integration.py` and `test_design_corpus.py` rename calls; delete `test_explain_e0014`.

- [ ] **Step 2: Run to see them fail**

Run: `python -m pytest tests/test_server.py -v` → the new tests FAIL.

- [ ] **Step 3: Implement**

Rename the three tools, drop `path` and `_guard_inputs` in favour of an empty/whitespace check returning the standard tool_error with `stderr="source is empty"`. Delete `cellc_explain`, `cellc_language_reference`, and the `run_explain` import from `server.py`. Update the `cellc_design_notes` docstring to stop referencing `cellc_language_reference` (point at `cellscript_docs_topic` instead).

- [ ] **Step 4: Run the offline suite**

Run: `python -m pytest -m "not needs_cellc" -v` → all PASS (including `tests/test_web.py`, which must be untouched and green).

- [ ] **Step 5: Commit**

```bash
git add src/cellc_mcp/server.py src/cellc_mcp/reference.py tests/
git commit -m "feat!: keep only source-string tools that upstream cellscript-mcp lacks"
```

---

### Task 4: Recursive examples with a containment guard

**Files:**
- Modify: `src/cellc_mcp/reference.py` (`list_examples`, `get_example`)
- Test: `tests/test_reference.py`

**Interfaces:**
- Produces: `list_examples() -> list[dict]` with `name` = POSIX path relative to `examples/` without `.cell` (e.g. `"finance/vault"`), sorted, plus `summary` (first non-blank line, as now). `get_example(name: str) -> str` raising `ValueError` for invalid/escaping names and `FileNotFoundError` for valid-but-absent ones.

- [ ] **Step 1: Write the failing tests**

```python
def test_list_examples_recurses(tmp_path, monkeypatch):
    ex = tmp_path / "examples"; (ex / "finance").mkdir(parents=True)
    (ex / "token.cell").write_text("module a::token\n")
    (ex / "finance" / "vault.cell").write_text("module a::vault\n")
    monkeypatch.setenv("CELLSCRIPT_REPO", str(tmp_path))
    assert [e["name"] for e in reference.list_examples()] == ["finance/vault", "token"]
    assert "module a::vault" in reference.get_example("finance/vault")

@pytest.mark.parametrize("bad", ["finance/../../etc/passwd", "/etc/passwd", "token.cell",
                                 "finance\\vault", "", "a//b", "./token"])
def test_get_example_rejects_bad_names(tmp_path, monkeypatch, bad):
    (tmp_path / "examples").mkdir()
    monkeypatch.setenv("CELLSCRIPT_REPO", str(tmp_path))
    with pytest.raises(ValueError):
        reference.get_example(bad)

def test_get_example_rejects_symlink_escape(tmp_path, monkeypatch):
    ex = tmp_path / "examples"; ex.mkdir()
    outside = tmp_path / "secret.cell"; outside.write_text("secret")
    (ex / "link.cell").symlink_to(outside)
    monkeypatch.setenv("CELLSCRIPT_REPO", str(tmp_path))
    with pytest.raises(ValueError):
        reference.get_example("link")
    assert "link" not in [e["name"] for e in reference.list_examples()]
```

- [ ] **Step 2: Run to see them fail**

Run: `python -m pytest tests/test_reference.py -v` → new tests FAIL.

- [ ] **Step 3: Implement**

Name grammar: one or more segments matching `[A-Za-z0-9_-]+` joined by `/` (regex `[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*`). Resolve the target with `Path.resolve()` and require it to be inside `examples_dir().resolve()`; listing uses `rglob("*.cell")` and skips any file whose resolved path is outside.

- [ ] **Step 4: Run tests, then against the real 0.40 tree**

Run: `python -m pytest tests/test_reference.py -v` → PASS.
Run: `python -c "from cellc_mcp import reference as r; e=r.list_examples(); print(len(e)); print(r.get_example(e[0]['name'])[:80])"` → count is 143 (± whatever `origin/0.40` holds) and source prints.

- [ ] **Step 5: Commit**

```bash
git add src/cellc_mcp/reference.py tests/test_reference.py
git commit -m "feat: list nested 0.40 examples and refuse names that escape examples/"
```

---

### Task 5: Re-verify every design note against 0.40

**Files:**
- Modify: `src/cellc_mcp/design.py`
- Test: `tests/test_design_corpus.py` (existing `test_every_snippet_matches_its_declaration`)

**Interfaces:**
- Consumes: `server.cellc_check_source(source=...)` from Task 3.

- [ ] **Step 1: Run the corpus check against 0.40**

Run: `CELLC_BIN=$HOME/.local/cellscript-0.40/bin/cellc python -m pytest tests/test_design_corpus.py -m needs_cellc -v`
Expected: either PASS, or a failure naming a pattern id. The test stops at the first failure — to see all failures at once, run each pattern's snippets through `cellc_check_source` in a short script and list `(id, good_ok, bad_ok, first_message)`.

- [ ] **Step 2: Fix or drop each failing pattern**

For each failure: rewrite the snippet (and `principle`/`do`/`dont` text if the rule itself changed) to authoring-v17 syntax, using `origin/0.40` examples and `docs/wiki/Tutorial-02-Language-Basics.md` as ground truth. If the rule no longer holds on 0.40, drop the pattern. Keep `test_pattern_set_well_formed`'s `len(ps) >= 12` only if 12 survive; otherwise lower it to the surviving count and say why in the commit.

- [ ] **Step 3: Verify**

Run: `CELLC_BIN=$HOME/.local/cellscript-0.40/bin/cellc python -m pytest tests/test_design_corpus.py -v` → all PASS, including `len(text) < 1844`.

- [ ] **Step 4: Mutation probe**

Temporarily change one `bad_expect` to a string that cannot appear (e.g. `"zzz-not-a-diagnostic"`); rerun Step 3 → must FAIL on that pattern id. Restore and rerun → PASS.

- [ ] **Step 5: Commit**

```bash
git add src/cellc_mcp/design.py tests/test_design_corpus.py
git commit -m "fix: re-verify design notes against cellc 0.40 (authoring-v17)"
```
Commit body lists each pattern fixed or dropped, with the 0.40 diagnostic that forced it.

---

### Task 6: README for running beside cellscript-mcp, full verification

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Rewrite the README sections**

- **Requirements:** build from CellScript `0.40` with the Step-2 command from Task 1; note NovaSeal feature is optional and certify reports unavailable without it.
- **MCP client config:** one `mcpServers` block with both servers:
  - `"cellscript"`: `"command": "<home>/.local/cellscript-0.40/bin/cellscript-mcp"`, `"cwd"` = the package being worked on.
  - `"cellc"`: `"command": "cellc-mcp"`, env `CELLC_BIN` = the 0.40 `cellc`, `CELLSCRIPT_REPO` = `~/CellScript`.
- **Which server owns what:** a table — files/packages, explain, docs, protocol graph, gate policy → `cellscript-mcp`; draft source strings, design notes, examples, certify → `cellc-mcp`.
- **Tools:** the seven kept tools only. Remove `cellc_explain` and `cellc_language_reference`.
- **Tests:** integration needs `CELLC_BIN` pointing at the 0.40 `cellc`.

- [ ] **Step 2: Full verification**

Run: `python -m pytest -m "not needs_cellc" -q` → all PASS.
Run: `CELLC_BIN=$HOME/.local/cellscript-0.40/bin/cellc python -m pytest -q` → all PASS (needs_cellc included).
Run: `(CELLC_BIN=$HOME/.local/cellscript-0.40/bin/cellc timeout 8 cellc-validate &) ; sleep 2; curl -s -X POST -H 'Content-Type: application/json' -d '{"source":"module d::x"}' http://127.0.0.1:8765/api/check | head -c 200` → a JSON result from the 0.40 compiler, not an error page. (`timeout 8` stops the server; do not use `pkill -f`.)

- [ ] **Step 3: Commit**

```bash
git add README.md
git commit -m "docs: run cellc-mcp beside upstream cellscript-mcp"
```
