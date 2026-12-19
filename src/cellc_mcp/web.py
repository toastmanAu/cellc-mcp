from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import format as fmt
from .runner import (
    CellcError,
    CellcResult,
    run_check,
    run_explain,
    run_inspect,
)

# ---------------------------------------------------------------------------
# Validation glue — thin wrappers turning a source string into a result dict.
# Mirrors server.py's _run_or_error, but always asks for the full summary
# (the web UI renders everything; truncation is a terse-MCP concern).
# ---------------------------------------------------------------------------


def _run_or_error(fn, *args, **kwargs) -> CellcResult | dict:
    try:
        return fn(*args, **kwargs)
    except (CellcError, ValueError, OSError) as exc:
        return {"ok": False, "tool_error": True, "exit_code": -1, "stderr": str(exc)}


def validate_check(source: str) -> dict:
    result = _run_or_error(run_check, source=source, target_profile="ckb")
    if isinstance(result, dict):
        return result
    return fmt.summarize_check(result, full=True)


def validate_metadata(source: str) -> dict:
    result = _run_or_error(run_inspect, "metadata", source=source, target_profile="ckb")
    if isinstance(result, dict):
        return result
    return fmt.summarize_metadata(result, full=True)


def validate_constraints(source: str) -> dict:
    result = _run_or_error(run_inspect, "constraints", source=source, target_profile="ckb")
    if isinstance(result, dict):
        return result
    return fmt.summarize_constraints(result, full=True)


def explain(code: str) -> dict:
    result = _run_or_error(run_explain, code)
    if isinstance(result, dict):
        return result
    if result.data is not None:
        return {"data": result.data}
    return fmt.tool_error(result)


# ---------------------------------------------------------------------------
# Request dispatcher — pure (method, path, body) -> (status, content_type, body)
# so routing is testable without sockets.
# ---------------------------------------------------------------------------

_STATIC_DIR = Path(__file__).resolve().parent / "static"

_POST_ROUTES = {
    "/api/check": validate_check,
    "/api/metadata": validate_metadata,
    "/api/constraints": validate_constraints,
}


def read_index() -> bytes:
    return (_STATIC_DIR / "index.html").read_bytes()


def _json(obj: dict, status: int = 200) -> tuple[int, str, bytes]:
    return status, "application/json", json.dumps(obj).encode("utf-8")


def handle(method: str, path: str, body: bytes) -> tuple[int, str, bytes]:
    parts = urlsplit(path)
    route = parts.path

    if method == "GET" and route == "/":
        return 200, "text/html; charset=utf-8", read_index()

    if method == "GET" and route == "/api/explain":
        codes = parse_qs(parts.query).get("code")
        if not codes or not codes[0]:
            return _json({"error": "missing 'code'"}, 400)
        return _json(explain(codes[0]))

    if method == "POST" and route in _POST_ROUTES:
        try:
            payload = json.loads(body or b"")
        except (json.JSONDecodeError, ValueError):
            return _json({"error": "body must be JSON"}, 400)
        if not isinstance(payload, dict) or not isinstance(payload.get("source"), str):
            return _json({"error": "missing 'source'"}, 400)
        return _json(_POST_ROUTES[route](payload["source"]))

    return _json({"error": "not found"}, 404)


# ---------------------------------------------------------------------------
# Request guard — binding to loopback does not stop a web page in the user's
# browser from reaching this server. Pure (method, headers, port) -> refusal
# or None, checked before the body is read.
# ---------------------------------------------------------------------------

MAX_BODY = 1024 * 1024  # 1 MiB of contract source is far beyond any real file

_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _allowed_hosts(port: int) -> set[str]:
    return {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}


class _Duplicate(Exception):
    pass


def _header(headers, name: str) -> str | None:
    """The single value of a header, or None if absent. Raises _Duplicate if
    it appears twice: a browser never does that, and a first-match read of a
    duplicated Host behind a proxy is a smuggling vector. Works for
    http.server's message object and for plain dicts; names are
    case-insensitive."""
    if hasattr(headers, "get_all"):
        values = headers.get_all(name) or []
    else:
        values = [v for k, v in headers.items() if k.lower() == name.lower()]
    if len(values) > 1:
        raise _Duplicate(name)
    return values[0] if values else None


def request_guard(method: str, headers, port: int) -> tuple[int, str, bytes] | None:
    """Refuse requests a cross-site page could send, or None to allow.

    - Host must name this loopback server: a DNS-rebinding attacker's name
      resolves to 127.0.0.1 but still arrives with its own Host.
    - A present Origin must be this server's own.
    - POST must be application/json: text/plain and form posts are CORS
      "simple requests" a browser sends cross-site with no preflight.
    - POST needs a Content-Length in [0, MAX_BODY].
    """
    try:
        return _guard(method, headers, port)
    except _Duplicate as exc:
        return _json({"error": f"duplicate {exc} header"}, 400)


def _guard(method: str, headers, port: int) -> tuple[int, str, bytes] | None:
    allowed = _allowed_hosts(port)
    host = (_header(headers, "Host") or "").lower()
    if host not in allowed:
        return _json({"error": "forbidden host"}, 403)
    origin = _header(headers, "Origin")
    if origin is not None and origin.lower() not in {f"http://{h}" for h in allowed}:
        return _json({"error": "forbidden origin"}, 403)
    if method != "POST":
        return None
    ctype = (_header(headers, "Content-Type") or "").split(";")[0].strip().lower()
    if ctype != "application/json":
        return _json({"error": "Content-Type must be application/json"}, 415)
    raw = _header(headers, "Content-Length")
    if raw is None:
        return _json({"error": "Content-Length required"}, 411)
    # Plain ASCII digits only: int() would also take "1_4", " +5 " and
    # non-ASCII digits.
    if not (raw.isascii() and raw.isdigit()):
        return _json({"error": "bad Content-Length"}, 400)
    length = int(raw)
    if length > MAX_BODY:
        return _json({"error": "body too large"}, 413)
    return None


# ---------------------------------------------------------------------------
# Socket layer — loopback-only HTTP server + console entry point.
# ---------------------------------------------------------------------------


class Handler(BaseHTTPRequestHandler):
    def _dispatch(self, method: str) -> None:
        refusal = request_guard(method, self.headers, self.server.server_address[1])
        if refusal is not None:
            self._send(*refusal)
            return
        body = b""
        if method == "POST":  # only POST has a body, and the guard checked its length
            length = int(self.headers["Content-Length"])
            body = self.rfile.read(length) if length else b""
        try:
            status, ctype, payload = handle(method, self.path, body)
        except FileNotFoundError:
            status, ctype, payload = _json({"error": "index.html missing"}, 500)
        except Exception:  # never leak a stack trace to the browser
            status, ctype, payload = _json({"error": "internal error"}, 500)
        self._send(status, ctype, payload)

    def _send(self, status: int, ctype: str, payload: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def log_message(self, *args) -> None:  # keep the console quiet
        pass


def serve(host: str = "127.0.0.1", port: int = 8765) -> None:
    if host not in _LOOPBACK_HOSTS:
        raise ValueError(
            f"refusing non-loopback host {host!r}; bind 127.0.0.1 only "
            "(this service runs the compiler on input)"
        )
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"cellc validate → http://{host}:{port}  (Ctrl-C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main() -> None:
    host = os.environ.get("CELLC_VALIDATE_HOST", "127.0.0.1")
    port = int(os.environ.get("CELLC_VALIDATE_PORT", "8765"))
    serve(host, port)
