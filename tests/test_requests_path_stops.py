"""BUG-2026-12-11-2: the requests path (Ollama; hosted providers with the QGIS network path off) did not look at Stop, so after Stop or an
untick a model call went on waiting for the server's whole answer (rc13 re-run check, 2026-12-11: 45 s against a slow test server).
base._requests_call now ends the wait within about a quarter of a second and shuts the call's socket so the server sees the client go."""
import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from cartogen_ai.core import cancel_signal
from cartogen_ai.infrastructure.providers import base
from cartogen_ai.infrastructure.providers.ollama import OllamaClient


class _Slow(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.server.hits += 1
        end = time.monotonic() + 20
        while time.monotonic() < end and not self.server.closing:
            # A peer that shut its socket makes the connection readable with no data: that is the 'client has gone' a server sees.
            self.connection.settimeout(0.05)
            try:
                if self.connection.recv(1, 2) == b"":     # MSG_PEEK
                    self.server.client_gone = True
                    return
            except OSError:
                pass
        body = json.dumps({"choices": [{"message": {"role": "assistant", "content": "late"}}]}).encode()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass


@unittest.skipIf(base.requests is None, "needs the requests package")
class TestRequestsPathStops(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Slow)
        self.server.hits, self.server.closing, self.server.client_gone = 0, False, False
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self._stop)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1/chat/completions"

    def _stop(self):
        self.server.closing = True
        self.server.shutdown()
        self.server.server_close()

    def test_stop_ends_an_ollama_call_and_the_server_sees_the_client_go(self):
        stop = threading.Event()
        token = cancel_signal.begin(stop.is_set)
        self.addCleanup(cancel_signal.end, token)
        threading.Timer(0.5, stop.set).start()
        t0 = time.monotonic()
        result = OllamaClient(endpoint_url=self.url, model="fake").complete([{"role": "user", "content": "hi"}])
        took = time.monotonic() - t0
        self.assertLess(took, 3, f"the call took {took:.1f}s after Stop; it should end within about 0.25 s")
        self.assertIn("error", result)
        self.assertIn("cancelled", result["error"])
        self.assertEqual(self.server.hits, 1, "a stopped call must not be retried")
        deadline = time.monotonic() + 3
        while not self.server.client_gone and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(self.server.client_gone, "the server must see the connection closed, so a local model stops generating")

    def test_outside_a_request_it_is_a_plain_requests_call(self):
        with mock.patch.object(base.requests, "post", return_value="plain") as post:
            self.assertEqual(base._requests_call("post", self.url, data=b"{}", timeout=5), "plain")
        post.assert_called_once()

    def test_a_finished_call_inside_a_request_returns_its_answer(self):
        self.server.closing = True       # the handler answers at once
        token = cancel_signal.begin(lambda: False)
        self.addCleanup(cancel_signal.end, token)
        r = OllamaClient(endpoint_url=self.url, model="fake").complete([{"role": "user", "content": "hi"}])
        self.assertEqual(r.get("message", {}).get("content"), "late")


if __name__ == "__main__":
    unittest.main()
