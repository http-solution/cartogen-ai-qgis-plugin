"""Live check (real QGIS): unticking the plugin cuts a model call that is in flight instead of letting it run on in the background.

Why: the rc13 re-run check (2026-12-11, card V1) unloaded the real plugin while its request waited on a slow test model server; the call ran
its full 45 s and only then was its reply dropped (agent_task_finished status=skipped_plugin_unloaded). The offline test
(tests/test_untick_stops_request.py) uses a fake wait loop, so it cannot show that the real network wait in net.py sees the untick. Here a real
QgsTask from QGIS's task manager makes a real model call through net.py to a local server that answers only after 30 s, and the plugin
is unticked (project_session.retire_plugin(), what plugin_main.unload() does) one second in. The call goes through net.request, the QGIS
network path every hosted provider uses; the CLI bridge polls the same cancel_signal.is_cancelled (cli_bridge.py) and kills the CLI. The second
test makes the same call with the Ollama client, which stays on requests (base._use_qgis_network): before BUG-2026-12-11-2 nothing there looked at
Stop, and that call is what ran on for 45 s in the re-run check."""
import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    from qgis.core import QgsApplication
    from qgis.PyQt.QtCore import QEventLoop, QTimer
    QGIS_AVAILABLE = True
except ImportError:
    QGIS_AVAILABLE = False

SLOW_S = 30


class _Slow(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.server.hits += 1
        end = time.monotonic() + SLOW_S
        while time.monotonic() < end and not self.server.closing:
            time.sleep(0.05)
        body = json.dumps({"choices": [{"message": {"role": "assistant", "content": "late reply"}}]}).encode()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass


class _ModelCallAgent:
    """agent.run() reduced to the part that matters: register should_stop for the request (as the orchestrator does) and make one model
    call through net.request, as the hosted providers do."""
    client = None

    def __init__(self, url):
        self.url = url
        self.result = None
        self.reply = None
        self.done = threading.Event()

    def run(self, user_text, map_context=None, should_stop=None, tool_step_callback=None):
        from cartogen_ai.core import cancel_signal, net
        token = cancel_signal.begin(should_stop)
        try:
            self.result = net.request("POST", self.url, headers={"Content-Type": "application/json"},
                                      data=json.dumps({"messages": [{"role": "user", "content": user_text}]}).encode(), timeout=60)
        except Exception as e:
            self.result = {"error": f"{type(e).__name__}: {e}"}
        finally:
            cancel_signal.end(token)
        self.reply = "[Agent stopped] Stopped by user." if should_stop() else "reply"
        self.done.set()
        return self.reply


class _OllamaAgent(_ModelCallAgent):
    def run(self, user_text, map_context=None, should_stop=None, tool_step_callback=None):
        from cartogen_ai.core import cancel_signal
        from cartogen_ai.infrastructure.providers.ollama import OllamaClient
        token = cancel_signal.begin(should_stop)
        try:
            self.result = OllamaClient(endpoint_url=self.url, model="fake").complete([{"role": "user", "content": user_text}])
        finally:
            cancel_signal.end(token)
        self.reply = "[Agent stopped] Stopped by user." if should_stop() else "reply"
        self.done.set()
        return self.reply


def _pump_until(cond, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        loop = QEventLoop()
        QTimer.singleShot(50, loop.quit)
        loop.exec()
        if cond():
            return True
    return cond()


@unittest.skipUnless(QGIS_AVAILABLE, "needs a real QGIS")
class TestUntickCutsTheModelCall(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Slow)
        self.server.hits, self.server.closing = 0, False
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self._stop_server)

    def _stop_server(self):
        self.server.closing = True
        self.server.shutdown()
        self.server.server_close()

    def test_an_untick_cuts_a_model_call_in_flight(self):
        self._untick_cuts(_ModelCallAgent)

    def test_an_untick_cuts_an_ollama_call_in_flight(self):
        self._untick_cuts(_OllamaAgent)

    def _untick_cuts(self, agent_class):
        from cartogen_ai.core.agent import project_session
        from cartogen_ai.core.services import task_runner
        agent = agent_class(f"http://127.0.0.1:{self.server.server_address[1]}/v1/chat/completions")
        task = task_runner.AgentQgsTask("untick test", agent, "write a long guide")
        QgsApplication.taskManager().addTask(task)
        self.assertTrue(_pump_until(lambda: self.server.hits >= 1, 10), "the model call never reached the test server")
        _pump_until(lambda: False, 1)
        untick = time.monotonic()
        project_session.retire_plugin()
        # The task manager deletes the QgsTask once it ends, so the end is read from the agent, not from task.status().
        done = _pump_until(agent.done.is_set, 10)
        took = time.monotonic() - untick
        self.assertTrue(done, "the request was still running 10 s after the untick")
        self.assertLess(took, 5, f"the call ended {took:.1f}s after the untick; it should be cut, not run on for {SLOW_S}s")
        self.assertTrue(isinstance(agent.result, dict) and "message" not in agent.result,
                        f"the model call must have been cut, not answered: {str(agent.result)[:200]}")
        self.assertEqual(agent.reply, "[Agent stopped] Stopped by user.")


if __name__ == "__main__":
    unittest.main()
