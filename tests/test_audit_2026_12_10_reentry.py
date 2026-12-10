"""Regression tests for the re-entry and timing findings of the 2026-12-10 audit (docs/AUDIT_2026-12-10.md), PLAN-082.

AUD-30: a GUI-thread tool's slice pump or nested event loop let a queued MCP or chat call run in the middle of the tool, and the person
could remove the layer being read. AUD-31: the MCP approval dialog's nested loop let a chat turn's tool run while the person read it.
AUD-32: an MCP call queued just before Stop still ran after the server was stopped. Each test fails on main at 1781c43 (the module or
the behaviour did not exist)."""
import unittest
from unittest import mock

from cartogen_ai.core import _chunked, reentry
from cartogen_ai.core.agent.mcp_server import McpServer
from cartogen_ai.core.agent.tool_dispatcher import ToolDispatcher


class TestReentryFlag(unittest.TestCase):
    def test_nested_marks_busy_and_unwinds_even_on_error(self):
        self.assertFalse(reentry.busy())
        with self.assertRaises(ValueError), reentry.nested():
            self.assertTrue(reentry.busy())
            with reentry.nested():
                self.assertTrue(reentry.busy())
            self.assertTrue(reentry.busy())
            raise ValueError("x")
        self.assertFalse(reentry.busy())

    def test_the_busy_result_is_a_retryable_error(self):
        result = reentry.busy_result()
        self.assertEqual((result["status"], result["retryable"]), ("BUSY", True))
        self.assertIn("Nothing was run", result["error"])


class TestDispatcherRefusesANestedCall(unittest.TestCase):
    def setUp(self):
        self.agent = mock.Mock()
        self.dispatcher = ToolDispatcher(self.agent)

    def test_a_chat_tool_arriving_while_another_tool_pumps_is_refused(self):
        box = []
        with reentry.nested():
            self.dispatcher._do_execute("delete_features", {"layer_name": "roads"}, box)
        self.agent._real_execute_tool.assert_not_called()
        self.assertEqual(box[0]["status"], "BUSY")

    def test_an_mcp_call_arriving_while_another_tool_pumps_is_refused(self):
        ran, box = [], []
        with reentry.nested():
            self.dispatcher._do_execute_callable(ran.append, 1, box)
        self.assertEqual((ran, box[0]["status"]), ([], "BUSY"))

    def test_outside_a_pump_calls_run_as_before(self):
        self.agent._real_execute_tool.return_value = {"success": True}
        box = []
        self.dispatcher._do_execute("buffer", {}, box)
        self.assertEqual(box, [{"success": True}])


class TestTheSlicePumpIsMarked(unittest.TestCase):
    def test_default_pump_runs_process_events_inside_nested(self):
        seen = []
        app = mock.Mock()
        app.processEvents.side_effect = lambda *a: seen.append(reentry.busy())
        with mock.patch.object(_chunked, "QGIS_AVAILABLE", True), mock.patch.object(_chunked, "_on_gui_thread", return_value=True), \
             mock.patch.object(_chunked, "QCoreApplication", app, create=True):
            _chunked._default_pump()
        self.assertEqual(seen, [True])
        self.assertFalse(reentry.busy())


class _Signal:
    def __init__(self):
        self.slots, self.disconnected = [], []

    def connect(self, slot):
        self.slots.append(slot)

    def disconnect(self, slot):
        self.disconnected.append(slot)

    def fire(self):
        for slot in list(self.slots):
            slot()


class _Layer:
    def __init__(self, n=10):
        self.n = n
        self.willBeDeleted = _Signal()

    def name(self):
        return "roads"

    def featureCount(self):
        return self.n

    def getFeatures(self, *args):
        return iter(range(self.n))


class TestARemovedLayerStopsTheLoop(unittest.TestCase):
    def test_removing_the_layer_mid_loop_raises_with_its_name(self):
        layer = _Layer()
        got = []
        with self.assertRaises(_chunked.LayerRemovedError) as ctx:
            for item in _chunked.features(layer, "Counting", slice_s=0, check_every=1, pump=lambda: layer.willBeDeleted.fire() if len(got) == 3 else None,
                                          cancelled=lambda: False, report=lambda _m: None):
                got.append(item)  # noqa: PERF402 -- the pump reads len(got) while the loop runs
        self.assertIn("roads", str(ctx.exception))
        self.assertLess(len(got), layer.n)
        # The layer is being destroyed when willBeDeleted fires, so its signal must not be touched again (disconnect on it crashed QGIS).
        self.assertEqual(len(layer.willBeDeleted.disconnected), 0)

    def test_an_untouched_layer_is_read_whole_and_the_watch_is_dropped(self):
        layer = _Layer()
        items = list(_chunked.features(layer, "Counting", slice_s=0, check_every=1, pump=lambda: None, cancelled=lambda: False, report=lambda _m: None))
        self.assertEqual(items, list(range(10)))
        self.assertEqual(len(layer.willBeDeleted.disconnected), 1)

    def test_stop_still_works_through_the_watch(self):
        layer = _Layer()
        with self.assertRaises(_chunked.AnalysisCancelledError):
            list(_chunked.features(layer, "Counting", slice_s=0, check_every=1, pump=lambda: None, cancelled=lambda: True, report=lambda _m: None))


class TestMcpApprovalAndStop(unittest.TestCase):
    def test_the_approval_dialog_is_marked_nested(self):
        seen = []
        server = McpServer(lambda f, a: f(a), approve=lambda name, text: seen.append(reentry.busy()) or True)
        self.assertTrue(server._ask("buffer_analysis", "text"))
        self.assertEqual(seen, [True])
        self.assertFalse(reentry.busy())

    def test_a_call_queued_before_stop_does_not_run_after_it(self):
        calls = []
        server = McpServer(lambda f, a: f(a), call_tool=lambda n, a: calls.append(n) or {"ok": True})
        server.start()
        self.assertEqual(server._call_on_main("get_layers", {}), {"ok": True})
        server.stop()
        result = server._call_on_main("get_layers", {})
        self.assertEqual(result["status"], "STOPPED")
        self.assertEqual(calls, ["get_layers"])


if __name__ == "__main__":
    unittest.main()
