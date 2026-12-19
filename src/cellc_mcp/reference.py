from __future__ import annotations

import os
import re
from pathlib import Path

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
