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


def _parse_result(completed: subprocess.CompletedProcess) -> CellcResult:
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


def run_check(
    *,
    source: str | None = None,
    path: str | None = None,
    target_profile: str | None = "ckb",
    timeout: float | None = None,
) -> CellcResult:
    """Type-check a contract as a package. Exactly one of source/path required."""
    if (source is None) == (path is None):
        raise ValueError("exactly one of 'source' or 'path' must be provided")
    binary = find_cellc()
    timeout = timeout if timeout is not None else _default_timeout()
    profile = target_profile or "ckb"
    tmp_dir: str | None = None
    try:
        tmp_dir = tempfile.mkdtemp()
        with open(os.path.join(tmp_dir, "Cell.toml"), "w", encoding="utf-8") as f:
            f.write('[package]\nname = "probe"\nversion = "0.1.0"\n')
        src_dir = os.path.join(tmp_dir, "src")
        os.makedirs(src_dir)
        if source is not None:
            content = source
        else:
            with open(path, encoding="utf-8") as f:  # type: ignore[arg-type]
                content = f.read()
        with open(os.path.join(src_dir, "main.cell"), "w", encoding="utf-8") as f:
            f.write(content)
        argv = [binary, "check", "--target-profile", profile, "--json"]
        try:
            completed = subprocess.run(
                argv,
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=tmp_dir,
            )
        except subprocess.TimeoutExpired as exc:
            raise CellcTimeout(f"cellc check timed out after {timeout}s") from exc
        return _parse_result(completed)
    finally:
        if tmp_dir is not None:
            shutil.rmtree(tmp_dir, ignore_errors=True)


def run_inspect(
    subcommand: str,
    *,
    source: str | None = None,
    path: str | None = None,
    target_profile: str | None = "ckb",
    timeout: float | None = None,
) -> CellcResult:
    """Run metadata or constraints on a single file in an isolated temp dir.
    Exactly one of source/path required. NO --json (rejected by cellc)."""
    if (source is None) == (path is None):
        raise ValueError("exactly one of 'source' or 'path' must be provided")
    binary = find_cellc()
    timeout = timeout if timeout is not None else _default_timeout()
    profile = target_profile or "ckb"
    tmp_dir: str | None = None
    try:
        tmp_dir = tempfile.mkdtemp()
        if source is not None:
            content = source
        else:
            with open(path, encoding="utf-8") as f:  # type: ignore[arg-type]
                content = f.read()
        file_path = os.path.join(tmp_dir, "main.cell")
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(content)
        argv = [binary, subcommand, file_path, "--target-profile", profile]
        try:
            completed = subprocess.run(
                argv,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise CellcTimeout(f"cellc {subcommand} timed out after {timeout}s") from exc
        return _parse_result(completed)
    finally:
        if tmp_dir is not None:
            shutil.rmtree(tmp_dir, ignore_errors=True)


def run_certify(
    *,
    plugin: str = "novaseal-profile-v0",
    cwd: str | None = None,
    repo_root: str | None = None,
    report: str | None = None,
    require_production: bool = False,
    timeout: float | None = None,
) -> CellcResult:
    """Run a compiler-hosted certification plugin (v0.20.0+).

    Repo-level, not a single-file probe: `cwd` must contain the profile package
    (e.g. proposals/novaseal/...). `report` switches to verify-an-existing-report
    mode. Emits JSON; a missing package surfaces as data=None (-> tool_error)."""
    binary = find_cellc()
    timeout = timeout if timeout is not None else _default_timeout()
    argv = [binary, "certify", "--plugin", plugin, "--json"]
    if repo_root is not None:
        argv += ["--repo-root", repo_root]
    if report is not None:
        argv += ["--report", report]
    if require_production:
        argv.append("--require-production")
    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=cwd,
        )
    except subprocess.TimeoutExpired as exc:
        raise CellcTimeout(f"cellc certify timed out after {timeout}s") from exc
    return _parse_result(completed)


def run_explain(
    code: str,
    *,
    timeout: float | None = None,
) -> CellcResult:
    """Explain a CellScript error code. No temp files needed."""
    binary = find_cellc()
    timeout = timeout if timeout is not None else _default_timeout()
    argv = [binary, "explain", code, "--json"]
    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise CellcTimeout(f"cellc explain timed out after {timeout}s") from exc
    return _parse_result(completed)
