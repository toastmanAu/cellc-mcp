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
        id='addresses-not-const',
        principle='No Address literal syntax — addresses are params/lock_args/witness.',
        do='Take the recipient as `witness to: Address`; in a `lock`, read it from `lock_args`.',
        dont='`const TREASURY: Address = 0x...` — there is no address literal syntax.',
        good_snippet=(
            'module d::x;\n'
            'pub resource Token has store, create, consume {\n'
            '    amount: u64,\n'
            '}\n'
            'pub action transfer(input tok: Token, witness to: Address, output n: Token) {\n'
            '    consume tok;\n'
            '    create n = Token { amount: tok.amount } with_lock(to)\n'
            '}\n'
        ),
        bad_snippet=(
            'module d::x;\n'
            'pub const T: Address = 0x1234;\n'
            'pub resource Token has store, create, consume {\n'
            '    amount: u64,\n'
            '}\n'
        ),
        bad_expect='expected Address',
    ),
    Pattern(
        id='const-scalars-only',
        principle='`const` is for scalars: caps, rates, periods.',
        do='`pub const MAX_SUPPLY: u64 = 10000;`; compare with `require`.',
        dont="Don't put addresses, deadlines, or per-instance state in a const.",
        good_snippet=(
            'module d::x;\n'
            'pub const MAX_SUPPLY: u64 = 10000;\n'
            'pub resource Token has store, create, consume {\n'
            '    amount: u64,\n'
            '}\n'
        ),
    ),
    Pattern(
        id='resource-claim-struct-enum',
        principle='Pick the right type: resource, claimable resource, struct, enum.',
        do='`resource`=asset; `resource ... claim_to(T)`=claimable right (`receipt` is gone); `struct`=data; `enum`=state.',
        good_snippet=(
            'module d::x;\n'
            'pub enum Status {\n'
            '    Active,\n'
            '    Closed,\n'
            '}\n'
            'pub struct Meta {\n'
            '    name: String,\n'
            '}\n'
            'pub resource Coin has store, create, consume {\n'
            '    amount: u64,\n'
            '}\n'
            'pub resource Asset has store, create, consume {\n'
            '    meta: Meta,\n'
            '    status: Status,\n'
            '    amount: u64,\n'
            '}\n'
            'pub resource Voucher has create, consume, burn claim_to(Coin) {\n'
            '    amount: u64,\n'
            '    holder: Address,\n'
            '}\n'
            'pub action issue_voucher(witness amount: u64, witness holder: Address, output v: Voucher) {\n'
            '    require (amount > 0), "zero";\n'
            '    create v = Voucher { amount, holder } with_lock(holder)\n'
            '}\n'
        ),
        bad_snippet=(
            'module d::x;\n'
            'receipt Claim has create, consume {\n'
            '    amount: u64,\n'
            '}\n'
        ),
        bad_expect='claim_to',
    ),
    Pattern(
        id='with-lock-owner',
        principle='Set ownership with `with_lock(addr)`; never hard-code it.',
        do='`create n = Token { amount } with_lock(to)` — `to` is a `witness` param.',
        good_snippet=(
            'module d::x;\n'
            'pub resource Token has store, create, consume {\n'
            '    amount: u64,\n'
            '}\n'
            'pub action transfer(input tok: Token, witness to: Address, output n: Token) {\n'
            '    consume tok;\n'
            '    create n = Token { amount: tok.amount } with_lock(to)\n'
            '}\n'
        ),
    ),
    Pattern(
        id='value-conservation',
        principle='Conserve: sum(outputs.amount) == sum(inputs.amount).',
        do='Compute remainder; create a change cell — math errors are silent.',
        good_snippet=(
            'module d::x;\n'
            'pub resource Token has store, create, consume {\n'
            '    amount: u64,\n'
            '}\n'
            'pub action split(input tok: Token, witness a_amt: u64, witness to_a: Address, witness to_b: Address,\n'
            'output a: Token, output b: Token) {\n'
            '    require (a_amt < tok.amount), "a too large";\n'
            '    let b_amt = tok.amount - a_amt;\n'
            '    consume tok;\n'
            '    create a = Token { amount: a_amt } with_lock(to_a);\n'
            '    create b = Token { amount: b_amt } with_lock(to_b)\n'
            '}\n'
        ),
    ),
    Pattern(
        id='supply-cap-authority',
        principle='Gate minting via MintAuthority, not a const alone.',
        do='Track `minted: u64`; require amount <= max_supply - minted (no overflow).',
        good_snippet=(
            'module d::x;\n'
            'pub const HARD_CAP: u64 = 21000000;\n'
            'pub resource MintAuthority has store, create, replace {\n'
            '    minted: u64,\n'
            '    max_supply: u64,\n'
            '}\n'
            'pub resource Token has store, create, consume {\n'
            '    amount: u64,\n'
            '}\n'
            'pub action mint(input auth_before: MintAuthority, witness to: Address, witness amount: u64,\n'
            'output auth_after: MintAuthority, output tok: Token) {\n'
            '    transition auth_before -> auth_after;\n'
            '    require (amount <= auth_before.max_supply - auth_before.minted), "cap exceeded";\n'
            '    require (auth_before.max_supply <= HARD_CAP), "above hard cap";\n'
            '    require (auth_after.max_supply == auth_before.max_supply);\n'
            '    require (auth_after.minted == auth_before.minted + amount);\n'
            '    create tok = Token { amount } with_lock(to)\n'
            '}\n'
        ),
    ),
    Pattern(
        id='time-as-field',
        principle='Deadlines and timepoints are resource fields, not consts.',
        do='A header dep proves only "at least this late": check now >= unlock_at; enforce a deadline with a since-gated refund path.',
        good_snippet=(
            'module d::x;\n'
            'pub resource Token has store, create, consume {\n'
            '    amount: u64,\n'
            '}\n'
            'pub resource Lockup has store, create, consume {\n'
            '    amount: u64,\n'
            '    unlock_at: u64,\n'
            '}\n'
            'pub action release(input lockup: Lockup, witness to: Address, output tok: Token) {\n'
            '    let now = ckb::epoch_number_to_u64(ckb::header_dep(0).epoch_number);\n'
            '    require (now >= lockup.unlock_at), "still locked";\n'
            '    consume lockup;\n'
            '    create tok = Token { amount: lockup.amount } with_lock(to)\n'
            '}\n'
        ),
    ),
    Pattern(
        id='enum-state-machine',
        principle='Use `enum` + `flow` for compiler-validated state transitions.',
        do='Declare `flow T.f { initial A; A -> B; }` and `transition x.f: A -> y.f: B;`.',
        good_snippet=(
            'module d::x;\n'
            'pub enum OrderStatus {\n'
            '    Open,\n'
            '    Filled,\n'
            '    Cancelled,\n'
            '}\n'
            'pub resource Order has store, create, consume, replace {\n'
            '    status: OrderStatus,\n'
            '    amount: u64,\n'
            '}\n'
            'flow Order.status {\n'
            '    initial Open;\n'
            '    terminal Filled;\n'
            '    terminal Cancelled;\n'
            '    Open -> Filled;\n'
            '    Open -> Cancelled;\n'
            '}\n'
            'pub action fill_order(input ord: Order, output filled: Order) {\n'
            '    transition ord.status: Open -> filled.status: Filled;\n'
            '    require (ord.amount > 0), "empty order";\n'
            '    require (filled.amount == ord.amount);\n'
            '}\n'
        ),
        bad_snippet=(
            'module d::x;\n'
            'pub enum OrderStatus {\n'
            '    Open,\n'
            '    Filled,\n'
            '    Cancelled,\n'
            '}\n'
            'pub resource Order has store, create, consume, replace {\n'
            '    status: OrderStatus,\n'
            '    amount: u64,\n'
            '}\n'
            'flow Order.status {\n'
            '    initial Open;\n'
            '    terminal Filled;\n'
            '    Open -> Filled;\n'
            '}\n'
            'pub action cancel_order(input ord: Order, output cancelled: Order) {\n'
            '    transition ord.status: Open -> cancelled.status: Cancelled;\n'
            '    require (cancelled.amount == ord.amount);\n'
            '}\n'
        ),
        bad_expect='is not declared',
    ),
    Pattern(
        id='read-ref-authority',
        principle='Read shared cells via `read_ref`; never consume them.',
        do='Give config `read_ref`; take it as `read cfg: Config`, never `input`.',
        good_snippet=(
            'module d::x;\n'
            'pub resource Config has store, create, read_ref {\n'
            '    threshold: u64,\n'
            '}\n'
            'pub resource Token has store, create, consume {\n'
            '    amount: u64,\n'
            '}\n'
            'pub action guarded_transfer(read cfg: Config, input tok: Token, witness to: Address, output n: Token) {\n'
            '    require (tok.amount >= cfg.threshold), "below threshold";\n'
            '    consume tok;\n'
            '    create n = Token { amount: tok.amount } with_lock(to)\n'
            '}\n'
        ),
    ),
    Pattern(
        id='multisig-threshold',
        principle='Store the threshold in the wallet resource, not as a const.',
        do='Store `threshold: u8`; require signers.len() >= threshold as usize.',
        good_snippet=(
            'module d::x;\n'
            'pub resource Wallet has store, create, replace {\n'
            '    signers: Vec<Address>,\n'
            '    threshold: u8,\n'
            '    nonce: u64,\n'
            '}\n'
            'pub action create_wallet(witness signers: Vec<Address>, witness threshold: u8, witness owner: Address,\n'
            'output w: Wallet) {\n'
            '    require (threshold >= 1), "zero threshold";\n'
            '    require (signers.len() >= threshold as usize), "threshold too high";\n'
            '    create w = Wallet { signers, threshold, nonce: 0 } with_lock(owner)\n'
            '}\n'
        ),
    ),
    Pattern(
        id='no-account-balances',
        principle='CKB has no global balances — every asset is a cell.',
        do='Consume input, create output `with_lock(to)`. No global maps.',
        good_snippet=(
            'module d::x;\n'
            'pub resource Token has store, create, consume {\n'
            '    amount: u64,\n'
            '    symbol: [u8; 8],\n'
            '}\n'
            'pub action merge(input a: Token, input b: Token, witness to: Address, output merged: Token) {\n'
            '    require (a.symbol == b.symbol), "symbol mismatch";\n'
            '    let total = a.amount + b.amount;\n'
            '    consume a;\n'
            '    consume b;\n'
            '    create merged = Token { amount: total, symbol: a.symbol } with_lock(to)\n'
            '}\n'
        ),
    ),
    Pattern(
        id='named-output-transitions',
        principle='`transition x -> y;` links an input to a named output.',
        do='`x` is an `input` param, `y` an `output` param; both must be declared.',
        good_snippet=(
            'module d::x;\n'
            'pub resource Counter has store, create, replace {\n'
            '    count: u64,\n'
            '}\n'
            'pub action increment(input before: Counter, output after: Counter) {\n'
            '    transition before -> after;\n'
            '    require (after.count == before.count + 1), "count wrong";\n'
            '}\n'
        ),
        bad_snippet=(
            'module d::x;\n'
            'pub resource Counter has store, create, replace {\n'
            '    count: u64,\n'
            '}\n'
            'pub action bad_update(input before: Counter, input after: Counter) {\n'
            '    require (after.count == before.count + 1), "count wrong";\n'
            '}\n'
        ),
        bad_expect='linear resource',
    ),
)


def design_notes() -> str:
    lines = ["CKB Cell-model design rules (decisions the compiler can't teach):"]
    for p in DESIGN_PATTERNS:
        lines.append(f"- {p.principle}")
        lines.append(f"    do: {p.do}")
    return "\n".join(lines)
