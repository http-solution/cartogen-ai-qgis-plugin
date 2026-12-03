"""DEF-7: the Overpass backup-server fallback over REAL HTTP. The earlier tests (tests/test_ingest_osm_features.py) replace urlopen with a mock, so the request, the retry loop and the
status handling had never run end to end; the two public backup servers cannot be reached from the developer sandbox, so the fallback had never been seen working. Here the main server and the
two backups are three small local HTTP servers, the module's own URLs are pointed at them, and the real tool code makes real requests. It proves the logic (order, retries, what is sent to
whom, when the backups are NOT tried); it cannot prove that overpass.kumi.systems or overpass.private.coffee answer, which only a run on a machine that can reach them can show."""
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

from cartogen_ai.core.agent.tools import humanitarian_tools as ht

OK_BODY = {"elements": [{"type": "node", "id": 1, "lat": 31.95, "lon": 35.9, "tags": {"amenity": "hospital", "name": "Test Hospital"}}]}


class _Server:
    """A local server that answers every POST with the next status in `script` (the last one repeats) and records each request body."""

    def __init__(self, script):
        self.script, self.bodies, self.agents = list(script), [], []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                outer.bodies.append(body)
                outer.agents.append(self.headers.get("User-Agent"))
                code = outer.script[min(len(outer.bodies) - 1, len(outer.script) - 1)]
                payload = json.dumps(OK_BODY if code == 200 else {"error": code}).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *_args):
                pass
        self.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/api/interpreter"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class TestOverpassFallbackOverHttp(unittest.TestCase):
    def _run(self, main_script, mirror_scripts, mirrors_on=True):
        main = _Server(main_script)
        mirrors = [_Server(s) for s in mirror_scripts]
        for srv in (main, *mirrors):
            self.addCleanup(srv.stop)
        events = []
        with patch.object(ht, "_OVERPASS_MAIN_URL", main.url), patch.object(ht, "_OVERPASS_MIRRORS", tuple(m.url for m in mirrors)), \
                patch.object(ht, "_OVERPASS_BACKOFF_SECONDS", 0.0), patch.object(ht, "_overpass_mirrors_enabled", return_value=mirrors_on), \
                patch("cartogen_ai.core.agent.tools._urllib_retry.time.sleep"), patch.object(ht, "log_event", side_effect=lambda *a, **k: events.append((a, k))), \
                patch.object(ht, "_fallback_to_local_osm_extract", return_value=None):
            result = ht.ingest_osm_features_network_phase(key="amenity", value="hospital", center_lat=31.95, center_lon=35.90, radius_km=2)
        if result.get("local_path"):
            os.remove(result["local_path"])
        return result, main, mirrors, events

    def test_main_down_first_backup_down_second_backup_answers(self):
        result, main, (m1, m2), events = self._run([502], [[504], [200]])
        self.assertTrue(result.get("success"), result)
        self.assertEqual((len(main.bodies), len(m1.bodies), len(m2.bodies)), (2, 1, 1))                 # main: two attempts when backups are on; each backup once
        self.assertTrue(any(a and a[0] == "overpass_mirror_used" for a, _k in events))
        self.assertTrue(any(a and a[0] == "overpass_mirror_failed" for a, _k in events))

    def test_a_backup_receives_exactly_the_query_the_main_server_got(self):
        result, main, (m1,), _events = self._run([503], [[200]])
        self.assertTrue(result.get("success"), result)
        self.assertEqual(m1.bodies[0], main.bodies[0])
        self.assertEqual(m1.agents[0], "QGIS-AI-Assistant")
        self.assertIn(b"amenity", main.bodies[0])

    def test_the_backups_are_not_touched_when_the_main_server_answers(self):
        result, main, (m1, m2), _events = self._run([200], [[200], [200]])
        self.assertTrue(result.get("success"), result)
        self.assertEqual((len(main.bodies), len(m1.bodies), len(m2.bodies)), (1, 0, 0))

    def test_a_main_server_that_recovers_on_a_retry_never_reaches_the_backups(self):
        result, main, (m1,), _events = self._run([504, 200], [[200]])
        self.assertTrue(result.get("success"), result)
        self.assertEqual((len(main.bodies), len(m1.bodies)), (2, 0))

    def test_two_failures_on_the_main_server_go_to_the_backup_not_a_third_try(self):
        result, main, (m1,), _events = self._run([504, 504, 200], [[200]])
        self.assertTrue(result.get("success"), result)
        self.assertEqual((len(main.bodies), len(m1.bodies)), (2, 1))

    def test_a_bad_query_400_goes_nowhere_else(self):
        result, main, (m1, m2), _events = self._run([400], [[200], [200]])
        self.assertIn("Overpass API request failed", result["error"])
        self.assertEqual((len(main.bodies), len(m1.bodies), len(m2.bodies)), (1, 0, 0))

    def test_with_the_switch_off_only_the_main_server_is_asked(self):
        result, main, (m1, m2), _events = self._run([502], [[200], [200]], mirrors_on=False)
        self.assertTrue(result.get("retryable_later"), result)
        self.assertEqual((len(main.bodies), len(m1.bodies), len(m2.bodies)), (4, 0, 0))

    def test_everything_down_ends_with_the_stop_message_after_one_try_per_backup(self):
        result, main, (m1, m2), _events = self._run([502], [[502], [503]])
        self.assertTrue(result.get("retryable_later"), result)
        self.assertIn("Don't call ingest_osm_features again in this turn", result["error"])
        self.assertEqual((len(main.bodies), len(m1.bodies), len(m2.bodies)), (2, 1, 1))


if __name__ == "__main__":
    unittest.main()
