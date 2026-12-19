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


# ---- request guard: cross-site requests and DNS rebinding ----

_PORT = 8765
_OK_POST = {"Host": "127.0.0.1:8765", "Content-Type": "application/json", "Content-Length": "20"}


def _guard(method, headers):
    return web.request_guard(method, headers, _PORT)


@pytest.mark.parametrize("host", ["127.0.0.1:8765", "localhost:8765", "[::1]:8765", "LOCALHOST:8765"])
def test_guard_allows_loopback_hosts(host):
    assert _guard("GET", {"Host": host}) is None
    assert _guard("POST", {**_OK_POST, "Host": host}) is None


@pytest.mark.parametrize("host", ["evil.example:8765", "127.0.0.1:9999", "127.0.0.1", "", None])
def test_guard_rejects_foreign_or_missing_host(host):
    # DNS rebinding: an attacker's name resolving to 127.0.0.1 still sends its own Host.
    headers = {} if host is None else {"Host": host}
    status, _ctype, body = _guard("GET", headers)
    assert status == 403 and b"host" in body.lower()


@pytest.mark.parametrize("ctype", [None, "text/plain", "application/x-www-form-urlencoded", "multipart/form-data"])
def test_guard_rejects_post_without_json_content_type(ctype):
    # text/plain etc. are CORS "simple requests": a browser sends them cross-site
    # with no preflight. Requiring application/json forces the preflight.
    headers = dict(_OK_POST)
    headers.pop("Content-Type")
    if ctype:
        headers["Content-Type"] = ctype
    status, _ctype, _body = _guard("POST", headers)
    assert status == 415


def test_guard_accepts_json_with_charset():
    assert _guard("POST", {**_OK_POST, "Content-Type": "application/json; charset=utf-8"}) is None


@pytest.mark.parametrize("origin", ["https://evil.example", "http://127.0.0.1:9999", "null"])
def test_guard_rejects_foreign_origin(origin):
    for method in ("GET", "POST"):
        status, _ctype, _body = _guard(method, {**_OK_POST, "Origin": origin})
        assert status == 403


def test_guard_allows_same_origin():
    assert _guard("POST", {**_OK_POST, "Origin": "http://127.0.0.1:8765"}) is None


@pytest.mark.parametrize("length,status", [(None, 411), ("-1", 400), ("abc", 400),
                                           (str(web.MAX_BODY + 1), 413)])
def test_guard_rejects_bad_content_length(length, status):
    headers = dict(_OK_POST)
    headers.pop("Content-Length")
    if length is not None:
        headers["Content-Length"] = length
    assert _guard("POST", headers)[0] == status


def test_guard_allows_body_at_the_cap():
    assert _guard("POST", {**_OK_POST, "Content-Length": str(web.MAX_BODY)}) is None


# ---- the guard on a real socket ----

@pytest.fixture
def live_server():
    import threading
    from http.server import ThreadingHTTPServer
    server = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()


def _raw(port, request: bytes, *, close_write: bool = True) -> bytes:
    import socket
    with socket.create_connection(("127.0.0.1", port), timeout=3) as sock:
        sock.sendall(request)
        if close_write:
            sock.shutdown(socket.SHUT_WR)
        chunks = []
        while chunk := sock.recv(4096):
            chunks.append(chunk)
    return b"".join(chunks)


def test_live_cross_site_text_plain_post_is_refused(live_server):
    body = b'{"source":"module d::x;"}'
    resp = _raw(live_server, (
        f"POST /api/check HTTP/1.1\r\nHost: 127.0.0.1:{live_server}\r\n"
        f"Origin: https://evil.example\r\nContent-Type: text/plain\r\n"
        f"Content-Length: {len(body)}\r\n\r\n").encode() + body)
    assert resp.startswith(b"HTTP/1.0 403") or resp.startswith(b"HTTP/1.1 403")


def test_live_get_with_negative_content_length_does_not_hang(live_server):
    resp = _raw(live_server, (
        f"GET /nope HTTP/1.1\r\nHost: 127.0.0.1:{live_server}\r\n"
        "Connection: close\r\nContent-Length: -1\r\n\r\n").encode(), close_write=False)
    # The connection stays open, as an attacker's would: read(-1) would wait
    # for EOF forever and the client would time out instead of seeing a reply.
    assert b" 404 " in resp.split(b"\r\n")[0]


def test_live_same_origin_json_post_reaches_the_handler(live_server):
    body = b'{"nope":1}'
    resp = _raw(live_server, (
        f"POST /api/check HTTP/1.1\r\nHost: 127.0.0.1:{live_server}\r\n"
        f"Origin: http://127.0.0.1:{live_server}\r\nContent-Type: application/json\r\n"
        f"Content-Length: {len(body)}\r\n\r\n").encode() + body)
    assert b" 400 " in resp.split(b"\r\n")[0] and b"missing 'source'" in resp


@pytest.mark.parametrize("name", ["Host", "Origin", "Content-Length"])
def test_guard_refuses_duplicate_headers(name):
    # A browser never sends two of these; behind a proxy, a first-match read
    # of a duplicated Host is a smuggling vector.
    from email.message import Message
    headers = Message()
    for key, value in {**_OK_POST, "Origin": "http://127.0.0.1:8765"}.items():
        headers[key] = value
    headers[name] = {"Host": "evil.example:8765", "Origin": "https://evil.example",
                     "Content-Length": "5"}[name]
    assert _guard("POST", headers)[0] == 400


@pytest.mark.parametrize("length", ["1_4", " +5 ", "+5", "٥", "0x10"])
def test_guard_requires_plain_decimal_content_length(length):
    assert _guard("POST", {**_OK_POST, "Content-Length": length})[0] == 400
