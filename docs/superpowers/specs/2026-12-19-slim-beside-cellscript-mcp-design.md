# Slim cellc-mcp to sit beside upstream `cellscript-mcp` — design

**Status:** proposed 2026-12-19. Small change.

## Intent

CellScript moved on without this server. Upstream development is now on branch
`0.40` (Cargo `0.33.0-alpha.2`, authoring-v17 source, 1,132 commits past the
v0.20.0 this server was written against), and upstream now ships its own MCP
server, `cellscript-mcp` (`src/mcp_main.rs`, a second binary beside `cellc`).

Rather than keep two servers in step with a fast-moving compiler, cellc-mcp
keeps only what upstream does not offer, and is run *alongside* upstream's
server.

## What upstream does not cover

Every upstream tool operates on files on disk (`cwd`, `input` path or package
directory). cellc-mcp's distinguishing feature is **source passed as a string**:
check a draft without writing it first, which is what makes the write → check
loop cheap, and the only form usable when the caller's files are not on the
machine running the compiler.

## Goals

- Keep, source-string only, renamed so the model can tell them apart from the
  upstream path-based tools:
  - `cellc_check` → `cellc_check_source`
  - `cellc_metadata` → `cellc_metadata_source`
  - `cellc_constraints` → `cellc_constraints_source`
- Keep, unrenamed (no upstream equivalent): `cellc_design_notes`,
  `cellc_list_examples`, `cellc_get_example`, `cellc_certify`.
- Keep the `cellc-validate` web page (not an MCP tool).
- Everything verified against `cellc` built from `0.40`.

## Non-goals

- No Yoke integration. That is a separate question (it conflicts with Yoke's
  "no network tools" decision and needs its own scoping).
- No proxying of upstream tools (approach 2, rejected below).
- No changes to upstream CellScript.

## Anti-goals

- A tool that duplicates an upstream one. If upstream gains source-string input
  later, the matching tool here is deleted, not maintained.
- Design notes that compile on 0.20 but are wrong on 0.40. A note that cannot be
  verified against 0.40 is fixed or dropped, never kept on trust.

## Removed

- `cellc_explain` — duplicate of `cellscript_explain`. The runner's `run_explain`
  stays: the web page uses it for inline explanations.
- `cellc_language_reference` — hand-written for 0.20 and superseded by
  `cellscript_docs_topic`.
- The `path` argument on the three kept compiler tools — the path form is
  exactly what upstream already does.

## Constraints

- `cellc certify` exists on 0.40 only when built with
  `--features novaseal-certification`; otherwise it reports unavailable.
- `examples/` on 0.40 holds 143 `.cell` files in nested directories; the current
  listing reads only the top level.
- Upstream's AGENTS.md wants a sibling `ckb-sdk-rust` at `v5.1.0` for its
  release gates; present at `~/ckb-sdk-rust` (`v5.1.0`). A plain
  `cargo install` of `cellc` is not expected to need it.

## Approaches

1. **Fill the gaps — chosen.** Keep source-string compiler tools plus the
   extras upstream lacks; delete duplicates. Least code; upstream growth means
   deleting tools here, not syncing them.
2. **Single front-door proxy.** cellc-mcp spawns `cellscript-mcp` and re-exports
   its tools beside its own. One server to configure, but couples this repo to
   upstream's JSON-RPC surface — the coupling this change exists to remove.
3. **Content only.** Drop every compiler tool; keep notes, examples, web page.
   Smallest, but loses source-string checking, which upstream cannot replace.

Chosen by Phill 2026-12-19, targeting branch `0.40` (not the
`v0.33.0-alpha.2` tag), because the reason for the update is the current
upstream work.

## Builder's calls (made here, open to correction)

- **Base branch.** Work branches off `feat/validate-web`, which is unmerged
  into `master` and holds the web page and `cellc_certify` that this change
  keeps.
- **CellScript checkout.** `~/CellScript` (clean, `main` behind 12) switches to
  a local `0.40` branch tracking `origin/0.40`, so the default
  `CELLSCRIPT_REPO` keeps working.
- **Install location.** `cellc` and `cellscript-mcp` from 0.40 are installed
  with `cargo install --root ~/.local/cellscript-0.40 --features
  cli,novaseal-certification`, leaving `~/.cargo/bin/cellc` (0.20) in place for
  anything else that uses it; cellc-mcp is pointed at the new binary via
  `CELLC_BIN`. If the NovaSeal feature does not build, install without it and
  `cellc_certify` reports unavailable.
- **Examples.** Listed recursively; the name is the path relative to
  `examples/` without `.cell` (e.g. `finance/vault`); `get_example` refuses
  names that escape `examples/`.
- **Design notes.** Each note's do/don't snippets re-checked by the existing
  `needs_cellc` corpus test against the 0.40 compiler; failures fixed to v17
  syntax or the note dropped, with the reason recorded in the commit.
- **README.** Documents running both servers, with one MCP client config
  showing `cellc` and `cellscript-mcp` side by side, and states which server
  owns which tool.
