import os
import subprocess
from unittest import mock

import pytest

from cellc_mcp import runner


# --- find_cellc ---

def _fake_cellc(tmp_path, version: str) -> str:
    fake = tmp_path / "cellc"
    fake.write_text(f"#!/bin/sh\necho 'cellc {version}'\n")
    fake.chmod(0o755)
    return str(fake)


def test_find_cellc_prefers_env(monkeypatch, tmp_path):
    fake = _fake_cellc(tmp_path, "0.33.0-alpha.2")
    monkeypatch.setenv("CELLC_BIN", fake)
    assert runner.find_cellc() == fake


@pytest.mark.parametrize("old", ["0.20.0", "0.32.9"])
def test_find_cellc_refuses_an_older_compiler(monkeypatch, tmp_path, old):
    # An older cellc compiles the pre-v17 language: valid source gets errors
    # that push a model to rewrite correct code into the old syntax.
    monkeypatch.setenv("CELLC_BIN", _fake_cellc(tmp_path, old))
    with pytest.raises(runner.CellcUnsupported) as exc:
        runner.find_cellc()
    assert old in str(exc.value) and "CELLC_BIN" in str(exc.value)


@pytest.mark.parametrize("ok", ["0.33.0-alpha.2", "0.33.0", "0.40.1", "1.0.0"])
def test_find_cellc_accepts_supported_versions(monkeypatch, tmp_path, ok):
    monkeypatch.setenv("CELLC_BIN", _fake_cellc(tmp_path, ok))
    assert runner.find_cellc().endswith("cellc")


def test_old_compiler_reaches_the_model_as_a_tool_error(monkeypatch, tmp_path):
    from cellc_mcp import server
    monkeypatch.setenv("CELLC_BIN", _fake_cellc(tmp_path, "0.20.0"))
    out = server.cellc_check_source(source="module d::x;\n")
    assert out["tool_error"] is True and "0.20.0" in out["stderr"]
    assert "needs cellc 0.33 or newer" in out["stderr"]


def test_find_cellc_missing_raises(monkeypatch):
    monkeypatch.delenv("CELLC_BIN", raising=False)
    monkeypatch.setattr(runner.shutil, "which", lambda _: None)
    with pytest.raises(runner.CellcNotFound):
        runner.find_cellc()


# --- run_check ---

def test_run_check_builds_package_and_argv(monkeypatch):
    monkeypatch.setattr(runner, "find_cellc", lambda: "/bin/cellc")
    captured = {}

    def _fake_run(argv, **kwargs):
        captured["argv"] = argv
        captured["cwd"] = kwargs.get("cwd")
        cwd = kwargs.get("cwd")
        # Package files must exist at call time
        assert cwd is not None
        assert os.path.isfile(os.path.join(cwd, "Cell.toml"))
        assert os.path.isfile(os.path.join(cwd, "src", "main.cell"))
        manifest = open(os.path.join(cwd, "Cell.toml"), encoding="utf-8").read()
        captured["manifest"] = manifest
        return subprocess.CompletedProcess(args=argv, returncode=0, stdout='{"status":"ok"}', stderr="")

    with mock.patch.object(runner.subprocess, "run", _fake_run):
        result = runner.run_check(source="module probe::x", timeout=5)

    assert captured["argv"] == ["/bin/cellc", "check", "--target-profile", "ckb", "--json"]
    # Temp dir cleaned up after call
    assert not os.path.exists(captured["cwd"])
    assert result.data == {"status": "ok"}
    assert result.exit_code == 0
    # cellc 0.40 refuses a manifest without an edition, and refuses '*'
    # (the default) as an incompatible compiler requirement.
    assert 'edition = "2027"' in captured["manifest"]
    assert 'cellscript_version = ">=0.33.0-alpha.2"' in captured["manifest"]


def test_run_check_non_json_stdout_leaves_data_none(monkeypatch):
    monkeypatch.setattr(runner, "find_cellc", lambda: "/bin/cellc")
    completed = subprocess.CompletedProcess(
        args=[], returncode=101, stdout="thread panicked", stderr="boom"
    )
    with mock.patch.object(runner.subprocess, "run", return_value=completed):
        result = runner.run_check(source="x", timeout=5)
    assert result.data is None
    assert result.exit_code == 101


def test_run_check_timeout_raises(monkeypatch):
    monkeypatch.setattr(runner, "find_cellc", lambda: "/bin/cellc")
    captured = {}

    def _raise(*a, **kwargs):
        captured["cwd"] = kwargs.get("cwd")
        raise subprocess.TimeoutExpired(cmd="cellc", timeout=1)

    with mock.patch.object(runner.subprocess, "run", _raise):
        with pytest.raises(runner.CellcTimeout):
            runner.run_check(source="x", timeout=1)

    # the synthesized package dir is cleaned up even when the call times out
    assert captured["cwd"] is not None
    assert not os.path.exists(captured["cwd"])




# --- run_inspect ---

def test_run_inspect_builds_argv_no_json(monkeypatch):
    monkeypatch.setattr(runner, "find_cellc", lambda: "/bin/cellc")
    captured = {}

    def _fake_run(argv, **kwargs):
        captured["argv"] = argv
        return subprocess.CompletedProcess(
            args=argv, returncode=0, stdout='{"metadata_schema_version": 43}', stderr=""
        )

    with mock.patch.object(runner.subprocess, "run", _fake_run):
        result = runner.run_inspect("metadata", source="module probe::x", timeout=5)

    argv = captured["argv"]
    assert argv[1] == "metadata"
    assert argv[2].endswith("/main.cell")
    assert "--target-profile" in argv
    assert "ckb" in argv
    assert "--json" not in argv
    assert result.data == {"metadata_schema_version": 43}
    # the isolated input dir is cleaned up after the call
    assert not os.path.exists(os.path.dirname(argv[2]))


def test_run_inspect_constraints_no_json(monkeypatch):
    monkeypatch.setattr(runner, "find_cellc", lambda: "/bin/cellc")
    captured = {}

    def _fake_run(argv, **kwargs):
        captured["argv"] = argv
        return subprocess.CompletedProcess(args=argv, returncode=0, stdout='{"target_profile":"ckb"}', stderr="")

    with mock.patch.object(runner.subprocess, "run", _fake_run):
        runner.run_inspect("constraints", source="module probe::x", timeout=5)

    assert captured["argv"][1] == "constraints"
    assert "--json" not in captured["argv"]


def test_run_inspect_timeout_raises(monkeypatch):
    monkeypatch.setattr(runner, "find_cellc", lambda: "/bin/cellc")

    def _raise(*a, **k):
        raise subprocess.TimeoutExpired(cmd="cellc", timeout=1)

    with mock.patch.object(runner.subprocess, "run", _raise):
        with pytest.raises(runner.CellcTimeout):
            runner.run_inspect("metadata", source="x", timeout=1)




# --- run_explain ---

def test_run_explain_builds_argv(monkeypatch):
    monkeypatch.setattr(runner, "find_cellc", lambda: "/bin/cellc")
    captured = {}

    def _fake_run(argv, **kwargs):
        captured["argv"] = argv
        return subprocess.CompletedProcess(args=argv, returncode=0, stdout='{"ecode":"E0014"}', stderr="")

    with mock.patch.object(runner.subprocess, "run", _fake_run):
        result = runner.run_explain("E0014", timeout=5)

    assert captured["argv"] == ["/bin/cellc", "explain", "E0014", "--json"]
    assert result.data == {"ecode": "E0014"}


def test_run_explain_non_json_leaves_data_none(monkeypatch):
    monkeypatch.setattr(runner, "find_cellc", lambda: "/bin/cellc")
    completed = subprocess.CompletedProcess(args=[], returncode=1, stdout="not json", stderr="")
    with mock.patch.object(runner.subprocess, "run", return_value=completed):
        result = runner.run_explain("E9999", timeout=5)
    assert result.data is None


def test_run_explain_timeout_raises(monkeypatch):
    monkeypatch.setattr(runner, "find_cellc", lambda: "/bin/cellc")

    def _raise(*a, **k):
        raise subprocess.TimeoutExpired(cmd="cellc", timeout=1)

    with mock.patch.object(runner.subprocess, "run", _raise):
        with pytest.raises(runner.CellcTimeout):
            runner.run_explain("E0014", timeout=1)


# --- run_certify (repo-level certification plugin; v0.20.0) ---

def test_run_certify_builds_argv(monkeypatch):
    monkeypatch.setattr(runner, "find_cellc", lambda: "/bin/cellc")
    captured = {}

    def _fake_run(argv, **kwargs):
        captured["argv"] = argv
        captured["cwd"] = kwargs.get("cwd")
        return subprocess.CompletedProcess(
            args=argv, returncode=0, stdout='{"status":"passed"}', stderr=""
        )

    with mock.patch.object(runner.subprocess, "run", _fake_run):
        result = runner.run_certify(
            plugin="novaseal-profile-v0", cwd="/repo", repo_root="/repo",
            require_production=True, timeout=5,
        )

    assert captured["argv"] == [
        "/bin/cellc", "certify", "--plugin", "novaseal-profile-v0", "--json",
        "--repo-root", "/repo", "--require-production",
    ]
    assert captured["cwd"] == "/repo"
    assert result.data == {"status": "passed"}


def test_run_certify_report_mode_omits_require_production(monkeypatch):
    monkeypatch.setattr(runner, "find_cellc", lambda: "/bin/cellc")
    captured = {}

    def _fake_run(argv, **kwargs):
        captured["argv"] = argv
        return subprocess.CompletedProcess(args=argv, returncode=0, stdout="{}", stderr="")

    with mock.patch.object(runner.subprocess, "run", _fake_run):
        runner.run_certify(report="/tmp/r.json", timeout=5)

    assert "--report" in captured["argv"]
    assert "/tmp/r.json" in captured["argv"]
    assert "--require-production" not in captured["argv"]


def test_runner_compiler_calls_have_no_path_param():
    import inspect
    assert "path" not in inspect.signature(runner.run_check).parameters
    assert "path" not in inspect.signature(runner.run_inspect).parameters
