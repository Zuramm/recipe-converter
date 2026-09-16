"""Local HTTP server for listing Step Functions conversions and viewing chats."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from src.inspect.aws import InspectStore
from src.inspect.html import render_chat_html, render_error_html, render_list_html


class InspectHandler(BaseHTTPRequestHandler):
    """Serves the execution list and per-run chat pages."""

    store: InspectStore

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        return

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, status: int, document: str) -> None:
        self._send(status, document.encode("utf-8"), "text/html; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        if path in ("/", "/index.html"):
            query = parse_qs(parsed.query)
            token = (query.get("next") or [None])[0]
            page = self.store.list_executions(next_token=token)
            self._send_html(200, render_list_html(page))
            return
        if path.startswith("/execution/"):
            name = unquote(path[len("/execution/") :]).strip("/")
            if not name:
                self._send_html(404, render_error_html("Missing execution name"))
                return
            try:
                view = self.store.load_chat(name)
            except FileNotFoundError:
                self._send_html(404, render_error_html(f"Execution not found: {name}"))
                return
            except Exception as exc:
                self._send_html(500, render_error_html(str(exc)))
                return
            self._send_html(200, render_chat_html(view))
            return
        self._send_html(404, render_error_html("Unknown path"))


def serve_inspect(store: InspectStore, port: int = 8766) -> None:
    InspectHandler.store = store
    server = ThreadingHTTPServer(("127.0.0.1", port), InspectHandler)
    print(f"Step Functions inspector at http://127.0.0.1:{port}/  (Ctrl-C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping inspector")
    finally:
        server.server_close()
