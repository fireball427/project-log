"""Serves the page to this machine only, rebuilt on every refresh."""

import html
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "127.0.0.1"


def make_server(build: Callable[[], str], port: int) -> ThreadingHTTPServer:
    lock = threading.Lock()  # one rebuild at a time, as they write the same file

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            # The Host check stops a web page whose domain points here from reading the notes.
            own = self.connection.getsockname()[1]
            if self.headers.get("Host") not in {f"{HOST}:{own}", f"localhost:{own}"}:
                self.send_error(403)
                return
            if self.path.split("?")[0] not in {"/", "/index.html"}:
                self.send_error(404)
                return
            try:
                with lock:
                    status, page = 200, build()
            except Exception as error:
                status = 500
                page = (
                    f"<meta charset='utf-8'><p>Couldn't build the page: {html.escape(str(error))}"
                )
            body = page.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            pass

    return ThreadingHTTPServer((HOST, port), Handler)
