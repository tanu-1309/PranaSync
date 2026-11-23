# ruff: noqa: E702
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from prana.ai import rerank


class H(BaseHTTPRequestHandler):
    seen: list = []

    def do_POST(self):
        H.seen.append((self.path, self.headers["Authorization"], json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(json.dumps({"results": [{"index": 1, "relevance_score": 0.9}, {"index": 0, "relevance_score": 0.2}]}).encode())

    def log_message(self, *a):
        pass


def test_rerank_orders_by_score_and_falls_back(monkeypatch):
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    cfg = {"PRANA_RERANK_KEY": "k", "PRANA_RERANK_URL": f"http://127.0.0.1:{srv.server_port}/api/v1"}
    monkeypatch.setattr(rerank, "setting", lambda n, d=None: cfg.get(n, d))
    assert rerank.rerank("q", ["a", "b"]) == [1, 0]
    path, auth, body = H.seen[0]
    assert path == "/api/v1/rerank" and auth == "Bearer k" and body["model"] == rerank.DEFAULT_MODEL
    srv.shutdown()
    assert rerank.rerank("q", ["a", "b"], timeout=2) == [0, 1]          # server gone: original order
    monkeypatch.setattr(rerank, "setting", lambda n, d=None: d)
    assert rerank.rerank("q", ["a", "b"]) == [0, 1] and not rerank.enabled()   # no key: off
