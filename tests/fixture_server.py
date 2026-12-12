"""Serve one fixture dealership site at the root of a local port and record every POST.

Each fixture folder under tests/fixtures is served as its own site, so a path
like /new-inventory/ resolves inside that folder. Every POST is kept in
`posts` and answered with 204, so tests can check what a submission contained.
"""

from __future__ import annotations

import re
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent / "fixtures"
_FIELD_RE = re.compile(r'name="([^"]+)"\r\n\r\n(.*?)\r\n(?=--|$)', re.S)


class _Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, posts: list, **kwargs) -> None:
        self.posts = posts
        super().__init__(*args, **kwargs)

    def do_POST(self) -> None:  # noqa: N802 (http.server naming)
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        self.posts.append({
            "path": self.path,
            "content_type": self.headers.get("Content-Type", ""),
            "body": body.decode("utf-8", "replace"),
        })
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, format: str, *args) -> None:  # keep test output quiet
        return


def parse_fields(post: dict) -> dict[str, str]:
    """Read name/value pairs from a multipart/form-data body (fetch FormData, no files)."""
    fields: dict[str, str] = {}
    for name, value in _FIELD_RE.findall(post["body"]):
        fields[name] = value.strip("\r\n")
    return fields


class FixtureSite:
    """Context manager: `with FixtureSite("a-inline-redirect") as site: site.url, site.posts`."""

    def __init__(self, folder: str) -> None:
        self.folder = FIXTURES / folder
        if not self.folder.is_dir():
            raise FileNotFoundError(f"fixture folder missing: {self.folder}")
        self.posts: list[dict] = []
        handler = partial(_Handler, directory=str(self.folder), posts=self.posts)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/"
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> "FixtureSite":
        self._thread.start()
        return self

    def __exit__(self, *exc_info) -> None:
        self.server.shutdown()
        self.server.server_close()
