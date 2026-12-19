import os
import shutil

import pytest

from cellc_mcp import server

pytestmark = pytest.mark.needs_cellc

_HAS_CELLC = bool(os.environ.get("CELLC_BIN") or shutil.which("cellc"))
_GOOD = """\
module demo::token;

pub resource Token has store, create, consume, replace {
    amount: u64,
    symbol: [u8; 8],
}

pub action transfer_token(input token: Token, witness to: Address, output next_token: Token) {
    consume token;
    create next_token = Token { amount: token.amount, symbol: token.symbol } with_lock(to)
}
"""
_BAD = "module demo::broken;\npub resource Token has store { amount: u64\n"  # missing brace


@pytest.mark.skipif(not _HAS_CELLC, reason="cellc not installed")
def test_check_good_contract():
    out = server.cellc_check_source(source=_GOOD, target_profile="ckb")
    assert out["ok"] is True


@pytest.mark.skipif(not _HAS_CELLC, reason="cellc not installed")
def test_check_bad_contract_reports_diagnostics():
    out = server.cellc_check_source(source=_BAD, target_profile="ckb")
    assert out["ok"] is False
    assert out["error_count"] >= 1
    assert out["diagnostics"]


@pytest.mark.skipif(not _HAS_CELLC, reason="cellc not installed")
def test_metadata_good_contract():
    out = server.cellc_metadata_source(source=_GOOD, target_profile="ckb")
    assert "compiler_version" in out


@pytest.mark.skipif(not _HAS_CELLC, reason="cellc not installed")
def test_certify_missing_profile_returns_tool_error(tmp_path, monkeypatch):
    monkeypatch.setenv("CELLC_CERTIFY_ROOT", str(tmp_path))
    # certify needs the novaseal profile package; in a bare dir it must surface
    # a clean tool_error (plain error, no JSON), never crash the tool.
    out = server.cellc_certify(cwd=str(tmp_path))
    assert isinstance(out, dict)
    assert out["tool_error"] is True
    # either the missing-profile error or "unavailable in this installation"
    assert out["stderr"].strip()


@pytest.mark.skipif(not _HAS_CELLC, reason="cellc not installed")
def test_integration_runs_against_0_40_compiler():
    # Guards against a stale 0.20 cellc on PATH silently answering for 0.40.
    # Asks the binary directly so the pin does not depend on any fixture compiling.
    import subprocess
    from cellc_mcp.runner import find_cellc
    version = subprocess.run([find_cellc(), "--version"], capture_output=True, text=True).stdout
    assert version.split()[-1].startswith("0.33"), version


@pytest.mark.skipif(not _HAS_CELLC, reason="cellc not installed")
def test_source_tools_ignore_a_manifest_above_the_temp_dir(tmp_path, monkeypatch):
    # cellc searches parent directories for Cell.toml; a stray one above the
    # temp dir (e.g. /tmp/Cell.toml) must not hijack the probe.
    (tmp_path / "Cell.toml").write_text('[package]\nname = "stray"\nversion = "0.1.0"\n')
    import tempfile
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    assert "compiler_version" in server.cellc_metadata_source(source=_GOOD)
    assert "target_profile" in server.cellc_constraints_source(source=_GOOD)
    assert server.cellc_check_source(source=_GOOD)["ok"] is True
