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


def test_metadata_summary_names_for_list_of_dicts():
    data = {
        "resources": [{"name": "Token", "foo": 1}, {"name": "Auth", "bar": 2}],
    }
    out = fmt.summarize_metadata(_result(data))
    assert out["resources_count"] == 2
    assert out["resources_names"] == ["Token", "Auth"]


def test_metadata_summary_scalars_list_has_no_names():
    data = {"tags": [1, 2]}
    out = fmt.summarize_metadata(_result(data))
    assert out["tags_count"] == 2
    assert "tags_names" not in out


def test_metadata_summary_names_uses_code_fallback():
    data = {
        "effects": [{"code": "TRANSFER"}, {"code": "MINT"}],
    }
    out = fmt.summarize_metadata(_result(data))
    assert out["effects_names"] == ["TRANSFER", "MINT"]


def test_metadata_summary_names_capped_at_ten():
    items = [{"name": f"R{i}"} for i in range(15)]
    data = {"resources": items}
    out = fmt.summarize_metadata(_result(data))
    assert out["resources_count"] == 15
    assert len(out["resources_names"]) == 10


def test_summarize_certify_full_returns_data():
    data = {"status": "passed", "gates": [1, 2, 3]}
    assert fmt.summarize_certify(_result(data), full=True) == data


def test_summarize_certify_terse_is_generic_summary():
    out = fmt.summarize_certify(_result({"status": "passed", "gates": [1, 2, 3]}))
    assert out["status"] == "passed"
    assert out["gates_count"] == 3


def test_summarize_certify_no_json_is_tool_error():
    out = fmt.summarize_certify(_result(None, exit_code=1, stderr="error: failed to read TOML"))
    assert out["tool_error"] is True


def test_summarize_certify_error_envelope_is_tool_error():
    # cellc 0.40 prints compile errors as JSON on stdout with exit 1. That is a
    # failure to run the plugin, not a certification report.
    envelope = {"category": "compilation", "diagnostic_count": 1,
                "diagnostics": [{"severity": "error", "message": "failed to read TOML 'x/Cell.toml'"}]}
    out = fmt.summarize_certify(_result(envelope, exit_code=1))
    assert out["tool_error"] is True
    assert out["ok"] is False
    assert "failed to read TOML" in out["stderr"]


def test_summarize_certify_failed_run_keeps_report():
    # 0.40 merges a failed certification's summary into the error envelope
    # (exit 1, category+diagnostics, plus schema/checks/...). That is a
    # report of a run that happened, not a failure to run the plugin.
    report = {"category": "certification", "diagnostic_count": 1,
              "diagnostics": [{"severity": "error", "message": "failed deterministic compiler checks"}],
              "schema": "novaseal-certification-v0", "checks": [{"name": "c1", "status": "failed"}],
              "failed_dimensions": ["compiler"], "certification_level": "none"}
    out = fmt.summarize_certify(_result(report, exit_code=1))
    assert out.get("tool_error") is not True
    assert out["ok"] is False
    assert out["failed_dimensions_count"] == 1
    full = fmt.summarize_certify(_result(report, exit_code=1), full=True)
    assert full["checks"] == report["checks"] and full["ok"] is False
