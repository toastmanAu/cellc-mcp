from __future__ import annotations

import functools
import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass


class CellcError(Exception):
    """Base error for cellc invocation problems."""


class CellcNotFound(CellcError):
    """The cellc binary could not be located."""


class CellcUnsupported(CellcError):
    """cellc is older than the source language this server targets."""


class CellcTimeout(CellcError):
    """cellc did not finish within the timeout."""


@dataclass
class CellcResult:
    exit_code: int
    stdout: str
    stderr: str
    data: dict | None


# authoring-v17 (CellScript branch 0.40) first shipped in cellc 0.33.
MIN_CELLC = (0, 33)


@functools.lru_cache(maxsize=8)
def _cellc_version(binary: str) -> str:
    """The version token from `cellc --version` (e.g. '0.33.0-alpha.2')."""
    try:
        completed = subprocess.run(
            [binary, "--version"], capture_output=True, text=True, timeout=10
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CellcError(f"could not run {binary} --version: {exc}") from exc
    words = completed.stdout.split()
    return words[-1] if words else ""


def _require_supported(binary: str) -> None:
    version = _cellc_version(binary)
    match = re.match(r"(\d+)\.(\d+)", version)
    if match is None or (int(match[1]), int(match[2])) < MIN_CELLC:
        raise CellcUnsupported(
            f"cellc at {binary} is version {version or 'unknown'}; cellc-mcp needs "
            f"cellc {MIN_CELLC[0]}.{MIN_CELLC[1]} or newer (CellScript branch 0.40). "
            "Set CELLC_BIN to the 0.40 build."
        )


def find_cellc() -> str:
    """Locate cellc (CELLC_BIN, else PATH) and refuse one too old for v17 source."""
    found = os.environ.get("CELLC_BIN") or shutil.which("cellc")
    if not found:
        raise CellcNotFound(
            "cellc not found: set CELLC_BIN or install it "
            "(cd ~/CellScript && cargo install --path .)"
        )
    _require_supported(found)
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


# cellc 0.40 refuses a manifest without an edition, and treats a missing
# cellscript_version ('*') as incompatible with the active compiler.
_PROBE_MANIFEST = (
    "[package]\n"
    'cellscript_version = ">=0.33.0-alpha.2"\n'
    'edition = "2027"\n'
    'name = "probe"\n'
    'version = "0.1.0"\n'
)


def _write_probe_package(tmp_dir: str, source: str) -> str:
    """Lay out a one-file package (Cell.toml + src/main.cell) and return the
    source path. The manifest matters even for single-file commands: cellc
    searches parent directories for a Cell.toml, so without one here a stray
    manifest above the temp dir (e.g. /tmp/Cell.toml) would be used instead."""
    with open(os.path.join(tmp_dir, "Cell.toml"), "w", encoding="utf-8") as f:
        f.write(_PROBE_MANIFEST)
    src_dir = os.path.join(tmp_dir, "src")
    os.makedirs(src_dir)
    main = os.path.join(src_dir, "main.cell")
    with open(main, "w", encoding="utf-8") as f:
        f.write(source)
    return main


def run_check(
    *,
    source: str,
    target_profile: str | None = "ckb",
    timeout: float | None = None,
) -> CellcResult:
    """Type-check a source string as a one-file package in a temp dir."""
    binary = find_cellc()
    timeout = timeout if timeout is not None else _default_timeout()
    profile = target_profile or "ckb"
    tmp_dir: str | None = None
    try:
        tmp_dir = tempfile.mkdtemp()
        _write_probe_package(tmp_dir, source)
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
    source: str,
    target_profile: str | None = "ckb",
    timeout: float | None = None,
) -> CellcResult:
    """Run metadata or constraints on a source string, laid out as a probe
    package in a temp dir (see _write_probe_package). These commands print
    JSON by default, so no --json flag is passed."""
    binary = find_cellc()
    timeout = timeout if timeout is not None else _default_timeout()
    profile = target_profile or "ckb"
    tmp_dir: str | None = None
    try:
        tmp_dir = tempfile.mkdtemp()
        file_path = _write_probe_package(tmp_dir, source)
        argv = [binary, subcommand, file_path, "--target-profile", profile]
        try:
            completed = subprocess.run(
                argv,
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=tmp_dir,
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
