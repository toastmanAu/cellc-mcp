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


_NAMES_CAP = 10


def _extract_name(item: object) -> str | None:
    """Return the identifying field from a dict element, or None."""
    if not isinstance(item, dict):
        return None
    name = item.get("name")
    if name is not None:
        return str(name)
    code = item.get("code")
    if code is not None:
        return str(code)
    return None


def _generic_summary(data: dict) -> dict:
    """Top-level scalars kept; arrays reduced to <key>_count (+ <key>_names for
    lists of dicts that have a 'name' or 'code' field, capped at 10); dicts to
    <key>_keys."""
    out: dict = {}
    for key, value in data.items():
        if isinstance(value, list):
            out[f"{key}_count"] = len(value)
            names = [n for item in value[:_NAMES_CAP] if (n := _extract_name(item)) is not None]
            if names:
                out[f"{key}_names"] = names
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


def _is_error_envelope(result: CellcResult) -> bool:
    """cellc 0.40 reports a command that could not run as JSON on stdout
    (exit != 0, a `category` and `diagnostics`), not as a plain stderr line."""
    data = result.data
    return (
        result.exit_code != 0
        and isinstance(data, dict)
        and "category" in data
        and isinstance(data.get("diagnostics"), list)
        and not _REPORT_KEYS.intersection(data)
    )


# A failed certification run merges its report into the error envelope; these
# keys mean the plugin ran and produced one.
_REPORT_KEYS = frozenset({"schema", "checks", "failed_dimensions", "certification_level"})


def _envelope_error(result: CellcResult) -> dict:
    messages = [
        str(d.get("message", "")) for d in result.data["diagnostics"] if isinstance(d, dict)
    ]
    return {
        "ok": False,
        "tool_error": True,
        "exit_code": result.exit_code,
        "stderr": "\n".join(m for m in messages if m)[:_STDERR_CAP],
    }


def summarize_certify(result: CellcResult, *, full: bool = False) -> dict:
    if result.data is None:
        return tool_error(result)
    if _is_error_envelope(result):
        return _envelope_error(result)
    out = dict(result.data) if full else _generic_summary(result.data)
    if result.exit_code != 0:
        out["ok"] = False
    return out
