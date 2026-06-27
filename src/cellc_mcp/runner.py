from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass


class CellcError(Exception):
    """Base error for cellc invocation problems."""


class CellcNotFound(CellcError):
    """The cellc binary could not be located."""


class CellcTimeout(CellcError):
    """cellc did not finish within the timeout."""


@dataclass
class CellcResult:
    exit_code: int
    stdout: str
    stderr: str
    data: dict | None


def find_cellc() -> str:
    env = os.environ.get("CELLC_BIN")
    if env:
        return env
    found = shutil.which("cellc")
    if not found:
        raise CellcNotFound(
            "cellc not found: set CELLC_BIN or install it "
            "(cd ~/CellScript && cargo install --path .)"
        )
    return found


def _default_timeout() -> float:
    return float(os.environ.get("CELLC_TIMEOUT", "30"))


def run_cellc(
    subcommand: str,
    *,
    source: str | None = None,
    path: str | None = None,
    extra_args: list[str] | None = None,
    timeout: float | None = None,
) -> CellcResult:
    if (source is None) == (path is None):
        raise ValueError("exactly one of 'source' or 'path' must be provided")
    binary = find_cellc()
    timeout = timeout if timeout is not None else _default_timeout()
    tmp: str | None = None
    try:
        if source is not None:
            handle = tempfile.NamedTemporaryFile(
                mode="w", suffix=".cell", delete=False, encoding="utf-8"
            )
            handle.write(source)
            handle.close()
            target = tmp = handle.name
        else:
            target = path  # type: ignore[assignment]
        argv = [binary, subcommand, target, *(extra_args or []), "--json"]
        try:
            completed = subprocess.run(
                argv,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise CellcTimeout(f"cellc {subcommand} timed out after {timeout}s") from exc
        try:
            data = json.loads(completed.stdout)
            if not isinstance(data, dict):
                data = None
        except (json.JSONDecodeError, ValueError):
            data = None
        return CellcResult(
            exit_code=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
            data=data,
        )
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass
