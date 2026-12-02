import os
import subprocess
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest

from api.config import REPO_ROOT


@pytest.mark.parametrize("wrong_page", [False, True])
def test_keyless_smoke_requires_web_content_and_proxy_paths(wrong_page: bool) -> None:
    chunk_id = "0000320193-23-000106:337.0:337.0"
    seen: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def respond(self, status: int, body: str) -> None:
            seen.append(self.path)
            self.send_response(status)
            self.end_headers()
            self.wfile.write(body.encode())

        def do_GET(self) -> None:
            pages = {
                "/api/v1/health": '{"status":"ok"}',
                "/": "Wrong page" if wrong_page else "Ask the filings",
                "/corpus": '<span data-testid="corpus-totals">Synthetic filing</span>',
                f"/web-api/chunks/{chunk_id}": f'{{"chunk_id":"{chunk_id}"}}',
            }
            body = pages.get(self.path)
            self.respond(404 if body is None else 200, body or "")

        def do_POST(self) -> None:
            self.rfile.read(int(self.headers["Content-Length"]))
            assert self.path == "/api/v1/query"
            self.respond(503, '{"detail":"ANTHROPIC_API_KEY is not configured"}')

    with HTTPServer(("127.0.0.1", 0), Handler) as fake:
        thread = Thread(target=fake.serve_forever)
        thread.start()
        try:
            port = str(fake.server_port)
            result = subprocess.run(
                ["sh", "deploy/check.sh", "--http-only"],
                cwd=REPO_ROOT,
                env={**os.environ, "API_PORT": port, "WEB_PORT": port},
                capture_output=True,
                text=True,
                check=False,
            )
        finally:
            fake.shutdown()
            thread.join()

    assert result.returncode == int(wrong_page), result.stderr
    if wrong_page:
        assert seen == ["/api/v1/health", "/"]
    else:
        assert seen == [
            "/api/v1/health",
            "/",
            "/corpus",
            f"/web-api/chunks/{chunk_id}",
            "/api/v1/query",
        ]
        assert "deploy-check: ok" in result.stdout
