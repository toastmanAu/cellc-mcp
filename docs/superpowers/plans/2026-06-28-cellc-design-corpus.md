# cellc Design-Grounding Corpus Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a compact, compiler-verified CKB Cell-model design cheatsheet to cellc-mcp, injected into wyltek-gpt's system prompt on CellScript chats, so the model makes correct *design* choices (not just correct syntax).

**Architecture:** `cellc_mcp/design.py` holds the corpus as structured `Pattern` entries + a `design_notes()` renderer. `server.cellc_design_notes()` exposes it. A `needs_cellc` harness compiles every good/bad snippet against the real `cellc` (good→ok, bad→fails-with-expected). wyltek-gpt's bridge passes it through and `app.py` injects it after the language reference on the cellc-intent gate.

**Tech Stack:** Python (dataclasses), pytest, the existing `cellc_mcp.runner.run_check` / `server.cellc_check` path, the real `cellc 0.20.0-rc.2` binary.

## Global Constraints

- cellc-mcp work on branch `feat/design-corpus`. wyltek-gpt work on a branch in `~/local-chatbot`; `main` there carries the user's unrelated WIP (`.gitignore`, `data/capabilities.json`, `frontend/index.html`, `frontend/style.css`) — NEVER `git add -A`; stage only the cellc files.
- Every `good_snippet` MUST compile (`cellc_check` ok); every `bad_snippet` MUST fail and its first diagnostic message MUST contain `bad_expect`. Verify each against the real binary while authoring — do not ship an unverified snippet.
- The injected cheatsheet text is rendered from the entries and stays small (~1–1.5k chars): principle + do + dont lines only; snippets are NOT inlined into the cheatsheet (they exist for validation).
- `design_notes()` is pure (data + string render) — no cellc invocation at runtime; validation lives in tests.
- Real binary for validation: `CELLC_BIN=/home/phill/CellScript/target/release/cellc CELLSCRIPT_REPO=/home/phill/CellScript`.
- Verified facts: `server.cellc_check(source=...)` returns `{ok, error_count, diagnostics:[{message,...}]}`. A known anti-pattern: `const T: Address = 0x` → not ok, first message `"unexpected token in expression: hex literal "`. A known good token transfer compiles.
- The 12 rule topics are fixed (from the spec); exact wording + snippets are authored here.

## File Structure

- `src/cellc_mcp/design.py` — NEW: `Pattern` dataclass, `DESIGN_PATTERNS`, `design_notes()`.
- `src/cellc_mcp/server.py` — ADD `cellc_design_notes()` `@mcp.tool`.
- `tests/test_design_corpus.py` — NEW: offline structure tests + `needs_cellc` snippet validation.
- (wyltek-gpt) `backend/bridges/cellc.py` — ADD `design_notes()` passthrough.
- (wyltek-gpt) `backend/app.py` — inject the cheatsheet on cellc-intent.
- (wyltek-gpt) `tests/test_cellc_prompt.py` — assert injection.

---

### Task 1: `design.py` — the corpus + renderer (cellc-mcp)

**Files:**
- Create: `src/cellc_mcp/design.py`
- Create: `tests/test_design_corpus.py` (offline tests only in this task)

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class Pattern: id, principle, do, dont=None, good_snippet=None, bad_snippet=None, bad_expect=None`
  - `DESIGN_PATTERNS: tuple[Pattern, ...]` (the 12 entries)
  - `design_notes() -> str`

- [ ] **Step 1: Write the failing offline tests**

`tests/test_design_corpus.py`:
```python
from cellc_mcp import design


def test_pattern_set_well_formed():
    ps = design.DESIGN_PATTERNS
    assert len(ps) >= 12
    ids = [p.id for p in ps]
    assert len(ids) == len(set(ids))  # unique ids
    for p in ps:
        assert p.principle and p.do            # every rule has a principle + a do
        if p.bad_snippet:
            assert p.bad_expect                # an anti-pattern must pin a diagnostic


def test_design_notes_renders_core_rules():
    text = design.design_notes()
    assert text.strip()
    assert len(text) < 2500                    # stays compact for the system prompt
    low = text.lower()
    # the rules that fix the observed mistakes must be present
    assert "lock_args" in low
    assert "const" in low and "address" in low
    assert "conserve" in low or "sum(outputs)" in low


def test_design_notes_excludes_snippets():
    # snippets are for validation only; the injected text must not inline them
    text = design.design_notes()
    for p in design.DESIGN_PATTERNS:
        if p.good_snippet:
            assert p.good_snippet not in text
```

- [ ] **Step 2: Run to verify they fail**

Run: `cd ~/cellc-mcp && .venv/bin/python -m pytest tests/test_design_corpus.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'cellc_mcp.design'`).

- [ ] **Step 3: Implement `design.py`**

Author the module. Use this verified template for the format, then author all 12 (topics from the spec), **running each snippet through `cellc_check` as you write** (see Step 4):
```python
from dataclasses import dataclass


@dataclass(frozen=True)
class Pattern:
    id: str
    principle: str
    do: str
    dont: str | None = None
    good_snippet: str | None = None
    bad_snippet: str | None = None
    bad_expect: str | None = None


DESIGN_PATTERNS: tuple[Pattern, ...] = (
    Pattern(
        id="addresses-not-const",
        principle="Addresses/recipients are data, never compile-time consts.",
        do="Make a fixed party an action param or a `field: Address` set at create (from lock_args/witness).",
        dont="const TREASURY: Address = 0x...  — Address is not a const literal.",
        good_snippet=(
            "module d::x\n"
            "resource Token has store, create, consume { amount: u64 }\n"
            "action t(tok: Token, to: Address) -> n: Token {\n"
            "  verification\n"
            "    consume tok\n"
            "    create n = Token { amount: tok.amount } with_lock(to)\n"
            "}"
        ),
        bad_snippet=(
            "module d::x\n"
            "const T: Address = 0x\n"
            "resource Token has store, create, consume { amount: u64 }"
        ),
        bad_expect="hex literal",
    ),
    Pattern(
        id="const-scalars-only",
        principle="`const` is for compile-time scalars/config (caps, basis-points, periods).",
        do="const MAX_SUPPLY: u64 = 10000 — bound limits and ratios as consts; compare against them in verification.",
        dont="Don't put addresses, deadlines, or per-instance state in a const.",
        good_snippet=(
            "module d::x\n"
            "const MAX_SUPPLY: u64 = 10000\n"
            "resource Token has store, create, consume { amount: u64 }"
        ),
    ),
    # ... author the remaining 10 (spec topics 3-12), verifying each snippet ...
)


def design_notes() -> str:
    lines = ["CKB Cell-model design rules (decisions the compiler can't teach):"]
    for p in DESIGN_PATTERNS:
        lines.append(f"- {p.principle}")
        lines.append(f"    do: {p.do}")
        if p.dont:
            lines.append(f"    avoid: {p.dont}")
    return "\n".join(lines)
```
Author the remaining 10 from the spec's fixed topic list (resource/receipt/struct/enum; with_lock owner; value conservation; supply cap via authority cell; time-as-field; enum state machine; read_ref authority; multisig threshold; no account balances; named-output transitions). Keep snippets MINIMAL (the smallest contract that demonstrates the rule). Not every rule needs a snippet — include `good_snippet`/`bad_snippet` where a compile check meaningfully pins the rule (at least 5 good, at least 2 bad including `addresses-not-const`).

- [ ] **Step 4: Verify every snippet against the real cellc WHILE authoring**

For each snippet, run it through the real binary and confirm the expectation:
```bash
cd ~/cellc-mcp
CELLC_BIN=/home/phill/CellScript/target/release/cellc CELLSCRIPT_REPO=/home/phill/CellScript .venv/bin/python -c "
from cellc_mcp import design, server
for p in design.DESIGN_PATTERNS:
    if p.good_snippet:
        r=server.cellc_check(source=p.good_snippet); assert r.get('ok'), (p.id,'GOOD should compile',r.get('diagnostics'))
    if p.bad_snippet:
        r=server.cellc_check(source=p.bad_snippet)
        assert not r.get('ok'), (p.id,'BAD should fail')
        msg=(r.get('diagnostics') or [{}])[0].get('message','')
        assert p.bad_expect in msg, (p.id,'expected',p.bad_expect,'got',msg)
print('all', len(design.DESIGN_PATTERNS), 'patterns verified against cellc')
"
```
Fix any snippet that doesn't behave as declared until this prints the success line.

- [ ] **Step 5: Run offline tests to verify they pass**

Run: `cd ~/cellc-mcp && .venv/bin/python -m pytest tests/test_design_corpus.py -v`
Expected: PASS (3 passed).

- [ ] **Step 6: Commit**

```bash
cd ~/cellc-mcp
git add src/cellc_mcp/design.py tests/test_design_corpus.py
git commit -m "feat: CKB design-grounding corpus (compiler-verified patterns)"
```

---

### Task 2: Expose via server + the `needs_cellc` validation harness (cellc-mcp)

**Files:**
- Modify: `src/cellc_mcp/server.py`
- Modify: `tests/test_design_corpus.py` (add the gated validation test)

**Interfaces:**
- Consumes: `cellc_mcp.design`, the existing `cellc_check` in this module.
- Produces: `cellc_design_notes() -> str` (`@mcp.tool`).

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_design_corpus.py`:
```python
import os
import shutil

import pytest

from cellc_mcp import server


def test_server_exposes_design_notes():
    assert server.cellc_design_notes() == design.design_notes()


_HAS_CELLC = bool(os.environ.get("CELLC_BIN") or shutil.which("cellc"))


@pytest.mark.needs_cellc
@pytest.mark.skipif(not _HAS_CELLC, reason="cellc not installed")
def test_every_snippet_matches_its_declaration():
    for p in design.DESIGN_PATTERNS:
        if p.good_snippet:
            r = server.cellc_check(source=p.good_snippet)
            assert r.get("ok"), (p.id, "good_snippet must compile", r.get("diagnostics"))
        if p.bad_snippet:
            r = server.cellc_check(source=p.bad_snippet)
            assert not r.get("ok"), (p.id, "bad_snippet must fail")
            msg = (r.get("diagnostics") or [{}])[0].get("message", "")
            assert p.bad_expect in msg, (p.id, "expected", p.bad_expect, "got", msg)
```
(The `import design` at the top of the file from Task 1 is reused.)

- [ ] **Step 2: Run to verify status**

Run: `cd ~/cellc-mcp && .venv/bin/python -m pytest tests/test_design_corpus.py -v`
Expected: `test_server_exposes_design_notes` FAILS (`AttributeError: cellc_design_notes`); the `needs_cellc` test SKIPS without the binary.

- [ ] **Step 3: Implement the server tool**

In `src/cellc_mcp/server.py`, mirror `cellc_language_reference` (add the import `from . import design` near the top, and the tool near the other read tools):
```python
@mcp.tool()
def cellc_design_notes() -> str:
    """CKB Cell-model design rules (modeling decisions the compiler can't teach):
    when to use const vs fields, resource vs receipt, value conservation, authority
    cells, time-as-data, etc. Complements cellc_language_reference (grammar)."""
    return design.design_notes()
```

- [ ] **Step 4: Run all design tests, offline + with binary**

Offline: `cd ~/cellc-mcp && .venv/bin/python -m pytest tests/test_design_corpus.py -v` → server test passes, validation SKIPS.
With binary:
```bash
cd ~/cellc-mcp
CELLC_BIN=/home/phill/CellScript/target/release/cellc CELLSCRIPT_REPO=/home/phill/CellScript \
  .venv/bin/python -m pytest tests/test_design_corpus.py -v
```
Expected: all pass (validation test confirms every snippet against the real `cellc`). Then run the full suite `.venv/bin/python -m pytest -q` — green, no regressions.

- [ ] **Step 5: Commit**

```bash
cd ~/cellc-mcp
git add src/cellc_mcp/server.py tests/test_design_corpus.py
git commit -m "feat: cellc_design_notes tool + needs_cellc corpus validation"
```

---

### Task 3: Inject into wyltek-gpt (local-chatbot)

**Files:**
- Modify: `~/local-chatbot/backend/bridges/cellc.py`
- Modify: `~/local-chatbot/backend/app.py`
- Modify: `~/local-chatbot/tests/test_cellc_prompt.py`

**Interfaces:**
- Consumes: `cellc_mcp.server.cellc_design_notes`.
- Produces: `cellc_bridge.design_notes()`; the cheatsheet injected after the language reference on cellc-intent chats.

- [ ] **Step 1: Pick up the new cellc-mcp version + branch**

```bash
cd ~/local-chatbot
git checkout -b feat/cellc-design-notes
.venv/bin/pip install -e ~/cellc-mcp    # picks up cellc_design_notes / design module
```

- [ ] **Step 2: Write the failing test**

Append to `~/local-chatbot/tests/test_cellc_prompt.py`:
```python
def test_design_notes_injected_on_cellc_intent(monkeypatch):
    monkeypatch.setattr(app_module.cellc_bridge, "available", lambda: True)
    # build the system message the way /api/chat does for a cellc-intent message
    msgs = [{"role": "system", "content": app_module._full_system_prompt()}]
    app_module._inject_cellc_context(msgs, "write a CellScript token contract")
    sys = msgs[0]["content"]
    assert "CellScript design notes" in sys or "Cell-model design rules" in sys
    assert "lock_args" in sys.lower()


def test_design_notes_absent_on_plain_chat(monkeypatch):
    monkeypatch.setattr(app_module.cellc_bridge, "available", lambda: True)
    msgs = [{"role": "system", "content": app_module._full_system_prompt()}]
    app_module._inject_cellc_context(msgs, "what's the weather")
    assert "Cell-model design rules" not in msgs[0]["content"]
```
(This introduces a small helper `_inject_cellc_context(messages, last_user)` to make the injection testable without a full request — refactor the existing inline injection into it.)

- [ ] **Step 3: Run to verify fail**

Run: `cd ~/local-chatbot && .venv/bin/python -m pytest tests/test_cellc_prompt.py -k design -v`
Expected: FAIL (`AttributeError: _inject_cellc_context`).

- [ ] **Step 4: Implement**

`backend/bridges/cellc.py` — add a passthrough next to `language_reference`:
```python
def design_notes() -> str:
    return _server.cellc_design_notes()
```
(Guard the same way the module guards a missing `cellc_mcp`: if `_server is None`, return `""`.)

`backend/app.py` — refactor the inline cellc-intent injection (currently in the `/api/chat` handler) into a module helper, and add the design-notes line:
```python
def _inject_cellc_context(messages: list, last_user: str) -> bool:
    """If cellc is available and the message looks CellScript-related, append the
    language reference + design notes to the system message. Returns True if so."""
    if not (cellc_bridge.available() and _is_cellc_intent(last_user)):
        return False
    messages[0]["content"] += "\n\n# CellScript language reference\n" + cellc_bridge.language_reference()
    notes = cellc_bridge.design_notes()
    if notes:
        messages[0]["content"] += "\n\n# CellScript design notes\n" + notes
    return True
```
In `/api/chat`, replace the existing inline injection block with:
```python
    cellc_chat = False
    if cellc_bridge.available():
        last_user = next((m.get("content", "") for m in reversed(incoming) if m.get("role") == "user"), "")
        cellc_chat = _inject_cellc_context(messages, last_user)
```
(`cellc_chat` still drives the `think: "low"` option exactly as before — behavior unchanged for that.)

- [ ] **Step 5: Run tests + restart service**

```bash
cd ~/local-chatbot
. .venv/bin/activate
export CELLC_BIN=/home/phill/CellScript/target/release/cellc CELLSCRIPT_REPO=/home/phill/CellScript
python -m pytest -q                       # full suite green (prompt tests + loop tests)
systemctl --user restart wyltek-gpt.service
until curl -sf localhost:8000/api/cellc/status >/dev/null; do sleep 1; done
python3 -c "from backend import app; app.cellc_bridge.available=lambda:True; m=[{'role':'system','content':app._full_system_prompt()}]; app._inject_cellc_context(m,'write a .cell token'); print('design notes injected:', 'design notes' in m[0]['content'])"
```
Expected: suite green; the print confirms injection.

- [ ] **Step 6: Commit (stage only the cellc files)**

```bash
cd ~/local-chatbot
git add backend/bridges/cellc.py backend/app.py tests/test_cellc_prompt.py
git commit -m "feat: inject CellScript design notes on cellc-intent chats"
```

---

## Self-Review

**Spec coverage:**
- `design.py` corpus + `Pattern` + `design_notes()` → Task 1. ✓
- ~12 rules grounded in examples, snippets compile-verified → Task 1 Steps 3-4. ✓
- `cellc_design_notes()` server tool → Task 2. ✓
- `needs_cellc` validation (good→ok, bad→fails-with-expected) → Task 2. ✓
- wyltek-gpt bridge passthrough + injection on cellc-intent gate → Task 3. ✓
- Cheatsheet stays compact, snippets not inlined → Task 1 tests. ✓
- Reuse existing `cellc_check`/`run_check`, no new compile machinery → Tasks 1-2. ✓
- Testing (offline structure, gated validation, wyltek injection) → Tasks 1-3. ✓
- Git safety (cellc-mcp branch; wyltek-gpt stage-only-cellc-files) → Global Constraints + commit steps. ✓

**Placeholder scan:** No TBD/TODO. The "author the remaining 10" instruction is a bounded authoring task with a fixed topic list + a verified template + a per-snippet verification gate — not a placeholder.

**Type consistency:** `Pattern` fields (`id/principle/do/dont/good_snippet/bad_snippet/bad_expect`) used identically in design.py, both test files, and the verification snippet. `design_notes()`/`cellc_design_notes()`/`cellc_bridge.design_notes()` chain consistent. `_inject_cellc_context(messages, last_user) -> bool` defined in Task 3 and used by both its tests and `/api/chat`; it returns the `cellc_chat` flag that gates `think:"low"`.

**Known risks flagged in-plan:** (1) snippets must be authored against the real binary (Task 1 Step 4 gate) — the topic list is fixed but wording/snippets are authored; (2) Task 3 refactors the existing inline injection into `_inject_cellc_context` — keep the `think:"low"` gating behavior identical; (3) wyltek-gpt venv must reinstall `-e ~/cellc-mcp` to see `design_notes` (Task 3 Step 1).
