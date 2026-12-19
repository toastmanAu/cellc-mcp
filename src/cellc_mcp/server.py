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
    run_inspect,
)

mcp = FastMCP("cellc-mcp")


_EMPTY_SOURCE = {
    "ok": False,
    "tool_error": True,
    "exit_code": -1,
    "stderr": "source is empty",
}


def _run_or_error(fn, *args, **kwargs) -> CellcResult | dict:
    try:
        return fn(*args, **kwargs)
    except (CellcError, ValueError, OSError) as exc:
        # CellcError: binary missing/timeout. OSError: temp-dir I/O. None of
        # these may escape to the MCP layer — convert to the standard tool_error.
        return {"ok": False, "tool_error": True, "exit_code": -1, "stderr": str(exc)}


_UPSTREAM_NOTE = (
    " Source string only; for files or packages use cellscript-mcp's "
    "cellscript_check / cellscript_metadata / cellscript_constraints."
)


@mcp.tool(description=(
    "Type-check a CellScript source string. Returns ok + diagnostics "
    "(terse, max 5; full=true for all)." + _UPSTREAM_NOTE
))
def cellc_check_source(source: str, target_profile: str | None = None, full: bool = False) -> dict:
    if not source.strip():
        return dict(_EMPTY_SOURCE)
    result = _run_or_error(run_check, source=source, target_profile=target_profile or "ckb")
    if isinstance(result, dict):
        return result
    return fmt.summarize_check(result, full=full)


@mcp.tool(description=(
    "Compiler-emitted metadata for a CellScript source string: resources, "
    "actions, effects, obligations. Summary by default." + _UPSTREAM_NOTE
))
def cellc_metadata_source(source: str, target_profile: str | None = None, full: bool = False) -> dict:
    if not source.strip():
        return dict(_EMPTY_SOURCE)
    result = _run_or_error(
        run_inspect, "metadata", source=source, target_profile=target_profile or "ckb"
    )
    if isinstance(result, dict):
        return result
    return fmt.summarize_metadata(result, full=full)


@mcp.tool(description=(
    "Verifier obligations + runtime-error registry for a CellScript source "
    "string. Summary by default." + _UPSTREAM_NOTE
))
def cellc_constraints_source(source: str, target_profile: str | None = None, full: bool = False) -> dict:
    if not source.strip():
        return dict(_EMPTY_SOURCE)
    result = _run_or_error(
        run_inspect, "constraints", source=source, target_profile=target_profile or "ckb"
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
def cellc_design_notes() -> str:
    """CKB Cell-model design rules (modeling decisions the compiler can't teach):
    when to use const vs fields, resource vs receipt, value conservation, authority
    cells, time-as-data, etc. For the grammar, use cellscript-mcp's
    cellscript_docs_topic (topic language-basics)."""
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
