from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from . import design
from . import format as fmt
from . import reference
from .runner import (
    CellcError,
    CellcResult,
    run_certify,
    run_check,
    run_explain,
    run_inspect,
)

mcp = FastMCP("cellc-mcp")


def _guard_inputs(source: str | None, path: str | None) -> dict | None:
    if (source is None) == (path is None):
        return {
            "ok": False,
            "tool_error": True,
            "exit_code": -1,
            "stderr": "provide exactly one of 'source' or 'path'",
        }
    return None


def _run_or_error(fn, *args, **kwargs) -> CellcResult | dict:
    try:
        return fn(*args, **kwargs)
    except (CellcError, ValueError, OSError) as exc:
        # CellcError: binary missing/timeout. ValueError: source/path guard.
        # OSError: a caller-supplied `path` that cannot be read. None of these
        # may escape to the MCP layer — convert to the standard tool_error dict.
        return {"ok": False, "tool_error": True, "exit_code": -1, "stderr": str(exc)}


@mcp.tool()
def cellc_check(
    source: str | None = None,
    path: str | None = None,
    target_profile: str | None = None,
    full: bool = False,
) -> dict:
    """Type-check a CellScript contract. Returns ok + diagnostics (terse, max 5; full=true for all)."""
    guard = _guard_inputs(source, path)
    if guard:
        return guard
    result = _run_or_error(
        run_check, source=source, path=path, target_profile=target_profile or "ckb"
    )
    if isinstance(result, dict):
        return result
    return fmt.summarize_check(result, full=full)


@mcp.tool()
def cellc_explain(code: str) -> dict:
    """Explain a CellScript error code (e.g. E0014) with description and fix hint."""
    result = _run_or_error(run_explain, code)
    if isinstance(result, dict):
        return result
    return result.data if result.data is not None else fmt.tool_error(result)


@mcp.tool()
def cellc_metadata(
    source: str | None = None,
    path: str | None = None,
    target_profile: str | None = None,
    full: bool = False,
) -> dict:
    """Compiler-emitted metadata: resources, actions, effects, obligations. Summary by default."""
    guard = _guard_inputs(source, path)
    if guard:
        return guard
    result = _run_or_error(
        run_inspect, "metadata", source=source, path=path, target_profile=target_profile or "ckb"
    )
    if isinstance(result, dict):
        return result
    return fmt.summarize_metadata(result, full=full)


@mcp.tool()
def cellc_constraints(
    source: str | None = None,
    path: str | None = None,
    target_profile: str | None = None,
    full: bool = False,
) -> dict:
    """Verifier obligations + runtime-error registry for a contract. Summary by default."""
    guard = _guard_inputs(source, path)
    if guard:
        return guard
    result = _run_or_error(
        run_inspect, "constraints", source=source, path=path, target_profile=target_profile or "ckb"
    )
    if isinstance(result, dict):
        return result
    return fmt.summarize_constraints(result, full=full)


@mcp.tool()
def cellc_certify(
    plugin: str = "novaseal-profile-v0",
    cwd: str | None = None,
    repo_root: str | None = None,
    report: str | None = None,
    require_production: bool = False,
    full: bool = False,
) -> dict:
    """Run a compiler-hosted certification plugin (currently novaseal-profile-v0).

    Repo-level, NOT a single-file probe: `cwd` must be a directory containing the
    profile package (e.g. proposals/novaseal/...). `repo_root` supplies Rust
    certification evidence; `report` verifies an existing report instead of
    regenerating; `require_production` demands external production attestations.
    Summary by default (full=true for the whole report)."""
    result = _run_or_error(
        run_certify,
        plugin=plugin,
        cwd=cwd,
        repo_root=repo_root,
        report=report,
        require_production=require_production,
    )
    if isinstance(result, dict):
        return result
    return fmt.summarize_certify(result, full=full)


@mcp.tool()
def cellc_language_reference() -> str:
    """The full CellScript language surface (keywords, effects, worked example)."""
    return reference.language_reference()


@mcp.tool()
def cellc_design_notes() -> str:
    """CKB Cell-model design rules (modeling decisions the compiler can't teach):
    when to use const vs fields, resource vs receipt, value conservation, authority
    cells, time-as-data, etc. Complements cellc_language_reference (grammar)."""
    return design.design_notes()


@mcp.tool()
def cellc_list_examples() -> list[dict] | dict:
    """List bundled example .cell contracts with one-line summaries."""
    try:
        return reference.list_examples()
    except Exception as exc:
        return {"ok": False, "tool_error": True, "exit_code": -1, "stderr": str(exc)}


@mcp.tool()
def cellc_get_example(name: str) -> dict:
    """Return one example .cell contract's source for few-shot grounding."""
    try:
        return {"name": name, "source": reference.get_example(name)}
    except (ValueError, FileNotFoundError) as exc:
        return {"ok": False, "tool_error": True, "exit_code": -1, "stderr": str(exc)}


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
