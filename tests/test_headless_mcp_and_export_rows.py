"""LR-15: hand rows W6 (MCP probe), W7 (MCP write approval) and W8 (workflow export) needed a terminal or a person at a dialog, so a click-only
agent could not run them. They are now rows H22, H23 and H24 of the headless runner (tools/run_smoke_headless.py). This proves offline what can
be proven without QGIS: the rows are well formed, the main-thread hand-over works, the MCP probe drives the plugin's real server end to end for
the checks that need no layer (P1-P3 and the stopped-server check), and the written-workflow check accepts a good file and catches a leak.
The full rows (layers, buffers, lineage, export) run first in the QGIS CI job (tests/test_run_smoke_headless_live.py runs every row)."""
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import run_smoke_headless as runner  # noqa: E402

ROWS = {r["id"]: r for r in json.loads((ROOT / "docs" / "AGENT_RUN_ROWS.json").read_text(encoding="utf-8"))["rows"]}


class TestRows(unittest.TestCase):
    def test_the_three_rows_cover_the_three_hand_rows(self):
        self.assertEqual({ROWS[r]["covers_row"] for r in ("H22-mcp-read-only-probe", "H23-mcp-write-approval", "H24-workflow-export")},
                         {"W6-mcp-probe", "W7-mcp-dialog", "W8-export"})

    def test_h23_asks_for_every_answer_the_hand_row_tried(self):
        answers = [s["answer"] for s in ROWS["H23-mcp-write-approval"]["steps"] if s["do"] == "mcp_call"]
        self.assertEqual(answers, ["deny", "timeout", "allow", "allow"])
        self.assertLessEqual(set(answers), set(runner.ANSWERS))

    def test_h24_writes_into_its_own_evidence_folder_and_checks_the_written_step(self):
        steps = ROWS["H24-workflow-export"]["steps"]
        self.assertIn("{row_out}", steps[5]["args"]["output_path"])
        self.assertEqual(steps[6], {"do": "check_workflow_output", "step": 6})


class TestMainThreadHandOver(unittest.TestCase):
    def test_work_from_a_worker_runs_on_the_main_thread(self):
        jobs = runner.MainThreadJobs()
        seen = runner._in_worker(jobs, lambda: jobs.run_on_main(lambda _a: threading.current_thread() is threading.main_thread(), None))
        self.assertTrue(seen)

    def test_a_failing_job_answers_the_worker_and_a_failing_worker_raises(self):
        jobs = runner.MainThreadJobs()
        reply = runner._in_worker(jobs, lambda: jobs.run_on_main(lambda _a: 1 / 0, None))
        self.assertIn("ZeroDivisionError", reply["error"])
        with self.assertRaises(KeyError):
            runner._in_worker(jobs, lambda: {}["x"])


class TestMcpProbeAgainstTheRealServer(unittest.TestCase):
    def test_the_layer_free_checks_pass_and_a_stopped_server_cannot_be_reached(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = runner.mcp_probe_step({}, Path(tmp) / "mcp_probe")
            self.assertEqual(result["failed"], [])
            self.assertEqual(set(result["checks"]), {"P1a", "P1b", "P1c", "P2a", "P2b", "P2c", "P3"})
            self.assertEqual(result["after_stop_status"], 0)
            evidence = json.loads((Path(tmp) / "mcp_probe" / "mcp_probe.json").read_text(encoding="utf-8"))
            self.assertNotIn("Bearer ", json.dumps(evidence).replace("Bearer <hidden>", ""))

    def test_a_write_call_goes_through_the_real_server_and_a_gate_that_cannot_run_refuses_before_asking(self):
        result = runner.mcp_call_step({"tool": "buffer_analysis", "args": {"layer_name": "x", "distance": 1, "output_name": "y"}, "answer": "allow"})
        # Without QGIS the egress gate cannot read the project, so it refuses (fail closed) before the person is asked; in QGIS (row H23) it asks.
        # Before BUG-2026-12-10-2 was fixed this came back with is_error False.
        self.assertEqual((result["http_status"], result["is_error"], result["status"], result["asked"]), (200, True, "EGRESS_BLOCKED", 0))


class TestToolAndWorkflowSteps(unittest.TestCase):
    def test_row_out_is_replaced_and_lineage_is_off_unless_asked(self):
        got = {}
        result = runner.run_tool_step({"name": "t", "args": {"output_path": "{row_out}/a.json", "n": 1}},
                                      {"t": lambda **kw: got.update(kw) or {"success": True}}, Path(r"C:\out\H24"))
        self.assertEqual(result, {"success": True})
        self.assertEqual(got, {"output_path": "C:/out/H24/a.json", "n": 1})
        self.assertIn("Unknown tool", runner.run_tool_step({"name": "nope"}, {}, Path("."))["error"])

    def test_a_good_written_workflow_is_accepted_and_a_leak_is_counted(self):
        import make_full_smoke_fixtures as fx
        sys.path.insert(0, str(ROOT / "src"))
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "good.cgworkflow.json"
            good.write_text(fx._workflow(), encoding="utf-8")
            report = runner.check_written_workflow([{"output_path": str(good)}], {"step": 1})
            self.assertEqual((report["accepted"], report["steps"], report["leak_count"]), (True, ["buffer_analysis"], 0))
            leaky = Path(tmp) / "leaky.cgworkflow.json"
            leaky.write_text(fx._workflow(description="Made by someone@example.org"), encoding="utf-8")
            self.assertIn("email address", runner.check_written_workflow([{"output_path": str(leaky)}], {"step": 1})["leaks"])
            self.assertIn("wrote no workflow file", runner.check_written_workflow([{}], {"step": 1})["error"])


if __name__ == "__main__":
    unittest.main()
