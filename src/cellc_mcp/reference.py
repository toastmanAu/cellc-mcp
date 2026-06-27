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
            with cell.open(encoding="utf-8") as handle:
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
    return target.read_text(encoding="utf-8")
