# cellc-mcp Server Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a standalone Python MCP server that wraps the `cellc` CLI so a local agentic model (Qwen3.6-27B via wyltek-gpt) can write CellScript Cell contracts in a deterministic write → check → explain → inspect loop.

**Architecture:** A stdio MCP server (official `mcp` Python SDK, `FastMCP`) exposes a curated set of tools. Each source-consuming tool writes the model's `.cell` source to a tempfile, shells out to `cellc <subcommand> <file> --json`, and returns a **tiered** result (terse by default, `full=true` for raw). Only `runner.py` is coupled to `cellc`, and only via the CLI `--json` contract.

**Tech Stack:** Python ≥3.10, `mcp` SDK, `pytest`, stdlib `subprocess`/`tempfile`/`shutil`. No coupling to CellScript's Rust internals.

## Global Constraints

- Python ≥ 3.10 (uses `X | None` syntax).
- Interaction with `cellc` is via the CLI `--json` contract ONLY — never link Rust internals.
- A non-zero `cellc` exit WITH valid JSON (compile errors) is a NORMAL result (`{ok: false, ...}`), never a server exception.
- No outward-facing/stateful `cellc` subcommands wrapped: no `publish`, `install`, `registry-*`, `auth-*`, `login`, `certify`, `deploy`, `build` (Phase 1).
- Default terse output caps `cellc_check` at 5 diagnostics; `full=true` returns all.
- `cellc` binary located via `CELLC_BIN` env, else `shutil.which("cellc")`. Examples/reference via `CELLSCRIPT_REPO` env (default `~/CellScript`). Timeout via `CELLC_TIMEOUT` (default `30`).
- Verified `cellc check --json` failure schema (from CellScript `src/cli/commands.rs`, 2026-06-27):
  ```json
  {"status": "failed", "diagnostic_count": N, "error_count": N, "warning_count": N,
   "diagnostics": [{"message": "...", "severity": "error|warning", "code": "...",
                    "file": "...|null", "span": {"line": N, "column": N, "start": N, "end": N},
                    "range": {}}]}
  ```
  Success is `{"status": "ok", "checked_targets": [...]}` with no top-level `diagnostics`.

---

## File Structure

- `pyproject.toml` — package metadata, deps (`mcp`), entry point `cellc-mcp`.
- `src/cellc_mcp/__init__.py` — version.
- `src/cellc_mcp/runner.py` — locate + run `cellc`; `CellcResult`, exceptions.
- `src/cellc_mcp/format.py` — tiered summarizers (check/metadata/constraints).
- `src/cellc_mcp/reference.py` — static language reference + example loader.
- `src/cellc_mcp/server.py` — `FastMCP` app + tool registration.
- `tests/conftest.py` — shared fixtures.
- `tests/test_runner.py` — runner unit tests (subprocess mocked).
- `tests/test_format.py` — formatter unit tests (JSON fixtures).
- `tests/test_reference.py` — reference/example loader tests.
- `tests/test_server.py` — tool-function tests.
- `tests/test_integration.py` — `@pytest.mark.needs_cellc` real-binary tests.
- `tests/fixtures/check_failed.json` — captured/handwritten failure payload.
- `README.md` — MCP client config + env vars.

---

### Task 1: Scaffold the Python package

**Files:**
- Create: `pyproject.toml`
- Create: `src/cellc_mcp/__init__.py`
- Create: `tests/__init__.py`
- Create: `tests/test_smoke.py`
- Create: `.gitignore`

**Interfaces:**
- Consumes: nothing.
- Produces: importable package `cellc_mcp` with `__version__: str`.

- [ ] **Step 1: Write the failing test**

`tests/test_smoke.py`:
```python
import cellc_mcp


def test_package_has_version():
    assert isinstance(cellc_mcp.__version__, str)
    assert cellc_mcp.__version__
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_smoke.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'cellc_mcp'`.

- [ ] **Step 3: Write minimal implementation**

`pyproject.toml`:
```toml
[project]
name = "cellc-mcp"
version = "0.1.0"
description = "MCP server wrapping the cellc CellScript compiler CLI"
requires-python = ">=3.10"
dependencies = ["mcp>=1.2.0"]

[project.scripts]
cellc-mcp = "cellc_mcp.server:main"

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
where = ["src"]

[tool.pytest.ini_options]
markers = ["needs_cellc: requires a built cellc binary on PATH or via CELLC_BIN"]
```

`src/cellc_mcp/__init__.py`:
```python
__version__ = "0.1.0"
```

`tests/__init__.py`: (empty file)

`.gitignore`:
```
__pycache__/
*.egg-info/
.venv/
.pytest_cache/
dist/
build/
```

- [ ] **Step 4: Install and run test to verify it passes**

Run: `python -m venv .venv && . .venv/bin/activate && pip install -e . && pip install pytest && python -m pytest tests/test_smoke.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml src tests .gitignore
git commit -m "feat: scaffold cellc-mcp package"
```

---

### Task 2: `runner.py` — locate and run cellc

**Files:**
- Create: `src/cellc_mcp/runner.py`
- Create: `tests/test_runner.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `class CellcError(Exception)`
  - `class CellcNotFound(CellcError)`
  - `class CellcTimeout(CellcError)`
  - `@dataclass CellcResult: exit_code: int; stdout: str; stderr: str; data: dict | None`
  - `find_cellc() -> str`
  - `run_cellc(subcommand: str, *, source: str | None = None, path: str | None = None, extra_args: list[str] | None = None, timeout: float | None = None) -> CellcResult`

- [ ] **Step 1: Write the failing tests**

`tests/test_runner.py`:
```python
import subprocess
from unittest import mock

import pytest

from cellc_mcp import runner


def test_find_cellc_prefers_env(monkeypatch, tmp_path):
    fake = tmp_path / "cellc"
    fake.write_text("")
    monkeypatch.setenv("CELLC_BIN", str(fake))
    assert runner.find_cellc() == str(fake)


def test_find_cellc_missing_raises(monkeypatch):
    monkeypatch.delenv("CELLC_BIN", raising=False)
    monkeypatch.setattr(runner.shutil, "which", lambda _: None)
    with pytest.raises(runner.CellcNotFound):
        runner.find_cellc()


def test_run_cellc_parses_json(monkeypatch):
    monkeypatch.setattr(runner, "find_cellc", lambda: "/bin/cellc")
    completed = subprocess.CompletedProcess(
        args=[], returncode=1, stdout='{"status": "failed"}', stderr=""
    )
    with mock.patch.object(runner.subprocess, "run", return_value=completed):
        result = runner.run_cellc("check", source="module x", timeout=5)
    assert result.exit_code == 1
    assert result.data == {"status": "failed"}


def test_run_cellc_non_json_leaves_data_none(monkeypatch):
    monkeypatch.setattr(runner, "find_cellc", lambda: "/bin/cellc")
    completed = subprocess.CompletedProcess(
        args=[], returncode=101, stdout="thread panicked", stderr="boom"
    )
    with mock.patch.object(runner.subprocess, "run", return_value=completed):
        result = runner.run_cellc("check", source="x", timeout=5)
    assert result.data is None
    assert result.exit_code == 101


def test_run_cellc_timeout_raises(monkeypatch):
    monkeypatch.setattr(runner, "find_cellc", lambda: "/bin/cellc")

    def _raise(*a, **k):
        raise subprocess.TimeoutExpired(cmd="cellc", timeout=1)

    with mock.patch.object(runner.subprocess, "run", _raise):
        with pytest.raises(runner.CellcTimeout):
            runner.run_cellc("check", source="x", timeout=1)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_runner.py -v`
Expected: FAIL with `ModuleNotFoundError` / `AttributeError` (no `runner`).

- [ ] **Step 3: Write minimal implementation**

`src/cellc_mcp/runner.py`:
```python
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass


class CellcError(Exception):
    """Base error for cellc invocation problems."""


class CellcNotFound(CellcError):
    """The cellc binary could not be located."""


class CellcTimeout(CellcError):
    """cellc did not finish within the timeout."""


@dataclass
class CellcResult:
    exit_code: int
    stdout: str
    stderr: str
    data: dict | None


def find_cellc() -> str:
    env = os.environ.get("CELLC_BIN")
    if env:
        return env
    found = shutil.which("cellc")
    if not found:
        raise CellcNotFound(
            "cellc not found: set CELLC_BIN or install it "
            "(cd ~/CellScript && cargo install --path .)"
        )
    return found


def _default_timeout() -> float:
    return float(os.environ.get("CELLC_TIMEOUT", "30"))


def run_cellc(
    subcommand: str,
    *,
    source: str | None = None,
    path: str | None = None,
    extra_args: list[str] | None = None,
    timeout: float | None = None,
) -> CellcResult:
    if (source is None) == (path is None):
        raise ValueError("exactly one of 'source' or 'path' must be provided")
    binary = find_cellc()
    timeout = timeout if timeout is not None else _default_timeout()
    tmp: str | None = None
    try:
        if source is not None:
            handle = tempfile.NamedTemporaryFile(
                mode="w", suffix=".cell", delete=False
            )
            handle.write(source)
            handle.close()
            target = tmp = handle.name
        else:
            target = path  # type: ignore[assignment]
        argv = [binary, subcommand, target, *(extra_args or []), "--json"]
        try:
            completed = subprocess.run(
                argv,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise CellcTimeout(f"cellc {subcommand} timed out after {timeout}s") from exc
        try:
            data = json.loads(completed.stdout)
            if not isinstance(data, dict):
                data = None
        except (json.JSONDecodeError, ValueError):
            data = None
        return CellcResult(
            exit_code=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
            data=data,
        )
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_runner.py -v`
Expected: PASS (5 passed).

- [ ] **Step 5: Commit**

```bash
git add src/cellc_mcp/runner.py tests/test_runner.py
git commit -m "feat: cellc subprocess runner with timeout + json parsing"
```

---

### Task 3: `format.py` — tiered summarizers

**Files:**
- Create: `src/cellc_mcp/format.py`
- Create: `tests/fixtures/check_failed.json`
- Create: `tests/test_format.py`

**Interfaces:**
- Consumes: `runner.CellcResult`.
- Produces:
  - `MAX_DIAGS: int = 5`
  - `summarize_check(result: CellcResult, *, full: bool = False) -> dict`
  - `summarize_metadata(result: CellcResult, *, full: bool = False) -> dict`
  - `summarize_constraints(result: CellcResult, *, full: bool = False) -> dict`
  - `tool_error(result: CellcResult) -> dict`

- [ ] **Step 1: Write the failing tests and fixture**

`tests/fixtures/check_failed.json` (matches the verified real schema; 6 diagnostics to exercise truncation):
```json
{
  "status": "failed",
  "diagnostic_count": 6,
  "error_count": 6,
  "warning_count": 0,
  "diagnostics": [
    {"message": "mint overflow", "severity": "error", "code": "E0014",
     "file": "t.cell", "span": {"line": 12, "column": 5, "start": 100, "end": 110}, "range": null},
    {"message": "exceeds max supply", "severity": "error", "code": "E0014",
     "file": "t.cell", "span": {"line": 13, "column": 5, "start": 120, "end": 130}, "range": null},
    {"message": "symbol mismatch", "severity": "error", "code": "E0021",
     "file": "t.cell", "span": {"line": 20, "column": 9, "start": 200, "end": 210}, "range": null},
    {"message": "unknown resource", "severity": "error", "code": "E0007",
     "file": "t.cell", "span": {"line": 24, "column": 1, "start": 240, "end": 250}, "range": null},
    {"message": "missing transition", "severity": "error", "code": "E0030",
     "file": "t.cell", "span": {"line": 28, "column": 3, "start": 280, "end": 290}, "range": null},
    {"message": "type error", "severity": "error", "code": "E0009",
     "file": "t.cell", "span": {"line": 31, "column": 7, "start": 310, "end": 320}, "range": null}
  ]
}
```

`tests/test_format.py`:
```python
import json
from pathlib import Path

from cellc_mcp import format as fmt
from cellc_mcp.runner import CellcResult

FIXTURES = Path(__file__).parent / "fixtures"


def _result(data, exit_code=0, stderr=""):
    return CellcResult(exit_code=exit_code, stdout="", stderr=stderr, data=data)


def test_check_ok():
    out = fmt.summarize_check(_result({"status": "ok", "checked_targets": []}))
    assert out["ok"] is True
    assert out["diagnostics"] == []
    assert out["truncated"] == 0


def test_check_truncates_to_five():
    data = json.loads((FIXTURES / "check_failed.json").read_text())
    out = fmt.summarize_check(_result(data, exit_code=1))
    assert out["ok"] is False
    assert out["error_count"] == 6
    assert len(out["diagnostics"]) == fmt.MAX_DIAGS
    assert out["truncated"] == 1
    first = out["diagnostics"][0]
    assert first == {
        "code": "E0014", "severity": "error",
        "message": "mint overflow", "line": 12, "column": 5,
    }


def test_check_full_returns_all():
    data = json.loads((FIXTURES / "check_failed.json").read_text())
    out = fmt.summarize_check(_result(data, exit_code=1), full=True)
    assert len(out["diagnostics"]) == 6
    assert out["truncated"] == 0


def test_check_non_json_is_tool_error():
    out = fmt.summarize_check(_result(None, exit_code=101, stderr="panicked"))
    assert out["ok"] is False
    assert out["tool_error"] is True
    assert out["exit_code"] == 101
    assert "panicked" in out["stderr"]


def test_metadata_summary_counts_arrays():
    data = {"compiler_version": "0.20.0", "resources": [1, 2], "actions": [1, 2, 3]}
    out = fmt.summarize_metadata(_result(data))
    assert out["compiler_version"] == "0.20.0"
    assert out["resources_count"] == 2
    assert out["actions_count"] == 3
    assert "resources" not in out  # arrays summarized, not inlined


def test_metadata_full_returns_raw():
    data = {"resources": [1, 2], "nested": {"a": 1}}
    out = fmt.summarize_metadata(_result(data), full=True)
    assert out == data
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_format.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'cellc_mcp.format'`.

- [ ] **Step 3: Write minimal implementation**

`src/cellc_mcp/format.py`:
```python
from __future__ import annotations

from .runner import CellcResult

MAX_DIAGS = 5
_STDERR_CAP = 2000


def tool_error(result: CellcResult) -> dict:
    return {
        "ok": False,
        "tool_error": True,
        "exit_code": result.exit_code,
        "stderr": (result.stderr or result.stdout or "")[:_STDERR_CAP],
    }


def summarize_check(result: CellcResult, *, full: bool = False) -> dict:
    if result.data is None:
        return tool_error(result)
    data = result.data
    diags = data.get("diagnostics") or []
    shown = diags if full else diags[:MAX_DIAGS]
    truncated = 0 if full else max(0, len(diags) - len(shown))
    return {
        "ok": data.get("status") == "ok",
        "error_count": data.get(
            "error_count",
            sum(1 for d in diags if d.get("severity") == "error"),
        ),
        "warning_count": data.get("warning_count", 0),
        "diagnostics": [
            {
                "code": d.get("code"),
                "severity": d.get("severity"),
                "message": d.get("message"),
                "line": (d.get("span") or {}).get("line"),
                "column": (d.get("span") or {}).get("column"),
            }
            for d in shown
        ],
        "truncated": truncated,
    }


def _generic_summary(data: dict) -> dict:
    """Top-level scalars kept; arrays reduced to <key>_count; objects to <key>_keys."""
    out: dict = {}
    for key, value in data.items():
        if isinstance(value, list):
            out[f"{key}_count"] = len(value)
        elif isinstance(value, dict):
            out[f"{key}_keys"] = sorted(value.keys())
        else:
            out[key] = value
    return out


def summarize_metadata(result: CellcResult, *, full: bool = False) -> dict:
    if result.data is None:
        return tool_error(result)
    return result.data if full else _generic_summary(result.data)


def summarize_constraints(result: CellcResult, *, full: bool = False) -> dict:
    if result.data is None:
        return tool_error(result)
    return result.data if full else _generic_summary(result.data)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_format.py -v`
Expected: PASS (7 passed).

- [ ] **Step 5: Commit**

```bash
git add src/cellc_mcp/format.py tests/test_format.py tests/fixtures/check_failed.json
git commit -m "feat: tiered cellc output summarizers"
```

---

### Task 4: `reference.py` — language reference + example loader

**Files:**
- Create: `src/cellc_mcp/reference.py`
- Create: `tests/test_reference.py`

**Interfaces:**
- Consumes: nothing (reads `CELLSCRIPT_REPO/examples`).
- Produces:
  - `LANGUAGE_REFERENCE: str`
  - `language_reference() -> str`
  - `examples_dir() -> pathlib.Path`
  - `list_examples() -> list[dict]`  (each `{"name": str, "summary": str}`)
  - `get_example(name: str) -> str`

- [ ] **Step 1: Write the failing tests**

`tests/test_reference.py`:
```python
import pytest

from cellc_mcp import reference


def test_language_reference_mentions_core_constructs():
    text = reference.language_reference()
    for kw in ("resource", "action", "consume", "create", "transition"):
        assert kw in text


def test_list_and_get_example(tmp_path, monkeypatch):
    examples = tmp_path / "examples"
    examples.mkdir()
    (examples / "token.cell").write_text("module demo::token\nresource Token {}\n")
    monkeypatch.setenv("CELLSCRIPT_REPO", str(tmp_path))

    names = [e["name"] for e in reference.list_examples()]
    assert "token" in names
    assert "module demo::token" in reference.get_example("token")


def test_get_example_rejects_traversal(tmp_path, monkeypatch):
    (tmp_path / "examples").mkdir()
    monkeypatch.setenv("CELLSCRIPT_REPO", str(tmp_path))
    with pytest.raises(ValueError):
        reference.get_example("../../etc/passwd")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_reference.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'cellc_mcp.reference'`.

- [ ] **Step 3: Write minimal implementation**

`src/cellc_mcp/reference.py`:
```python
from __future__ import annotations

import os
import re
from pathlib import Path

LANGUAGE_REFERENCE = """\
CellScript is a narrow DSL compiling .cell source to CKB ckb-vm RISC-V.

Top-level declarations:
  module <path::name>
  const NAME: <type> = <value>
  resource <Name> has <caps> { <field>: <type>, ... }
  action <name>(<params>) -> <results> { ... }

Resource capabilities: store, create, consume, replace, burn, relock.

Cell effects (used inside `verification`):
  create <binding> = <Resource> { ... } with_lock(<addr>)
  consume <binding>
  destroy <binding>
  transition <before> -> <after>
  require <bool-expr>, "<message>"
  let <name> = <expr>

Source qualifiers: read, protected, witness, lock_args.
Higher-level lifecycle: std::lifecycle::transfer, std::receipt::claim,
std::lifecycle::settle.

Example:
  module demo::fungible_token

  resource Token has store, create, consume, replace {
      amount: u64,
      symbol: [u8; 8],
  }

  action transfer_token(token: Token, to: Address) -> next_token: Token {
      verification
          consume token
          create next_token = Token { amount: token.amount, symbol: token.symbol } with_lock(to)
  }
"""


def language_reference() -> str:
    return LANGUAGE_REFERENCE


def _repo() -> Path:
    return Path(os.environ.get("CELLSCRIPT_REPO", str(Path.home() / "CellScript")))


def examples_dir() -> Path:
    return _repo() / "examples"


def list_examples() -> list[dict]:
    directory = examples_dir()
    out: list[dict] = []
    for cell in sorted(directory.glob("*.cell")):
        first = ""
        try:
            with cell.open() as handle:
                for line in handle:
                    if line.strip():
                        first = line.strip()
                        break
        except OSError:
            continue
        out.append({"name": cell.stem, "summary": first})
    return out


def get_example(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise ValueError(f"invalid example name: {name!r}")
    target = examples_dir() / f"{name}.cell"
    if not target.is_file():
        raise FileNotFoundError(f"no example named {name!r}")
    return target.read_text()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_reference.py -v`
Expected: PASS (3 passed).

- [ ] **Step 5: Commit**

```bash
git add src/cellc_mcp/reference.py tests/test_reference.py
git commit -m "feat: language reference + example loader with traversal guard"
```

---

### Task 5: `server.py` — MCP tool registration

**Files:**
- Create: `src/cellc_mcp/server.py`
- Create: `tests/test_server.py`

**Interfaces:**
- Consumes: `runner.run_cellc`, `format.*`, `reference.*`.
- Produces:
  - module-level `mcp: FastMCP`
  - tool functions: `cellc_check`, `cellc_explain`, `cellc_metadata`, `cellc_constraints`, `cellc_language_reference`, `cellc_list_examples`, `cellc_get_example`
  - `main() -> None` (runs the stdio server)

**Note:** Tools are plain functions decorated with `@mcp.tool()`. Tests import and call them directly (FastMCP keeps the wrapped callable invokable).

- [ ] **Step 1: Write the failing tests**

`tests/test_server.py`:
```python
from unittest import mock

from cellc_mcp import server
from cellc_mcp.runner import CellcResult


def test_cellc_check_inline_source():
    fake = CellcResult(exit_code=1, stdout="", stderr="", data={
        "status": "failed", "error_count": 1, "warning_count": 0,
        "diagnostics": [{"message": "boom", "severity": "error", "code": "E1",
                         "span": {"line": 3, "column": 2}}],
    })
    with mock.patch.object(server, "run_cellc", return_value=fake) as run:
        out = server.cellc_check(source="module x", target_profile="ckb")
    run.assert_called_once()
    assert run.call_args.kwargs["source"] == "module x"
    assert run.call_args.kwargs["extra_args"] == ["--target-profile", "ckb"]
    assert out["ok"] is False
    assert out["diagnostics"][0]["code"] == "E1"


def test_cellc_explain_passes_code():
    fake = CellcResult(exit_code=0, stdout="", stderr="", data={"code": "E0014", "title": "x"})
    with mock.patch.object(server, "run_cellc", return_value=fake) as run:
        out = server.cellc_explain(code="E0014")
    assert run.call_args.args[0] == "explain"
    assert run.call_args.kwargs["path"] == "E0014"
    assert out["code"] == "E0014"


def test_cellc_check_requires_one_input():
    out = server.cellc_check()
    assert out["tool_error"] is True
    assert "source" in out["stderr"]


def test_language_reference_tool():
    assert "resource" in server.cellc_language_reference()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_server.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'cellc_mcp.server'`.

- [ ] **Step 3: Write minimal implementation**

`src/cellc_mcp/server.py`:
```python
from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from . import format as fmt
from . import reference
from .runner import CellcError, CellcResult, run_cellc

mcp = FastMCP("cellc-mcp")


def _profile_args(target_profile: str | None, entry_action: str | None) -> list[str]:
    args: list[str] = []
    if target_profile:
        args += ["--target-profile", target_profile]
    if entry_action:
        args += ["--entry-action", entry_action]
    return args


def _guard_inputs(source: str | None, path: str | None) -> dict | None:
    if (source is None) == (path is None):
        return {
            "ok": False,
            "tool_error": True,
            "exit_code": -1,
            "stderr": "provide exactly one of 'source' or 'path'",
        }
    return None


def _run_or_error(subcommand, *, source, path, extra_args) -> CellcResult | dict:
    try:
        return run_cellc(subcommand, source=source, path=path, extra_args=extra_args)
    except CellcError as exc:
        return {"ok": False, "tool_error": True, "exit_code": -1, "stderr": str(exc)}


@mcp.tool()
def cellc_check(
    source: str | None = None,
    path: str | None = None,
    target_profile: str | None = None,
    entry_action: str | None = None,
    full: bool = False,
) -> dict:
    """Type-check a CellScript contract. Returns ok + diagnostics (terse, max 5; full=true for all)."""
    guard = _guard_inputs(source, path)
    if guard:
        return guard
    result = _run_or_error(
        "check", source=source, path=path,
        extra_args=_profile_args(target_profile, entry_action),
    )
    if isinstance(result, dict):
        return result
    return fmt.summarize_check(result, full=full)


@mcp.tool()
def cellc_explain(code: str) -> dict:
    """Explain a CellScript error code (e.g. E0014) with description and fix hint."""
    result = _run_or_error("explain", source=None, path=code, extra_args=None)
    if isinstance(result, dict):
        return result
    return result.data if result.data is not None else fmt.tool_error(result)


@mcp.tool()
def cellc_metadata(
    source: str | None = None,
    path: str | None = None,
    target_profile: str | None = None,
    full: bool = False,
) -> dict:
    """Compiler-emitted metadata: resources, actions, effects, obligations. Summary by default."""
    guard = _guard_inputs(source, path)
    if guard:
        return guard
    result = _run_or_error(
        "metadata", source=source, path=path,
        extra_args=_profile_args(target_profile, None),
    )
    if isinstance(result, dict):
        return result
    return fmt.summarize_metadata(result, full=full)


@mcp.tool()
def cellc_constraints(
    source: str | None = None,
    path: str | None = None,
    target_profile: str | None = None,
    full: bool = False,
) -> dict:
    """Verifier obligations + runtime-error registry for a contract. Summary by default."""
    guard = _guard_inputs(source, path)
    if guard:
        return guard
    result = _run_or_error(
        "constraints", source=source, path=path,
        extra_args=_profile_args(target_profile, None),
    )
    if isinstance(result, dict):
        return result
    return fmt.summarize_constraints(result, full=full)


@mcp.tool()
def cellc_language_reference() -> str:
    """The full CellScript language surface (keywords, effects, worked example)."""
    return reference.language_reference()


@mcp.tool()
def cellc_list_examples() -> list[dict]:
    """List bundled example .cell contracts with one-line summaries."""
    return reference.list_examples()


@mcp.tool()
def cellc_get_example(name: str) -> dict:
    """Return one example .cell contract's source for few-shot grounding."""
    try:
        return {"name": name, "source": reference.get_example(name)}
    except (ValueError, FileNotFoundError) as exc:
        return {"tool_error": True, "stderr": str(exc)}


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_server.py -v`
Expected: PASS (4 passed). If `@mcp.tool()` makes the names non-callable in your installed `mcp` version, add `__all__` re-exports of the raw functions; verify by running the suite.

- [ ] **Step 5: Commit**

```bash
git add src/cellc_mcp/server.py tests/test_server.py
git commit -m "feat: FastMCP server exposing Phase 1 cellc tools"
```

---

### Task 6: Integration smoke tests + README

**Files:**
- Create: `tests/test_integration.py`
- Create: `tests/conftest.py`
- Create: `README.md`

**Interfaces:**
- Consumes: `server.*` tool functions; a real `cellc` binary (skipped if absent).
- Produces: documented run instructions; `needs_cellc` smoke coverage.

- [ ] **Step 1: Write the failing test + conftest**

`tests/conftest.py`:
```python
import shutil
import os

import pytest


@pytest.fixture
def cellc_available():
    return bool(os.environ.get("CELLC_BIN") or shutil.which("cellc"))
```

`tests/test_integration.py`:
```python
import os
import shutil

import pytest

from cellc_mcp import server

pytestmark = pytest.mark.needs_cellc

_HAS_CELLC = bool(os.environ.get("CELLC_BIN") or shutil.which("cellc"))
_GOOD = """\
module demo::token
resource Token has store, create, consume, replace { amount: u64, symbol: [u8; 8] }
action transfer_token(token: Token, to: Address) -> next_token: Token {
    verification
        consume token
        create next_token = Token { amount: token.amount, symbol: token.symbol } with_lock(to)
}
"""
_BAD = "module demo::broken\nresource Token has store { amount: u64\n"  # missing brace


@pytest.mark.skipif(not _HAS_CELLC, reason="cellc not installed")
def test_check_good_contract():
    out = server.cellc_check(source=_GOOD, target_profile="ckb")
    assert out["ok"] is True


@pytest.mark.skipif(not _HAS_CELLC, reason="cellc not installed")
def test_check_bad_contract_reports_diagnostics():
    out = server.cellc_check(source=_BAD, target_profile="ckb")
    assert out["ok"] is False
    assert out["error_count"] >= 1
    assert out["diagnostics"]
```

- [ ] **Step 2: Run tests to verify status**

Run: `python -m pytest tests/test_integration.py -v`
Expected: SKIPPED if `cellc` absent. To exercise for real:
```bash
cd ~/CellScript && cargo install --path .   # puts cellc on PATH (needs sibling ckb-sdk-rust @ v5.1.0)
cd ~/cellc-mcp && CELLSCRIPT_REPO=~/CellScript python -m pytest tests/test_integration.py -v
```
Expected with binary present: 2 passed. If `test_check_good_contract` fails, capture the real payload (`cellc check <file> --json`) into `tests/fixtures/` and reconcile `summarize_check` — the failure schema is verified but adjust if a `cellc` version changes top-level keys.

- [ ] **Step 3: Write the README**

`README.md`:
```markdown
# cellc-mcp

MCP server wrapping the `cellc` CellScript compiler so a local agentic model can
write CKB Cell contracts in a write → check → explain → inspect loop.

## Install
    python -m venv .venv && . .venv/bin/activate
    pip install -e .

## Requirements
- A built `cellc` binary. Build it once:
      cd ~/CellScript && cargo install --path .
  (Needs a sibling `ckb-sdk-rust` checkout at tag v5.1.0 per CellScript AGENTS.md.)

## Configuration (env)
- `CELLC_BIN` — path to the cellc binary (else found on PATH)
- `CELLSCRIPT_REPO` — CellScript checkout for examples/reference (default ~/CellScript)
- `CELLC_TIMEOUT` — per-call timeout seconds (default 30)

## MCP client config
    {
      "mcpServers": {
        "cellc": {
          "command": "cellc-mcp",
          "env": { "CELLSCRIPT_REPO": "/home/phill/CellScript" }
        }
      }
    }

## Tools
- `cellc_check` — type-check; terse diagnostics (max 5; `full=true` for all)
- `cellc_explain` — explain an error code (E####)
- `cellc_metadata` — compiler metadata summary (`full=true` for schema-30 JSON)
- `cellc_constraints` — verifier obligations + runtime-error registry
- `cellc_language_reference` — the full language surface, in-context
- `cellc_list_examples` / `cellc_get_example` — example contracts for grounding

## Tests
    python -m pytest -v                 # offline unit tests
    python -m pytest -m needs_cellc -v  # integration (needs cellc)
```

- [ ] **Step 4: Run the full suite**

Run: `python -m pytest -v`
Expected: all unit tests PASS; integration SKIPPED (or PASS with `cellc` present).

- [ ] **Step 5: Commit**

```bash
git add tests/test_integration.py tests/conftest.py README.md
git commit -m "feat: integration smoke tests + README"
```

---

## Self-Review

**Spec coverage:**
- Architecture (4 modules) → Tasks 2–5. ✓
- Tiered output / token budget → Task 3 (`MAX_DIAGS`, `full`, `_generic_summary`). ✓
- `source` OR `path` input convention → Task 2 (`run_cellc` guard) + Task 5 (`_guard_inputs`). ✓
- Error handling: not-found → Task 2/5; non-zero-with-JSON is normal → Tasks 2/3/integration; non-JSON/panic → `tool_error`; timeout → Task 2. ✓
- Phase 1 tool surface (7 tools) → Task 5. ✓
- Excluded outward-facing commands → enforced by omission (no tools for them). ✓
- Static language reference + example loader (Qwen grounding) → Task 4. ✓
- Testing (offline unit + needs_cellc integration + smoke) → Tasks 1–6. ✓
- Deployment env vars + MCP config → Task 6 README. ✓

**Placeholder scan:** No TBD/TODO; every code step is complete and runnable.

**Type consistency:** `CellcResult(exit_code, stdout, stderr, data)` used identically across runner/format/server tests. `summarize_*` signatures `(result, *, full=False)` consistent. `run_cellc(subcommand, *, source, path, extra_args, timeout)` called consistently in server. `get_example` raises `ValueError`/`FileNotFoundError`, both caught in `cellc_get_example`.

**Known risk flagged in-plan:** exact `metadata`/`constraints --json` top-level keys are not pinned (huge payloads); `_generic_summary` is schema-tolerant by design, and integration Task 6 reconciles `check` against the real binary.
