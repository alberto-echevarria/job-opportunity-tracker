"""Tiny web server for the job list: renders fresh from the database on each
page load and saves status changes (interested / applied / ignored).

No authentication: bind it to localhost or a private interface such as your
Tailscale IP, never to a public address.
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .report import render_html
from .store import Store


def serve(db_path: Path, host: str, port: int) -> None:
    class Handler(BaseHTTPRequestHandler):
        def _store(self) -> Store:
            return Store(db_path)

        def do_GET(self):
            if self.path.split("?")[0] not in ("/", "/index.html"):
                self.send_error(404)
                return
            st = self._store()
            body = render_html(st.matches(include_unclear=True, include_closed=True), st.last_runs()).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if self.path != "/api/status":
                self.send_error(404)
                return
            try:
                n = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(n) or b"{}")
                ok = self._store().set_status(data["key"], data["status"], data.get("notes"))
            except (ValueError, KeyError):
                ok = False
            self.send_response(200 if ok else 400)
            self.end_headers()

        def log_message(self, *args):
            pass

    print(f"Serving on http://{host}:{port}  (Ctrl+C to stop)")
    ThreadingHTTPServer((host, port), Handler).serve_forever()
