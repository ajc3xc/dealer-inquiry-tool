"""Dry runs allow widgets to initialize, then block writes while filling the inquiry."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from dealer_inquiry import pipeline
from dealer_inquiry.models import Settings


@pytest.mark.parametrize("dry_run", [True, False])
def test_network_guard_blocks_javascript_writes_across_frames(tmp_path, monkeypatch, dry_run):
    writes = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<html><body>fixture</body></html>")

        def record_write(self):
            writes.append(self.command)
            self.send_response(204)
            self.end_headers()

        do_POST = record_write
        do_PUT = record_write
        do_PATCH = record_write
        do_DELETE = record_write

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    homepage = f"http://127.0.0.1:{server.server_port}/"
    results = []

    def exercise(page, url, settings, report, budget, run_dir, dry_run_guard=None):
        page.goto(url)
        page.evaluate("""() => new Promise(resolve => {
            const frame = document.createElement('iframe');
            frame.onload = resolve;
            frame.src = '/widget';
            document.body.appendChild(frame);
        })""")
        frame = page.frame(url=homepage + "widget")
        assert frame is not None
        # A widget initialization request before form discovery is allowed.
        initialized = page.evaluate("fetch('/initialize', {method:'POST'}).then(r => r.status)")
        assert initialized == 204
        if dry_run_guard is not None:
            dry_run_guard["armed"] = True
        results.extend(frame.evaluate("""async () => {
            const responses = [];
            for (const method of ['GET', 'POST', 'PUT', 'PATCH', 'DELETE']) {
                try {
                    const response = await fetch('/lead', {method});
                    responses.push(response.status);
                } catch (_) {
                    responses.push('blocked');
                }
            }
            return responses;
        }"""))
        report.outcome = "test_complete"

    monkeypatch.setattr(pipeline, "_drive", exercise)
    try:
        report = pipeline.run_site(homepage, Settings(out_dir=tmp_path, dry_run=dry_run))
    finally:
        server.shutdown()
        server.server_close()
        thread.join()

    assert report.outcome == "test_complete", report.error
    if dry_run:
        assert results == [200, "blocked", "blocked", "blocked", "blocked"]
        assert writes == ["POST"]
        assert any(s.name == "dry_run_network_guard" and "blocked 4 " in s.detail for s in report.stages)
    else:
        assert results == [200, 204, 204, 204, 204]
        assert writes == ["POST", "POST", "PUT", "PATCH", "DELETE"]
