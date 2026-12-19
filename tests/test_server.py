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
        out = server.cellc_check_source(source="module x", target_profile="ckb")
    run.assert_called_once_with(source="module x", target_profile="ckb")
    assert out["ok"] is False
    assert out["diagnostics"][0]["code"] == "E1"


def test_cellc_check_no_entry_action_param():
    import inspect
    sig = inspect.signature(server.cellc_check_source)
    assert "entry_action" not in sig.parameters


def test_cellc_metadata_calls_run_inspect():
    fake = CellcResult(exit_code=0, stdout="", stderr="", data={"compiler_version": "0.20.0-rc.2"})
    with mock.patch.object(server, "run_inspect", return_value=fake) as run:
        out = server.cellc_metadata_source(source="module x", target_profile="ckb")
    run.assert_called_once_with("metadata", source="module x", target_profile="ckb")
    assert "compiler_version" in out


def test_cellc_constraints_calls_run_inspect():
    fake = CellcResult(exit_code=0, stdout="", stderr="", data={"target_profile": "ckb", "status": "warn"})
    with mock.patch.object(server, "run_inspect", return_value=fake) as run:
        out = server.cellc_constraints_source(source="module x", target_profile="ckb")
    run.assert_called_once_with("constraints", source="module x", target_profile="ckb")
    assert "target_profile" in out


def test_cellc_get_example_error_has_full_shape():
    out = server.cellc_get_example(name="../bad")
    assert out["ok"] is False
    assert out["tool_error"] is True
    assert out["exit_code"] == -1
    assert "stderr" in out


def test_cellc_certify_calls_run_certify(tmp_path, monkeypatch):
    monkeypatch.setenv("CELLC_CERTIFY_ROOT", str(tmp_path))
    (tmp_path / "pkg").mkdir()
    fake = CellcResult(exit_code=0, stdout="", stderr="", data={"status": "passed"})
    with mock.patch.object(server, "run_certify", return_value=fake) as run:
        out = server.cellc_certify(cwd=str(tmp_path / "pkg"), full=True)
    run.assert_called_once_with(
        plugin="novaseal-profile-v0", cwd=str((tmp_path / "pkg").resolve()), repo_root=None,
        report=None, require_production=False,
    )
    assert out["status"] == "passed"


def test_cellc_certify_tool_error_when_no_json(tmp_path, monkeypatch):
    monkeypatch.setenv("CELLC_CERTIFY_ROOT", str(tmp_path))
    fake = CellcResult(exit_code=1, stdout="", stderr="error: failed to read TOML", data=None)
    with mock.patch.object(server, "run_certify", return_value=fake):
        out = server.cellc_certify(cwd=str(tmp_path))
    assert out["tool_error"] is True


def test_removed_tools_are_gone():
    for name in ("cellc_check", "cellc_metadata", "cellc_constraints",
                 "cellc_explain", "cellc_language_reference"):
        assert not hasattr(server, name), name


def test_registered_tool_names_exact():
    import asyncio
    names = {t.name for t in asyncio.run(server.mcp.list_tools())}
    assert names == {"cellc_check_source", "cellc_metadata_source", "cellc_constraints_source",
                     "cellc_design_notes", "cellc_list_examples", "cellc_get_example",
                     "cellc_certify"}


def test_source_tools_take_no_path():
    import inspect
    for fn in (server.cellc_check_source, server.cellc_metadata_source,
               server.cellc_constraints_source):
        assert "path" not in inspect.signature(fn).parameters


@pytest.mark.parametrize("src", ["", "   \n\t"])
def test_empty_source_is_tool_error(src):
    for fn in (server.cellc_check_source, server.cellc_metadata_source,
               server.cellc_constraints_source):
        out = fn(source=src)
        assert out["tool_error"] is True and out["stderr"] == "source is empty"



# ---- certify is confined to CELLC_CERTIFY_ROOT ----

def _certify_refused(**kwargs):
    with mock.patch.object(server, "run_certify") as run:
        out = server.cellc_certify(**kwargs)
    run.assert_not_called()
    assert out["tool_error"] is True and out["ok"] is False
    return out


@pytest.mark.parametrize("field", ["cwd", "repo_root", "report"])
def test_certify_refuses_paths_outside_the_root(tmp_path, monkeypatch, field):
    root = tmp_path / "root"
    root.mkdir()
    monkeypatch.setenv("CELLC_CERTIFY_ROOT", str(root))
    for outside in ("/etc", str(tmp_path), "../escape", str(root / ".." / "x")):
        out = _certify_refused(**{field: outside})
        assert "CELLC_CERTIFY_ROOT" in out["stderr"] and field in out["stderr"]


def test_certify_refuses_a_symlink_out_of_the_root(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    (root / "link").symlink_to(tmp_path)
    monkeypatch.setenv("CELLC_CERTIFY_ROOT", str(root))
    _certify_refused(cwd=str(root / "link"))


def test_certify_resolves_relative_paths_from_the_root(tmp_path, monkeypatch):
    (tmp_path / "proposals" / "novaseal").mkdir(parents=True)
    monkeypatch.setenv("CELLC_CERTIFY_ROOT", str(tmp_path))
    fake = CellcResult(exit_code=0, stdout="", stderr="", data={"status": "passed"})
    with mock.patch.object(server, "run_certify", return_value=fake) as run:
        server.cellc_certify(cwd="proposals/novaseal", report="target/r.json")
    kwargs = run.call_args.kwargs
    assert kwargs["cwd"] == str((tmp_path / "proposals" / "novaseal").resolve())
    assert kwargs["report"] == str((tmp_path / "target" / "r.json").resolve())


def test_certify_without_cwd_runs_in_the_root_not_the_server_dir(tmp_path, monkeypatch):
    # cellc writes target/ under its working directory.
    monkeypatch.setenv("CELLC_CERTIFY_ROOT", str(tmp_path))
    fake = CellcResult(exit_code=0, stdout="", stderr="", data={"status": "passed"})
    with mock.patch.object(server, "run_certify", return_value=fake) as run:
        server.cellc_certify()
    assert run.call_args.kwargs["cwd"] == str(tmp_path.resolve())


def test_certify_root_defaults_to_the_cellscript_checkout(tmp_path, monkeypatch):
    monkeypatch.delenv("CELLC_CERTIFY_ROOT", raising=False)
    monkeypatch.setenv("CELLSCRIPT_REPO", str(tmp_path))
    out = _certify_refused(cwd="/etc")
    assert str(tmp_path.resolve()) in out["stderr"]


def test_certify_refuses_an_unknown_plugin(tmp_path, monkeypatch):
    monkeypatch.setenv("CELLC_CERTIFY_ROOT", str(tmp_path))
    out = _certify_refused(plugin="--help")
    assert "novaseal-profile-v0" in out["stderr"]
