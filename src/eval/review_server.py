"""Local HTTP server for HTML review and grade persistence."""

from __future__ import annotations

import json
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlparse

from src.eval.compare import compare_run_ids
from src.eval.report_html import render_comparison_html, render_run_html
from src.eval.store import load_cases, load_run, save_human_grade, get_public_file


class ReviewHandler(BaseHTTPRequestHandler):
    """Serves one bound run by default; query params can select others."""

    run_id: str = ""
    root = None

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        return

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self._send(status, body, "application/json")

    def _error(self, status: int, code: str, message: str, details: Optional[dict] = None) -> None:
        self._send_json(
            status, {"error": {"code": code, "message": message, "details": details or {}}}
        )

    def _bound_run_id(self) -> str:
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        return (query.get("run") or [self.run_id])[0]

    def _expected_map(self) -> Dict[str, Any]:
        expected = {}
        try:
            for case in load_cases():
                if case.expected_recipe is not None:
                    expected[case.case_id] = case.expected_recipe
        except Exception:
            return {}
        return expected

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        if path in ("/", "/index.html"):
            try:
                run = load_run(self._bound_run_id(), self.root)
            except FileNotFoundError:
                self._error(404, "NOT_FOUND", "Run not found")
                return
            html = render_run_html(run, self._expected_map())
            self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
            return
        if path == "/run.json":
            try:
                run = load_run(self._bound_run_id(), self.root)
            except FileNotFoundError:
                self._error(404, "NOT_FOUND", "Run not found")
                return
            body = run.model_dump(mode="json", by_alias=True)
            self._send_json(200, body)
            return
        if path in ("/compare", "/compare.json"):
            query = parse_qs(parsed.query)
            raw = (query.get("runs") or [""])[0]
            run_ids = [part.strip() for part in raw.split(",") if part.strip()]
            if len(run_ids) < 2:
                self._error(
                    400,
                    "NEED_TWO_RUNS",
                    "Comparison requires at least two run IDs",
                    {"runs": run_ids},
                )
                return
            try:
                comparison = compare_run_ids(run_ids, self.root)
            except FileNotFoundError as exc:
                self._error(404, "NOT_FOUND", str(exc))
                return
            if path == "/compare.json":
                self._send_json(200, comparison)
                return
            html = render_comparison_html(comparison)
            self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
            return
        public_file = get_public_file(path, self.root)
        if public_file is not None:
            content_type, _ = mimetypes.guess_type(str(public_file))
            self._send(200, public_file.read_bytes(), content_type or "application/octet-stream")
            return
        self._error(404, "NOT_FOUND", "Unknown path")

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path != "/grades":
            self._error(404, "NOT_FOUND", "Unknown path")
            return
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b""
        content_type = self.headers.get("Content-Type", "")
        try:
            if "application/json" in content_type:
                data = json.loads(raw.decode("utf-8") or "{}")
            else:
                form = parse_qs(raw.decode("utf-8"))
                data = {key: values[0] if values else "" for key, values in form.items()}
            case_id = str(data.get("caseId") or data.get("case_id") or "")
            score = int(data.get("score"))
            comment = str(data.get("comment") or "")
        except (ValueError, TypeError, json.JSONDecodeError):
            self._error(400, "INVALID_GRADE", "score must be an integer 1-5 and caseId is required")
            return
        if not case_id or score < 1 or score > 5:
            self._error(400, "INVALID_GRADE", "score must be an integer 1-5 and caseId is required")
            return
        try:
            run = save_human_grade(self._bound_run_id(), case_id, score, comment, self.root)
        except FileNotFoundError:
            self._error(404, "NOT_FOUND", "Run not found")
            return
        except KeyError:
            self._error(404, "NOT_FOUND", f"Case not found: {case_id}")
            return
        except ValueError as exc:
            self._error(400, "INVALID_GRADE", str(exc))
            return
        case = next(c for c in run.cases if c.case_id == case_id)
        wants_html = "application/json" not in content_type
        if wants_html:
            self.send_response(303)
            self.send_header("Location", f"/#case-{case_id}")
            self.end_headers()
            return
        self._send_json(
            200,
            {
                "caseId": case_id,
                "humanGrade": (
                    case.human_grade.model_dump(mode="json", by_alias=True)
                    if case.human_grade
                    else None
                ),
                "aggregates": run.aggregates.model_dump(mode="json", by_alias=True),
            },
        )


def serve_review(run_id: str, port: int = 8765, root=None) -> None:
    ReviewHandler.run_id = run_id
    ReviewHandler.root = root
    server = ThreadingHTTPServer(("127.0.0.1", port), ReviewHandler)
    print(f"Review server for {run_id} at http://127.0.0.1:{port}/  (Ctrl-C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping review server")
    finally:
        server.server_close()
