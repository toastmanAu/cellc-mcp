from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from . import format as fmt
from . import reference
from .runner import CellcError, CellcResult, run_cellc

mcp = FastMCP("cellc-mcp")


def _profile_args(target_profile: str | None, entry_action: str | None) -> list[str]:
    args: list[str] = []
    if target_profile:
        args += ["--target-profile", target_profile]
    if entry_action:
        args += ["--entry-action", entry_action]
    return args


def _guard_inputs(source: str | None, path: str | None) -> dict | None:
    if (source is None) == (path is None):
        return {
            "ok": False,
            "tool_error": True,
            "exit_code": -1,
            "stderr": "provide exactly one of 'source' or 'path'",
        }
    return None


def _run_or_error(subcommand, *, source, path, extra_args) -> CellcResult | dict:
    try:
        return run_cellc(subcommand, source=source, path=path, extra_args=extra_args)
    except CellcError as exc:
        return {"ok": False, "tool_error": True, "exit_code": -1, "stderr": str(exc)}


@mcp.tool()
def cellc_check(
    source: str | None = None,
    path: str | None = None,
    target_profile: str | None = None,
    entry_action: str | None = None,
    full: bool = False,
) -> dict:
    """Type-check a CellScript contract. Returns ok + diagnostics (terse, max 5; full=true for all)."""
    guard = _guard_inputs(source, path)
    if guard:
        return guard
    result = _run_or_error(
        "check", source=source, path=path,
        extra_args=_profile_args(target_profile, entry_action),
    )
    if isinstance(result, dict):
        return result
    return fmt.summarize_check(result, full=full)


@mcp.tool()
def cellc_explain(code: str) -> dict:
    """Explain a CellScript error code (e.g. E0014) with description and fix hint."""
    result = _run_or_error("explain", source=None, path=code, extra_args=None)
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
        "metadata", source=source, path=path,
        extra_args=_profile_args(target_profile, None),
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
        "constraints", source=source, path=path,
        extra_args=_profile_args(target_profile, None),
    )
    if isinstance(result, dict):
        return result
    return fmt.summarize_constraints(result, full=full)


@mcp.tool()
def cellc_language_reference() -> str:
    """The full CellScript language surface (keywords, effects, worked example)."""
    return reference.language_reference()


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
