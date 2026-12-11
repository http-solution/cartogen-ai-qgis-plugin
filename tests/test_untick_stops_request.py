"""rc13 re-run check (2026-12-11, card V1 in real QGIS): unticking the plugin while a model call was in flight left the call running in the
background until it ended by itself (45 s against a slow test server); its reply was then dropped by finished(). The request's should_stop now
also answers True once the plugin is unticked, so net.py and the CLI bridge, which already poll it while they wait, cut the call."""
import threading
import time
import unittest
from unittest import mock

from cartogen_ai.core.agent import project_session
from cartogen_ai.core.services import task_runner


class _WaitingAgent:
    """Stands in for agent.run(): waits, like a model call does, until should_stop() says stop (or 5 s pass)."""
    client = None

    def __init__(self):
        self.stopped_by_should_stop = threading.Event()
        self.entered = threading.Event()

    def run(self, user_text, map_context=None, should_stop=None, tool_step_callback=None):
        self.entered.set()
        end = time.monotonic() + 5
        while time.monotonic() < end:
            if should_stop and should_stop():
                self.stopped_by_should_stop.set()
                return "[Agent stopped] Stopped by user."
            time.sleep(0.02)
        return "full reply"


class TestUntickStopsTheRunningRequest(unittest.TestCase):
    def test_an_untick_stops_the_agent_task_request(self):
        agent = _WaitingAgent()
        task = task_runner.AgentQgsTask("d", agent, "write a long guide")
        task.isCanceled = lambda: False          # the QgsTask stub used without QGIS has no isCanceled; Stop is NOT pressed here
        self.assertFalse(task.should_stop())
        worker = threading.Thread(target=task.run)
        worker.start()
        self.assertTrue(agent.entered.wait(2))
        project_session.retire_plugin()          # what plugin_main.unload() does
        worker.join(2)
        self.assertFalse(worker.is_alive(), "the request must end soon after the untick, not run on")
        self.assertTrue(agent.stopped_by_should_stop.is_set())
        self.assertEqual(task.response, "[Agent stopped] Stopped by user.")

    def test_stop_still_stops_it_and_a_fresh_task_after_a_reload_is_not_stopped(self):
        task = task_runner.AgentQgsTask("d", _WaitingAgent(), "x")
        flag = {"cancelled": False}
        task.isCanceled = lambda: flag["cancelled"]
        self.assertFalse(task.should_stop())
        flag["cancelled"] = True
        self.assertTrue(task.should_stop())
        project_session.retire_plugin()
        fresh = task_runner.AgentQgsTask("d", _WaitingAgent(), "x")     # created after the re-tick: a new epoch
        fresh.isCanceled = lambda: False
        self.assertFalse(fresh.should_stop())

    def test_an_untick_stops_the_fallback_thread_request(self):
        agent = _WaitingAgent()
        with mock.patch.object(task_runner, "QGIS_TASK_AVAILABLE", False):
            handle = task_runner.run_agent_task(agent, "write a long guide")
        self.assertTrue(agent.entered.wait(2))
        self.assertFalse(handle.isCanceled())
        project_session.retire_plugin()
        self.assertTrue(agent.stopped_by_should_stop.wait(2), "the fallback thread must see the untick through should_stop")

    def test_an_untick_stops_a_background_download(self):
        seen = {}

        def fn(should_stop):
            seen["before"] = should_stop()
            project_session.retire_plugin()
            seen["after"] = should_stop()
            return 1
        task = task_runner.FunctionQgsTask("d", fn, lambda r, e: None)
        task.isCanceled = lambda: False
        self.assertTrue(task.run())
        self.assertEqual(seen, {"before": False, "after": True})


if __name__ == "__main__":
    unittest.main()
