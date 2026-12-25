"""The list of trusted certificates is read once, and not at all for HAYAT's own services on this computer (app/http_trust.py)."""
import http.server
import ssl
import threading

import httpx
import pytest

from app import http_trust
from app.http_trust import verify_for


@pytest.fixture
def reads(monkeypatch):
    """How often a list of certificates is read from here on, with nothing kept from before."""
    monkeypatch.setattr(http_trust, "_nothing", None)
    monkeypatch.setattr(http_trust, "_trusted", None)
    seen = []
    genuine = ssl.SSLContext.load_verify_locations
    monkeypatch.setattr(ssl.SSLContext, "load_verify_locations", lambda self, *a, **k: (seen.append(1), genuine(self, *a, **k))[1])
    return seen


@pytest.fixture
def server():
    class Answer(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200 if self.path != "/away" else 302)
            if self.path == "/away":
                self.send_header("Location", "https://127.0.0.1:9/")
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *args):
            pass

    host = http.server.HTTPServer(("127.0.0.1", 0), Answer)
    threading.Thread(target=host.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{host.server_port}"
    host.shutdown()
    host.server_close()


def test_a_local_address_is_called_without_reading_any_certificates(reads, server):
    for _ in range(3):
        assert httpx.get(server, verify=verify_for(server), trust_env=False).text == "ok"
    assert reads == []


def test_the_list_for_https_is_read_once_and_shared(reads):
    first, second = verify_for("https://example.com/a"), verify_for("HTTPS://example.org")
    assert first is second and len(reads) == 1
    assert first.verify_mode == ssl.CERT_REQUIRED and first.check_hostname and first.get_ca_certs()


def test_what_a_plain_address_gets_trusts_nothing(reads):
    context = verify_for("http://127.0.0.1:11434")
    assert context is verify_for("HTTP://localhost")
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname and context.get_ca_certs() == []


def test_a_caller_that_reads_the_environment_keeps_httpx_s_own_choice(reads):
    assert verify_for("https://example.com", env=True) is True
    assert verify_for("http://localhost", env=True) is not True and reads == []


def test_the_model_server_is_asked_without_reading_certificates(reads, monkeypatch):
    """Two clients were made for every question to the brain, 0.12 to 0.14 s each (2026-12-22)."""
    from app.models.base import Message
    from app.models.local import OllamaProvider

    class Brain(http.server.BaseHTTPRequestHandler):
        def _say(self, text):
            body = text.encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self._say('{"models": [{"name": "x"}]}')

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self._say('{"model": "x", "message": {"role": "assistant", "content": "yes"}, "done": true, "done_reason": "stop"}')

        def log_message(self, *args):
            pass

    host = http.server.HTTPServer(("127.0.0.1", 0), Brain)
    threading.Thread(target=host.serve_forever, daemon=True).start()
    try:
        answer = OllamaProvider(f"http://127.0.0.1:{host.server_port}", "x").generate([Message("user", "Is it?")])
    finally:
        host.shutdown()
        host.server_close()
    assert answer.content == "yes" and reads == []
