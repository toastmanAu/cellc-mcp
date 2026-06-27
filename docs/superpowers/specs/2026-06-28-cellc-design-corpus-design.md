# cellc design-grounding corpus

**Date:** 2026-06-28
**Status:** Approved design, pre-implementation
**Repo:** `~/cellc-mcp` (branch `feat/design-corpus`)
**Consumed by:** wyltek-gpt (and any MCP client) — injected into the system prompt
on CellScript chats.

## Purpose

The cellc agentic loop catches **syntax/type** errors (the compiler is the
oracle) but not **design** errors. Observed: a model modelled a fixed treasury as
`const TREASURY: Address = 0x` — the compiler flags the *syntax* but never teaches
that addresses on CKB come from action params / `lock_args` / witness, never
compile-time consts. This corpus supplies the missing *modeling decisions*: a
compact, compiler-verified cheatsheet of CKB Cell-model design rules and
anti-patterns, injected where the model will actually see it.

It complements, not replaces:
- `cellc_language_reference()` — the grammar (already injected);
- `cellc_get_example()` — full bundled contracts (a pull tool);
- `cellc_check()` — the syntax/type oracle.

The corpus is the **design** layer those three don't cover.

## Scope (YAGNI)

- An **injected cheatsheet** only. No pull tool (deferred).
- ~12 rules to start; structure makes adding more trivial.
- Lives in `cellc-mcp` (reusable core), served like `language_reference()`.
- Every illustrative snippet is **compile-verified** against the real `cellc`.

## Architecture

### `~/cellc-mcp/src/cellc_mcp/design.py` (new — the corpus + accessor)

- `DESIGN_PATTERNS: list[Pattern]` — the structured corpus. Each entry:
  - `id: str` — short slug (e.g. `addresses-not-const`)
  - `principle: str` — one-line rule
  - `do: str` — the correct approach (terse)
  - `dont: str | None` — the anti-pattern (terse)
  - `good_snippet: str | None` — a minimal `.cell` that MUST compile
  - `bad_snippet: str | None` — a minimal `.cell` that MUST fail
  - `bad_expect: str | None` — substring expected in the bad_snippet's first
    diagnostic message (pins the anti-pattern to a real diagnostic)
- `design_notes() -> str` — renders the compact cheatsheet text from the entries
  (principle + do + dont lines; snippets are NOT inlined into the cheatsheet —
  they exist for validation and keep the injected text small, ~1–1.5k chars).
- Pure data + a renderer; no I/O, no cellc invocation (validation lives in tests,
  not at runtime — runtime just serves the pre-written text).

### `cellc_mcp.server` — expose it

- `cellc_design_notes() -> str` (or a plain `design_notes` passthrough) so the
  bridge can fetch the cheatsheet the same way it fetches `language_reference`.

### wyltek-gpt — inject it

- `backend/bridges/cellc.py`: add a `design_notes() -> str` passthrough to
  `server.cellc_design_notes()`.
- `backend/app.py`: in the cellc-intent block (where the language reference is
  injected), ALSO append the design cheatsheet:
  `messages[0]["content"] += "\n\n# CellScript design notes\n" + cellc_bridge.design_notes()`.
  Same gate (`_is_cellc_intent` + `available()`), so the cost is paid only on
  CellScript chats.

## Content — the ~12 rules (grounded in the bundled examples)

Each is a real pattern observed in `~/CellScript/examples/*.cell`:

1. **`const` is for compile-time scalars/config only** (caps, basis-points, periods).
   `dont`: `const X: Address = ...`. *(nft.cell `MAX_SUPPLY`/`ROYALTY_BASIS_POINTS`,
   multisig `MIN_SIGNERS`, timelock periods)*
2. **Addresses/recipients are data, not consts** — a `field: Address` set at
   create, or an action param; fixed parties come from `lock_args`/witness.
   *(nft `owner`/`royalty_recipient`, multisig `Vec<Address> signers`)*
3. **`with_lock(addr)` sets the new cell's owner** — the recipient is a param/field.
4. **`resource` vs `receipt` vs `struct` vs `enum`** — persistent linear asset /
   ephemeral intent (Listing, Offer, Proposal) / plain grouped data (Metadata) /
   state machine (ProposalStatus, LockType).
5. **Conserve value on a split** — `sum(outputs) == input`; `require` it.
   *(the fee-token case)*
6. **Supply cap → an Authority/Collection cell** holding the limit + transition
   checks (`minted ≤ max_supply`), not a bare const compare. *(token MintAuthority,
   nft Collection.max_supply)*
7. **Time → store the deadline as a field** (`unlock_height`, `expires_at`),
   compare to current height; periods may be const, the deadline is data.
   *(timelock `unlock_height`, listing/offer `expires_at`)*
8. **State machine → `enum` field + explicit guarded transitions** (Pending→Executed);
   reject illegal transitions with `require`. *(multisig ProposalStatus)*
9. **Read-only authority → `read_ref`** (consult a cell without consuming it).
   *(nft/multisig/timelock `read_ref` capability)*
10. **Multi-party authorization → store signers + threshold in a cell**, verify
    threshold met. *(multisig MultisigWallet)*
11. **Don't model account balances** — spend input cells, create output cells; a
    linear `resource` must be consumed/transitioned/destroyed, never dropped.
12. **Named-output transitions** — when an action mutates a cell, declare the
    successor output and use `transition before -> after` so the compiler checks
    the field deltas. *(the E0014 class)*

Final wording + the exact good/bad snippets are authored and **compile-verified**
during implementation; the topic list above is fixed.

## Validation — the corpus is compiler-verified

A `needs_cellc` test harness (`tests/test_design_corpus.py`):
- for every entry with `good_snippet`: `cellc check` → **must be `ok`**;
- for every entry with `bad_snippet`: `cellc check` → **must NOT be ok**, and the
  first diagnostic message must contain `bad_expect`.

This runs against the real `cellc` (skips when absent, like the other integration
tests). It guarantees the cheatsheet never ships guidance that contradicts the
compiler, and that anti-patterns are pinned to real diagnostics — so the corpus
stays honest as `cellc` evolves.

The good/bad snippets are run through the existing `run_check` path (temp-package
synthesis), reused — no new compile machinery.

## Testing

- **cellc-mcp (offline):** `design_notes()` returns a non-empty cheatsheet
  containing the core rules (e.g. mentions `lock_args`, "not a const", value
  conservation); each `Pattern` is well-formed (has principle + do); `bad_expect`
  is present whenever `bad_snippet` is.
- **cellc-mcp (`needs_cellc`):** the validation harness above.
- **wyltek-gpt:** assert the design cheatsheet is injected into the system prompt
  on a cellc-intent chat and absent otherwise (extend `tests/test_cellc_prompt.py`).

## Non-Goals

- No `cellc_pattern(query)` retrieval tool (deferred; the injected cheatsheet is
  the chosen path).
- No change to the loop, the language reference, or `cellc_get_example`.
- Not a full tutorial — terse decisions, not prose teaching (the wiki Cookbook is
  the prose home).

## Git / cross-repo

- Corpus + validation land in `~/cellc-mcp` (branch `feat/design-corpus`).
- The wyltek-gpt injection is a small follow-on change in `~/local-chatbot`
  (a separate commit there; `cellc-mcp` must be re-installed into its venv —
  `pip install -e ~/cellc-mcp` — to pick up `design_notes`). wyltek-gpt `main`
  still carries the user's unrelated WIP — stage only the cellc files.
