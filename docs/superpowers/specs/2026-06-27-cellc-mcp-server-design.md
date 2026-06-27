# cellc-mcp — MCP Server Wrapping `cellc`

**Date:** 2026-06-27
**Status:** Approved design, pre-implementation
**Repo:** `~/cellc-mcp` (standalone; does not touch the CellScript repo)

## Purpose

Give a local agentic model (Qwen3.6-27B served via wyltek-gpt, or any MCP
client) a deterministic correctness oracle for writing CKB Cell contracts in
CellScript. The model writes `.cell` source; the server compiles/inspects it
through the installed `cellc` binary and returns **tiered**, token-budget-aware
results so the model can self-correct in a tight write → check → explain →
inspect loop.

This wrapper is the lowest-risk, highest-leverage "agentic capability" addition
identified for CellScript: it lives entirely around the compiler, treats `cellc`
as a pure deterministic oracle, and adds no business logic to the language.

### Why this helps a 27B local model specifically

- CellScript's grammar is narrow (~50 keywords, a fixed effect set:
  `consume`/`create`/`destroy`/`transition`). The full language surface fits in
  a system prompt — unlike `ckb-std` + CCC + Molecule.
- `cellc` fails closed at build time with stable, machine-readable error codes
  (`error[E####]`, mirrored in metadata schema 30 `constraints.runtime_errors`).
  That converts "needs expert review + testnet broadcast" into "needs a compile
  loop" — exactly the external signal a smaller model needs.
- The model has ~zero CellScript in its pretraining, so the server also serves
  the language reference and real example contracts as in-context grounding.

## Non-Goals

- No ELF/`build` compilation path in Phase 1 (heavy; additive later).
- No outward-facing or stateful commands: `publish`, `install`, `registry-*`,
  `auth-*`, `login`, `certify`, `deploy`. The loop is *write → check → inspect*,
  never *ship*. This also keeps the server safe to expose to an autonomous
  local model.
- No coupling to CellScript's Rust internals. Interaction is via the `cellc`
  CLI `--json` contract only.
- No translation/business logic that could drift from `cellc`'s real output
  (rejected the "model-tuned text" output option for this reason).

## Architecture

Standalone Python MCP server (official `mcp` SDK, stdio transport) that shells
out to an installed `cellc` binary.

```
~/cellc-mcp/
  pyproject.toml
  src/cellc_mcp/
    __init__.py
    server.py      # MCP stdio entry; registers tools
    runner.py      # locates + runs cellc: tmpfile, --json, timeout, exit-code handling
    format.py      # tiered formatters: full cellc JSON -> terse summary; truncation
    reference.py   # static language surface + example loader
  tests/
    fixtures/      # captured `cellc --json` payloads for offline tests
    test_format.py
    test_runner.py
    test_integration.py   # @pytest.mark.needs_cellc
  README.md        # MCP client config for wyltek-gpt; env vars
```

Only `runner.py` is coupled to `cellc`, and only via the CLI contract.

### Verified CLI facts (from CellScript repo inspection, 2026-06-27)

- Binary name is `cellc` (Cargo `[[bin]] name = "cellc"`; crate `cellscript`).
- Nearly every subcommand exposes a `--json` flag (`pub json: bool` on the arg
  structs in `src/cli/commands.rs`).
- Relevant subcommands exist and are spelled: `check`, `metadata`,
  `constraints`, `explain`, `audit-bundle`, `solve-tx`, `deploy-plan`,
  `scheduler-plan`, `profile`, `explain-assumptions`.
- Stable runtime error registry documented in
  `docs/CELLSCRIPT_RUNTIME_ERROR_CODES.md`; codes surface identically in
  stderr (`error[E####]`), `cellc check --json`, and metadata schema 30.
- `cellc` is **not currently on PATH** — build step required (see Deployment).

## Tool Surface

### Phase 1 — the write-code loop

| Tool | Maps to | Default output | Drill-down |
| --- | --- | --- | --- |
| `cellc_check` | `cellc check <f> --json [--target-profile P] [--entry-action A]` | `{ok, errors:[{code,msg,line,col}], warnings:N, truncated:N}`, capped at 5 diagnostics | `full=true` returns all diagnostics |
| `cellc_explain` | `cellc explain E#### --json` | full description + fix hint for one code | — |
| `cellc_metadata` | `cellc metadata <f> --json` | summary: resource/action/effect names + counts | `full=true` -> schema-30 JSON |
| `cellc_constraints` | `cellc constraints <f> --json` | verifier obligations + runtime-error registry summary | `full=true` -> raw JSON |
| `cellc_language_reference` | *(static, no source)* | the ~50-keyword grammar + effect set + one worked example | — |
| `cellc_list_examples` | reads `$CELLSCRIPT_REPO/examples/*.cell` | example names + one-line summaries | — |
| `cellc_get_example` | reads one example file | the `.cell` source as few-shot grounding | — |

### Phase 2 — assurance drill-down (identical pattern, additive)

`cellc_audit_bundle`, `cellc_solve_tx`, `cellc_deploy_plan`,
`cellc_scheduler_plan`. Each terse-by-default with `full=true`.

### Tool input convention

Every source-consuming tool accepts **either**:
- `source`: inline `.cell` string (default for a generating agent; written to a
  tmpfile), **or**
- `path`: a path to an existing `.cell` file.

Optional per-tool: `target_profile` (e.g. `ckb`), `entry_action`, `full` (bool).

## Data Flow

```
qwen (wyltek-gpt) -> MCP stdio -> tool -> runner.py
   -> write source to tmpfile -> `cellc <sub> <tmpfile> --json [flags]`
   -> parse stdout JSON -> format.py tiers it -> return to qwen
```

## Error Handling

The distinctions here are what make the loop trustworthy:

- **`cellc` not found** -> structured tool error: "set `CELLC_BIN` or install
  cellc". Never a stack trace.
- **`cellc` exits non-zero *with* valid JSON** (compile errors) -> a **normal
  result**, `{ok:false, errors:[...]}`, NOT a server failure. The model must
  receive compile errors as data to act on, not as an exception.
- **Non-JSON stdout / panic** -> return truncated stderr + exit code, flagged as
  a tool error (distinct from compile errors).
- **Timeout** (`CELLC_TIMEOUT`, default 30s) -> kill process, return timeout
  error.
- tmpfile always cleaned up (context manager / `finally`).

## Token-Budget Policy (tiered output)

- `cellc_check`: terse mode caps at 5 diagnostics, each
  `{code, msg, line, col}`; includes `truncated: <count>` and a hint to re-call
  with `full=true`.
- `cellc_metadata` / `cellc_constraints` / Phase-2 tools: summary = names +
  counts only by default; `full=true` returns raw JSON with a soft size cap and
  a warning field if the payload is large.
- `cellc_explain` is the cheap drill-down companion to `cellc_check`.

## Testing

- **Offline unit** (no binary, CI-portable): captured real `cellc --json`
  payloads in `tests/fixtures/` feed `format.py`; assert terse shapes +
  truncation behaviour.
- **Integration** (`@pytest.mark.needs_cellc`): run real `cellc` on bundled
  example `.cell` files; assert each tool's contract.
- **Smoke**: launch server, list tools, `cellc_check` on `token.cell`
  (known-good -> `ok:true`) and a deliberately broken cell (known `E####`).

## Deployment on wyltek-gpt

- Build once: `cd ~/CellScript && cargo install --path .` (puts `cellc` on
  PATH), or build `--release` and point `CELLC_BIN` at the artifact.
- Env vars: `CELLC_BIN` (binary path override), `CELLSCRIPT_REPO` (for examples
  + reference), `CELLC_TIMEOUT` (seconds).
- README ships the MCP-client JSON config snippet (stdio server invocation).

## Phasing

Phase 1 (the 6/7 tools in the first table) is a complete, independently useful
write -> check -> explain -> inspect loop. Phase 2 tools are purely additive and
follow the identical terse/`full` pattern.

## Open Questions / Future Work (not in scope for first implementation)

- `cellc_build` (ELF emission) as an opt-in heavy tool, behind a flag.
- An agent-tuned `--explain-for-agent` upstream contribution to CellScript that
  emits fix suggestions keyed to error codes (would let the server pass through
  richer guidance without a drift-prone translation layer).
- A curated `.cell` corpus + eval harness for grounding/fine-tuning Qwen.
