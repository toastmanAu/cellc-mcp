import json
from pathlib import Path

from cellc_mcp import format as fmt
from cellc_mcp.runner import CellcResult

FIXTURES = Path(__file__).parent / "fixtures"


def _result(data, exit_code=0, stderr=""):
    return CellcResult(exit_code=exit_code, stdout="", stderr=stderr, data=data)


def test_check_ok():
    out = fmt.summarize_check(_result({"status": "ok", "checked_targets": []}))
    assert out["ok"] is True
    assert out["diagnostics"] == []
    assert out["truncated"] == 0


def test_check_truncates_to_five():
    data = json.loads((FIXTURES / "check_failed.json").read_text())
    out = fmt.summarize_check(_result(data, exit_code=1))
    assert out["ok"] is False
    assert out["error_count"] == 6
    assert len(out["diagnostics"]) == fmt.MAX_DIAGS
    assert out["truncated"] == 1
    first = out["diagnostics"][0]
    assert first == {
        "code": "E0014", "severity": "error",
        "message": "mint overflow", "line": 12, "column": 5,
    }


def test_check_full_returns_all():
    data = json.loads((FIXTURES / "check_failed.json").read_text())
    out = fmt.summarize_check(_result(data, exit_code=1), full=True)
    assert len(out["diagnostics"]) == 6
    assert out["truncated"] == 0


def test_check_non_json_is_tool_error():
    out = fmt.summarize_check(_result(None, exit_code=101, stderr="panicked"))
    assert out["ok"] is False
    assert out["tool_error"] is True
    assert out["exit_code"] == 101
    assert "panicked" in out["stderr"]


def test_metadata_summary_counts_arrays():
    data = {"compiler_version": "0.20.0", "resources": [1, 2], "actions": [1, 2, 3]}
    out = fmt.summarize_metadata(_result(data))
    assert out["compiler_version"] == "0.20.0"
    assert out["resources_count"] == 2
    assert out["actions_count"] == 3
    assert "resources" not in out  # arrays summarized, not inlined


def test_metadata_full_returns_raw():
    data = {"resources": [1, 2], "nested": {"a": 1}}
    out = fmt.summarize_metadata(_result(data), full=True)
    assert out == data
