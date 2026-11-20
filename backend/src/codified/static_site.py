"""Serve the public site locally with the same security headers as CloudFront."""

from __future__ import annotations

import json
import os
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from codified.enquiries import (
    SAVE_FAILED_MESSAGE,
    SUCCESS_MESSAGE,
    TOO_LARGE_MESSAGE,
    EnquiryRejected,
    MAX_BODY_BYTES,
    accept_enquiry,
    browser_page,
    parse_body,
)
from codified.security_headers import SECURITY_HEADERS

CANDIDATE_PORTS = (8000, 8002, 8088, 8765, 18080)


def site_root() -> Path:
    return Path(__file__).resolve().parents[3] / "frontend" / "src"


class SiteHandler(SimpleHTTPRequestHandler):
    """Static files plus the local enquiry store. Directory listings are not exposed."""

    def end_headers(self) -> None:
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def list_directory(self, path: str):  # noqa: ANN001 - stdlib signature
        self.send_error(404, "Not found")
        return None

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        if code != 404:
            super().send_error(code, message, explain)
            return
        body = (Path(self.directory) / "404.html").read_bytes()
        self.send_response(404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802 - stdlib name
        path = self.path.split("?", 1)[0]
        if path != "/api/enquiries":
            self.send_error(405, "Method not allowed")
            return
        content_type = self.headers.get("Content-Type", "")
        html = "application/json" not in content_type.lower()
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._enquiry_response(400, "That brief could not be read.", html)
            return
        if length < 0 or length > MAX_BODY_BYTES:
            self._enquiry_response(413, TOO_LARGE_MESSAGE, html)
            return
        raw = self.rfile.read(length)
        try:
            enquiry = accept_enquiry(parse_body(raw.decode("utf-8"), content_type))
        except (EnquiryRejected, UnicodeDecodeError) as error:
            message = error.message if isinstance(error, EnquiryRejected) else "That brief could not be read."
            self._enquiry_response(400, message, html)
            return
        if enquiry is None:
            self._enquiry_response(200, SUCCESS_MESSAGE, html)
            return
        try:
            _save_local_enquiry(enquiry)
        except OSError:
            self._enquiry_response(500, SAVE_FAILED_MESSAGE, html)
            return
        self._enquiry_response(201, SUCCESS_MESSAGE, html)

    def _enquiry_response(self, status: int, message: str, html: bool) -> None:
        if html:
            body = browser_page(message).encode("utf-8")
            content_type = "text/html; charset=utf-8"
        else:
            body = json.dumps({"ok": status < 400, "message": message}).encode("utf-8")
            content_type = "application/json; charset=utf-8"
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_PUT(self) -> None:  # noqa: N802 - stdlib name
        self.send_error(405, "Method not allowed")


def _enquiry_path() -> Path:
    configured = os.environ.get("CODIFIED_ENQUIRY_FILE", "")
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parents[3] / ".local" / "enquiries.jsonl"


def _save_local_enquiry(enquiry: dict[str, str]) -> None:
    path = _enquiry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(enquiry, ensure_ascii=True) + "\n")


def make_server(host: str, port: int) -> ThreadingHTTPServer:
    handler = partial(SiteHandler, directory=str(site_root()))
    return ThreadingHTTPServer((host, port), handler)


def choose_port(preferred: int) -> int:
    import socket

    candidates = [preferred, *[port for port in CANDIDATE_PORTS if port != preferred]]
    for port in candidates:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise OSError(
        "Windows refused every candidate port "
        f"({', '.join(str(port) for port in candidates)}). "
        "That is WinError 10013 or the port is already in use. Set CODIFIED_PORT."
    )


def main() -> None:
    host = "127.0.0.1"
    preferred = int(os.environ.get("CODIFIED_PORT", "8000"))
    port = choose_port(preferred)
    server = make_server(host, port)
    print(f"Codified local site: http://{host}:{port}", flush=True)
    print("HTML and CSS refresh when the browser reloads. No AWS resources are created.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.", flush=True)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
