import subprocess
from unittest import mock

import pytest

from cellc_mcp import runner


def test_find_cellc_prefers_env(monkeypatch, tmp_path):
    fake = tmp_path / "cellc"
    fake.write_text("")
    monkeypatch.setenv("CELLC_BIN", str(fake))
    assert runner.find_cellc() == str(fake)


def test_find_cellc_missing_raises(monkeypatch):
    monkeypatch.delenv("CELLC_BIN", raising=False)
    monkeypatch.setattr(runner.shutil, "which", lambda _: None)
    with pytest.raises(runner.CellcNotFound):
        runner.find_cellc()


def test_run_cellc_parses_json(monkeypatch):
    monkeypatch.setattr(runner, "find_cellc", lambda: "/bin/cellc")
    completed = subprocess.CompletedProcess(
        args=[], returncode=1, stdout='{"status": "failed"}', stderr=""
    )
    with mock.patch.object(runner.subprocess, "run", return_value=completed):
        result = runner.run_cellc("check", source="module x", timeout=5)
    assert result.exit_code == 1
    assert result.data == {"status": "failed"}


def test_run_cellc_non_json_leaves_data_none(monkeypatch):
    monkeypatch.setattr(runner, "find_cellc", lambda: "/bin/cellc")
    completed = subprocess.CompletedProcess(
        args=[], returncode=101, stdout="thread panicked", stderr="boom"
    )
    with mock.patch.object(runner.subprocess, "run", return_value=completed):
        result = runner.run_cellc("check", source="x", timeout=5)
    assert result.data is None
    assert result.exit_code == 101


def test_run_cellc_timeout_raises(monkeypatch):
    monkeypatch.setattr(runner, "find_cellc", lambda: "/bin/cellc")

    def _raise(*a, **k):
        raise subprocess.TimeoutExpired(cmd="cellc", timeout=1)

    with mock.patch.object(runner.subprocess, "run", _raise):
        with pytest.raises(runner.CellcTimeout):
            runner.run_cellc("check", source="x", timeout=1)
