import pytest
from unittest import mock

from cellc_mcp import server
from cellc_mcp.runner import CellcResult


def _check_failed() -> CellcResult:
    return CellcResult(
        exit_code=1, stdout="", stderr="",
        data={
            "status": "failed", "error_count": 1, "warning_count": 0,
            "diagnostics": [{"message": "boom", "severity": "error", "code": "E1",
                             "span": {"line": 3, "column": 2}}],
        },
    )


def test_cellc_check_inline_source():
    with mock.patch.object(server, "run_check", return_value=_check_failed()) as run:
        out = server.cellc_check(source="module x", target_profile="ckb")
    run.assert_called_once_with(source="module x", target_profile="ckb")
    assert out["ok"] is False
    assert out["diagnostics"][0]["code"] == "E1"


def test_cellc_check_requires_one_input():
    out = server.cellc_check()
    assert out["tool_error"] is True
    assert "source" in out["stderr"]


def test_cellc_check_no_entry_action_param():
    import inspect
    sig = inspect.signature(server.cellc_check)
    assert "entry_action" not in sig.parameters


@pytest.mark.skip(reason="removed in Task 3")
def test_cellc_check_unreadable_path_returns_tool_error():
    # A caller-supplied path that cannot be read raises OSError inside the
    # runner; the tool must convert it to a tool_error dict, never propagate.
    out = server.cellc_check(path="/no/such/file/at/all.cell")
    assert out["tool_error"] is True
    assert out["ok"] is False
    assert out["exit_code"] == -1


def test_cellc_metadata_calls_run_inspect():
    fake = CellcResult(exit_code=0, stdout="", stderr="", data={"compiler_version": "0.20.0-rc.2"})
    with mock.patch.object(server, "run_inspect", return_value=fake) as run:
        out = server.cellc_metadata(source="module x", target_profile="ckb")
    run.assert_called_once_with("metadata", source="module x", target_profile="ckb")
    assert "compiler_version" in out


def test_cellc_constraints_calls_run_inspect():
    fake = CellcResult(exit_code=0, stdout="", stderr="", data={"target_profile": "ckb", "status": "warn"})
    with mock.patch.object(server, "run_inspect", return_value=fake) as run:
        out = server.cellc_constraints(source="module x", target_profile="ckb")
    run.assert_called_once_with("constraints", source="module x", target_profile="ckb")
    assert "target_profile" in out


def test_cellc_explain_passes_code():
    fake = CellcResult(exit_code=0, stdout="", stderr="", data={"ecode": "E0014", "description": "x"})
    with mock.patch.object(server, "run_explain", return_value=fake) as run:
        out = server.cellc_explain(code="E0014")
    run.assert_called_once_with("E0014")
    assert out["ecode"] == "E0014"


def test_language_reference_tool():
    assert "resource" in server.cellc_language_reference()


def test_cellc_get_example_error_has_full_shape():
    out = server.cellc_get_example(name="../bad")
    assert out["ok"] is False
    assert out["tool_error"] is True
    assert out["exit_code"] == -1
    assert "stderr" in out


def test_cellc_certify_calls_run_certify():
    fake = CellcResult(exit_code=0, stdout="", stderr="", data={"status": "passed"})
    with mock.patch.object(server, "run_certify", return_value=fake) as run:
        out = server.cellc_certify(cwd="/repo", full=True)
    run.assert_called_once_with(
        plugin="novaseal-profile-v0", cwd="/repo", repo_root=None,
        report=None, require_production=False,
    )
    assert out["status"] == "passed"


def test_cellc_certify_tool_error_when_no_json():
    fake = CellcResult(exit_code=1, stdout="", stderr="error: failed to read TOML", data=None)
    with mock.patch.object(server, "run_certify", return_value=fake):
        out = server.cellc_certify(cwd="/nope")
    assert out["tool_error"] is True
