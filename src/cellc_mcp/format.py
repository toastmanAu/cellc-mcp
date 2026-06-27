from __future__ import annotations

from .runner import CellcResult

MAX_DIAGS = 5
_STDERR_CAP = 2000


def tool_error(result: CellcResult) -> dict:
    return {
        "ok": False,
        "tool_error": True,
        "exit_code": result.exit_code,
        "stderr": (result.stderr or result.stdout or "")[:_STDERR_CAP],
    }


def summarize_check(result: CellcResult, *, full: bool = False) -> dict:
    if result.data is None:
        return tool_error(result)
    data = result.data
    diags = data.get("diagnostics") or []
    shown = diags if full else diags[:MAX_DIAGS]
    truncated = 0 if full else max(0, len(diags) - len(shown))
    return {
        "ok": data.get("status") == "ok",
        "error_count": data.get(
            "error_count",
            sum(1 for d in diags if d.get("severity") == "error"),
        ),
        "warning_count": data.get("warning_count", 0),
        "diagnostics": [
            {
                "code": d.get("code"),
                "severity": d.get("severity"),
                "message": d.get("message"),
                "line": (d.get("span") or {}).get("line"),
                "column": (d.get("span") or {}).get("column"),
            }
            for d in shown
        ],
        "truncated": truncated,
    }


def _generic_summary(data: dict) -> dict:
    """Top-level scalars kept; arrays reduced to <key>_count; objects to <key>_keys."""
    out: dict = {}
    for key, value in data.items():
        if isinstance(value, list):
            out[f"{key}_count"] = len(value)
        elif isinstance(value, dict):
            out[f"{key}_keys"] = sorted(value.keys())
        else:
            out[key] = value
    return out


def summarize_metadata(result: CellcResult, *, full: bool = False) -> dict:
    if result.data is None:
        return tool_error(result)
    return result.data if full else _generic_summary(result.data)


def summarize_constraints(result: CellcResult, *, full: bool = False) -> dict:
    if result.data is None:
        return tool_error(result)
    return result.data if full else _generic_summary(result.data)
