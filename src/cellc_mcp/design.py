from __future__ import annotations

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
        principle="No Address literal syntax — addresses are params/lock_args/witness.",
        do="Pass recipient as action param; in a `lock`, read from `lock_args`.",
        dont="`const TREASURY: Address = 0x...` — there is no address literal syntax.",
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
        principle="`const` is for scalars: caps, rates, periods.",
        do="`const MAX_SUPPLY: u64 = 10000`; compare with `require`.",
        dont="Don't put addresses, deadlines, or per-instance state in a const.",
        good_snippet=(
            "module d::x\n"
            "const MAX_SUPPLY: u64 = 10000\n"
            "resource Token has store, create, consume { amount: u64 }"
        ),
    ),
    Pattern(
        id="resource-receipt-struct-enum",
        principle="Pick the right type: resource, receipt, struct, enum.",
        do="`resource`=asset, `receipt`=ephemeral, `struct`=data, `enum`=state.",
        good_snippet=(
            "module d::x\n"
            "enum Status { Active, Closed }\n"
            "struct Meta { name: String }\n"
            "resource Asset has store, create, consume { meta: Meta, status: Status, amount: u64 }\n"
            "receipt Claim has create, consume { amount: u64 }\n"
            "action issue_claim(amount: u64) -> c: Claim {\n"
            "  verification\n"
            "    require amount > 0, \"zero\"\n"
            "    create c = Claim { amount }\n"
            "}"
        ),
    ),
    Pattern(
        id="with-lock-owner",
        principle="Set ownership with `with_lock(addr)`; never hard-code it.",
        do="`create tok = Token { amount } with_lock(to)` — `to` is an action param.",
        good_snippet=(
            "module d::x\n"
            "resource Token has store, create, consume { amount: u64 }\n"
            "action transfer(tok: Token, to: Address) -> n: Token {\n"
            "  verification\n"
            "    consume tok\n"
            "    create n = Token { amount: tok.amount } with_lock(to)\n"
            "}"
        ),
    ),
    Pattern(
        id="value-conservation",
        principle="Conserve: sum(outputs.amount) == sum(inputs.amount).",
        do="Compute remainder; create a change cell — math errors are silent.",
        good_snippet=(
            "module d::x\n"
            "resource Token has store, create, consume { amount: u64 }\n"
            "action split(tok: Token, a_amt: u64, to_a: Address, to_b: Address) -> (a: Token, b: Token) {\n"
            "  verification\n"
            "    require a_amt < tok.amount, \"a too large\"\n"
            "    let b_amt = tok.amount - a_amt\n"
            "    consume tok\n"
            "    create a = Token { amount: a_amt } with_lock(to_a)\n"
            "    create b = Token { amount: b_amt } with_lock(to_b)\n"
            "}"
        ),
    ),
    Pattern(
        id="supply-cap-authority",
        principle="Gate minting via MintAuthority, not a const alone.",
        do="Track `minted: u64`; require minted + amount <= max_supply.",
        good_snippet=(
            "module d::x\n"
            "const HARD_CAP: u64 = 21000000\n"
            "resource MintAuthority has store, create, replace { minted: u64, max_supply: u64 }\n"
            "resource Token has store, create, consume { amount: u64 }\n"
            "action mint(auth_before: MintAuthority, to: Address, amount: u64) -> (auth_after: MintAuthority, tok: Token) {\n"
            "  transition auth_before -> auth_after\n"
            "  verification\n"
            "    require auth_before.minted + amount <= auth_before.max_supply, \"cap exceeded\"\n"
            "    require auth_before.max_supply <= HARD_CAP, \"above hard cap\"\n"
            "    require auth_after.max_supply == auth_before.max_supply\n"
            "    require auth_after.minted == auth_before.minted + amount\n"
            "    create tok = Token { amount } with_lock(to)\n"
            "}"
        ),
    ),
    Pattern(
        id="time-as-field",
        principle="Deadlines and timepoints are resource fields, not consts.",
        do="Store `expires_at: u64`; pass `current_time: u64` as param.",
        good_snippet=(
            "module d::x\n"
            "resource Offer has store, create, consume { buyer: Address, price: u64, expires_at: u64 }\n"
            "action accept_offer(offer: Offer, current_time: u64) {\n"
            "  verification\n"
            "    require current_time < offer.expires_at, \"offer expired\"\n"
            "    consume offer\n"
            "}"
        ),
    ),
    Pattern(
        id="enum-state-machine",
        principle="Use `enum` + `flow` for compiler-validated state transitions.",
        do="Declare `flow T.f { A -> B; }` and `transition x.f: A -> y.f: B`.",
        good_snippet=(
            "module d::x\n"
            "enum OrderStatus { Open, Filled, Cancelled }\n"
            "receipt Order has create, consume, replace { status: OrderStatus, amount: u64 }\n"
            "flow Order.status {\n"
            "  Open -> Filled;\n"
            "  Open -> Cancelled;\n"
            "}\n"
            "action fill_order(ord: Order) -> filled: Order {\n"
            "  transition ord.status: Open -> filled.status: Filled\n"
            "  verification\n"
            "    require ord.amount > 0, \"empty order\"\n"
            "    consume ord\n"
            "    create filled = Order { status: OrderStatus::Filled, amount: ord.amount }\n"
            "}"
        ),
        bad_snippet=(
            "module d::x\n"
            "enum OrderStatus { Open, Filled, Cancelled }\n"
            "receipt Order has create, consume, replace { status: OrderStatus, amount: u64 }\n"
            "flow Order.status {\n"
            "  Open -> Filled;\n"
            "}\n"
            "action cancel_order(ord: Order) -> cancelled: Order {\n"
            "  transition ord.status: Open -> cancelled.status: Cancelled\n"
            "  verification\n"
            "    consume ord\n"
            "    create cancelled = Order { status: OrderStatus::Cancelled, amount: ord.amount }\n"
            "}"
        ),
        bad_expect="is not declared",
    ),
    Pattern(
        id="read-ref-authority",
        principle="Read shared cells via `read_ref`; never consume them.",
        do="Add `read_ref`; declare `read cfg: Config`; locks use `lock_args`.",
        good_snippet=(
            "module d::x\n"
            "resource Config has store, create, read_ref { threshold: u64 }\n"
            "resource Token has store, create, consume { amount: u64 }\n"
            "action guarded_transfer(read cfg: Config, tok: Token, to: Address) -> n: Token {\n"
            "  verification\n"
            "    require tok.amount >= cfg.threshold, \"below threshold\"\n"
            "    consume tok\n"
            "    create n = Token { amount: tok.amount } with_lock(to)\n"
            "}\n"
            "lock owner_lock(lock_args owner: Address) {\n"
            "  verification require true\n"
            "}"
        ),
    ),
    Pattern(
        id="multisig-threshold",
        principle="Store the threshold in the wallet resource, not as a const.",
        do="Store `threshold: u8`; require sigs.len() >= wallet.threshold.",
        good_snippet=(
            "module d::x\n"
            "resource Wallet has store, create, replace { signers: Vec<Address>, threshold: u8, nonce: u64 }\n"
            "action create_wallet(signers: Vec<Address>, threshold: u8) -> w: Wallet {\n"
            "  verification\n"
            "    require signers.len() >= threshold as usize, \"threshold too high\"\n"
            "    require threshold >= 1, \"zero threshold\"\n"
            "    create w = Wallet { signers, threshold, nonce: 0 }\n"
            "}"
        ),
    ),
    Pattern(
        id="no-account-balances",
        principle="CKB has no global balances — every asset is a cell.",
        do="Consume input, create output `with_lock(to)`. No global maps.",
        good_snippet=(
            "module d::x\n"
            "resource Token has store, create, consume { amount: u64, symbol: [u8; 8] }\n"
            "action merge(a: Token, b: Token, to: Address) -> merged: Token {\n"
            "  verification\n"
            "    require a.symbol == b.symbol, \"symbol mismatch\"\n"
            "    let total = a.amount + b.amount\n"
            "    consume a\n"
            "    consume b\n"
            "    create merged = Token { amount: total, symbol: a.symbol } with_lock(to)\n"
            "}"
        ),
    ),
    Pattern(
        id="named-output-transitions",
        principle="`transition x -> y` links input to a named output.",
        do="`transition x -> y` — `y` is the named output slot.",
        good_snippet=(
            "module d::x\n"
            "resource Counter has store, create, replace { count: u64 }\n"
            "action increment(before: Counter) -> after: Counter {\n"
            "  transition before -> after\n"
            "  verification\n"
            "    require after.count == before.count + 1, \"count wrong\"\n"
            "}"
        ),
        bad_snippet=(
            "module d::x\n"
            "resource Counter has store, create, replace { count: u64 }\n"
            "action bad_update(before: Counter, after: Counter) {\n"
            "  verification\n"
            "    require after.count == before.count + 1, \"count wrong\"\n"
            "}"
        ),
        bad_expect="linear resource",
    ),
)


def design_notes() -> str:
    lines = ["CKB Cell-model design rules (decisions the compiler can't teach):"]
    for p in DESIGN_PATTERNS:
        lines.append(f"- {p.principle}")
        lines.append(f"    do: {p.do}")
    return "\n".join(lines)
