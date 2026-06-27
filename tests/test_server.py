from unittest import mock

from cellc_mcp import server
from cellc_mcp.runner import CellcResult


def test_cellc_check_inline_source():
    fake = CellcResult(exit_code=1, stdout="", stderr="", data={
        "status": "failed", "error_count": 1, "warning_count": 0,
        "diagnostics": [{"message": "boom", "severity": "error", "code": "E1",
                         "span": {"line": 3, "column": 2}}],
    })
    with mock.patch.object(server, "run_cellc", return_value=fake) as run:
        out = server.cellc_check(source="module x", target_profile="ckb")
    run.assert_called_once()
    assert run.call_args.kwargs["source"] == "module x"
    assert run.call_args.kwargs["extra_args"] == ["--target-profile", "ckb"]
    assert out["ok"] is False
    assert out["diagnostics"][0]["code"] == "E1"


def test_cellc_explain_passes_code():
    fake = CellcResult(exit_code=0, stdout="", stderr="", data={"code": "E0014", "title": "x"})
    with mock.patch.object(server, "run_cellc", return_value=fake) as run:
        out = server.cellc_explain(code="E0014")
    assert run.call_args.args[0] == "explain"
    assert run.call_args.kwargs["path"] == "E0014"
    assert out["code"] == "E0014"


def test_cellc_check_requires_one_input():
    out = server.cellc_check()
    assert out["tool_error"] is True
    assert "source" in out["stderr"]


def test_language_reference_tool():
    assert "resource" in server.cellc_language_reference()


def test_cellc_get_example_error_has_full_shape():
    # "../bad" triggers the ValueError path in get_example (invalid name regex)
    out = server.cellc_get_example(name="../bad")
    assert out["ok"] is False
    assert out["tool_error"] is True
    assert out["exit_code"] == -1
    assert "stderr" in out
