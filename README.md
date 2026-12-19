# cellc-mcp

Companion MCP server for the `cellc` CellScript compiler. It runs **beside**
upstream's own server, `cellscript-mcp`, and offers only what that server does
not: checking a contract passed as a **source string** (no file needed — the
cheap write → check loop), CKB design notes, the bundled examples, and
certification.

Targets CellScript branch `0.40` (`cellc 0.33.0-alpha.2`, authoring-v17 source).

## Which server owns what

| Need | Server | Tool |
|---|---|---|
| Check / metadata / constraints of a file or package | `cellscript-mcp` | `cellscript_check`, `cellscript_metadata`, `cellscript_constraints` |
| Explain a diagnostic code | `cellscript-mcp` | `cellscript_explain` |
| Language and CLI docs | `cellscript-mcp` | `cellscript_docs_topic` |
| Protocol graph, template layouts, gate policy, evidence levels | `cellscript-mcp` | `cellscript_*` |
| Check / metadata / constraints of a **source string** | `cellc-mcp` | `cellc_check_source`, `cellc_metadata_source`, `cellc_constraints_source` |
| CKB Cell-model design rules | `cellc-mcp` | `cellc_design_notes` |
| Example contracts for grounding | `cellc-mcp` | `cellc_list_examples`, `cellc_get_example` |
| Certification plugin (NovaSeal) | `cellc-mcp` | `cellc_certify` |

## Install
    python -m venv .venv && . .venv/bin/activate
    pip install -e .

## Requirements
Build both binaries from CellScript `0.40`, into their own root so an older
`cellc` elsewhere on PATH is left alone:

    cd ~/CellScript && git switch 0.40
    cargo install --locked --path . --root ~/.local/cellscript-0.40 \
        --features cli,novaseal-certification

This installs `cellc` and `cellscript-mcp` in `~/.local/cellscript-0.40/bin`.
The `novaseal-certification` feature is optional; without it `cellc_certify`
returns a tool error saying certification is unavailable.

## Configuration (env)
- `CELLC_BIN` — path to the cellc binary (else found on PATH). **Set it**: an
  older `cellc` on PATH compiles the old language and every result is wrong.
- `CELLSCRIPT_REPO` — CellScript checkout for examples (default ~/CellScript)
- `CELLC_TIMEOUT` — per-call timeout seconds (default 30)
- `CELLC_CERTIFY_ROOT` — the only directory tree `cellc_certify` may read or
  write (default: `CELLSCRIPT_REPO`). Its `cwd`, `repo_root` and `report` must
  resolve inside it; relative paths resolve from it.

## MCP client config
Both servers, side by side:

    {
      "mcpServers": {
        "cellscript": {
          "command": "/home/phill/.local/cellscript-0.40/bin/cellscript-mcp"
        },
        "cellc": {
          "command": "cellc-mcp",
          "env": {
            "CELLC_BIN": "/home/phill/.local/cellscript-0.40/bin/cellc",
            "CELLSCRIPT_REPO": "/home/phill/CellScript"
          }
        }
      }
    }

Upstream's tools take the package directory as a per-call `cwd` argument.

## Tools
- `cellc_check_source` — type-check a source string; terse diagnostics (max 5; `full=true` for all). Empty source is a tool error.
- `cellc_metadata_source` — compiler metadata summary for a source string (`full=true` for the whole JSON)
- `cellc_constraints_source` — verifier obligations + runtime-error registry for a source string
- `cellc_design_notes` — CKB Cell-model design rules, each verified against the 0.40 compiler by the test suite
- `cellc_list_examples` / `cellc_get_example` — the examples under `examples/`, named by relative path (e.g. `finance/vault`)
- `cellc_certify` — run a compiler-hosted certification plugin (`novaseal-profile-v0`); repo-level, `cwd` at the profile package, confined to `CELLC_CERTIFY_ROOT`

## Web validator
A local page to upload/paste a `.cell` and validate it against `cellc`
(diagnostics + metadata + constraints + inline error explanations):

    cellc-validate              # serves http://127.0.0.1:8765

Bookmark it in your local launchpad. Loopback-only by design (it runs the
compiler on input). Override with `CELLC_VALIDATE_HOST` / `CELLC_VALIDATE_PORT`.

Binding to loopback does not stop other web pages in your browser from
reaching it, so it also refuses any request whose `Host` is not this server
(DNS rebinding), whose `Origin` is another site, or whose POST is not
`application/json` (which forces a browser preflight), and caps request
bodies at 1 MiB. Scripts calling the API must send `Content-Type:
application/json`.

## Tests
    python -m pytest -v                 # offline unit tests
    CELLC_BIN=~/.local/cellscript-0.40/bin/cellc \
        python -m pytest -m needs_cellc -v   # integration + design-note verification (needs cellc 0.40)
