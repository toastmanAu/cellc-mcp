from __future__ import annotations

import os
import re
from pathlib import Path

def repo_root() -> Path:
    """The CellScript checkout: CELLSCRIPT_REPO, else ~/CellScript."""
    return Path(os.environ.get("CELLSCRIPT_REPO", str(Path.home() / "CellScript")))


def examples_dir() -> Path:
    return repo_root() / "examples"


_NAME = re.compile(r"[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*")


def _inside(path: Path, root: Path) -> bool:
    """True when `path` resolves (symlinks followed) to somewhere under `root`."""
    return path.resolve().is_relative_to(root.resolve())


def _first_line(cell: Path) -> str | None:
    try:
        with cell.open(encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    return line.strip()
    except OSError:
        return None
    return ""


def list_examples() -> list[dict]:
    """Every example under examples/, named by its path relative to
    examples/ without `.cell` (e.g. `finance/vault`)."""
    root = examples_dir()
    out: list[dict] = []
    for cell in sorted(root.rglob("*.cell")):
        if not cell.is_file() or not _inside(cell, root):
            continue
        summary = _first_line(cell)
        if summary is None:
            continue
        name = cell.relative_to(root).with_suffix("").as_posix()
        out.append({"name": name, "summary": summary})
    return sorted(out, key=lambda e: e["name"])


def get_example(name: str) -> str:
    if not _NAME.fullmatch(name):
        raise ValueError(f"invalid example name: {name!r}")
    root = examples_dir()
    target = root / f"{name}.cell"
    if not _inside(target, root):
        raise ValueError(f"example name escapes examples/: {name!r}")
    if not target.is_file():
        raise FileNotFoundError(f"no example named {name!r}")
    return target.read_text(encoding="utf-8")
