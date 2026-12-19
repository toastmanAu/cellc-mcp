import json
from unittest import mock

import pytest

from cellc_mcp import web
from cellc_mcp.runner import CellcResult, CellcNotFound


def _check_failed() -> CellcResult:
    return CellcResult(
        exit_code=1, stdout="", stderr="",
        data={
            "status": "failed", "error_count": 1, "warning_count": 0,
            "diagnostics": [{"message": "boom", "severity": "error", "code": "E1",
                             "span": {"line": 3, "column": 2}}],
        },
    )


# ---- Task 1: validation glue ----

def test_validate_check_summarizes_full():
    with mock.patch.object(web, "run_check", return_value=_check_failed()) as run:
        out = web.validate_check("module x")
    run.assert_called_once_with(source="module x", target_profile="ckb")
    assert out["ok"] is False
    assert out["diagnostics"][0]["code"] == "E1"
    assert out["diagnostics"][0]["line"] == 3


def test_validate_metadata_calls_run_inspect():
    fake = CellcResult(exit_code=0, stdout="", stderr="", data={"compiler_version": "0.20.0"})
    with mock.patch.object(web, "run_inspect", return_value=fake) as run:
        out = web.validate_metadata("module x")
    run.assert_called_once_with("metadata", source="module x", target_profile="ckb")
    assert out["compiler_version"] == "0.20.0"


def test_validate_constraints_calls_run_inspect():
    fake = CellcResult(exit_code=0, stdout="", stderr="", data={"obligations": []})
    with mock.patch.object(web, "run_inspect", return_value=fake) as run:
        out = web.validate_constraints("module x")
    run.assert_called_once_with("constraints", source="module x", target_profile="ckb")
    # full=True returns the raw compiler data, not the terse _generic_summary
    assert out == {"obligations": []}


def test_explain_wraps_data():
    fake = CellcResult(exit_code=0, stdout="", stderr="", data={"code": "E1", "title": "boom"})
    with mock.patch.object(web, "run_explain", return_value=fake):
        out = web.explain("E1")
    assert out == {"data": {"code": "E1", "title": "boom"}}


def test_run_or_error_converts_cellc_not_found():
    def boom(*a, **k):
        raise CellcNotFound("cellc not found: set CELLC_BIN")
    with mock.patch.object(web, "run_check", side_effect=boom):
        out = web.validate_check("module x")
    assert out["tool_error"] is True
    assert out["ok"] is False
    assert "cellc not found" in out["stderr"]


# ---- Task 2: request dispatcher ----

def test_handle_check_route():
    with mock.patch.object(web, "run_check", return_value=_check_failed()):
        status, ctype, body = web.handle("POST", "/api/check", b'{"source":"module x"}')
    assert status == 200
    assert ctype == "application/json"
    assert json.loads(body)["diagnostics"][0]["code"] == "E1"


def test_handle_check_bad_json():
    status, _ctype, body = web.handle("POST", "/api/check", b"not json")
    assert status == 400
    assert "error" in json.loads(body)


def test_handle_check_missing_source():
    status, _ctype, body = web.handle("POST", "/api/check", b'{"nope":1}')
    assert status == 400
    assert "error" in json.loads(body)


def test_handle_explain_route():
    fake = CellcResult(exit_code=0, stdout="", stderr="", data={"code": "E1"})
    with mock.patch.object(web, "run_explain", return_value=fake):
        status, _ctype, body = web.handle("GET", "/api/explain?code=E1", b"")
    assert status == 200
    assert json.loads(body)["data"]["code"] == "E1"


def test_handle_explain_missing_code():
    status, _ctype, body = web.handle("GET", "/api/explain", b"")
    assert status == 400


def test_handle_unknown_path_404():
    status, _ctype, body = web.handle("GET", "/nope", b"")
    assert status == 404
    assert "error" in json.loads(body)


# ---- Task 3: server guard ----

def test_serve_rejects_non_loopback_host():
    with pytest.raises(ValueError, match="loopback"):
        web.serve(host="0.0.0.0", port=8765)


# ---- Task 4: UI served at / ----

def test_index_has_title():
    status, ctype, body = web.handle("GET", "/", b"")
    assert status == 200
    assert ctype.startswith("text/html")
    assert b"cellc validate" in body
