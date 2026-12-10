"""Per-request-class budgets (LR-24): what the APP spends per request, held in a test so a change that adds rounds or payload must say so.

Three budgets, each measured on 2026-12-10 before it was set:
  1. Rounds: replaying the 26 recorded rc40 sessions (tests/fixtures/recorded_sessions_rc40.json), the loop makes exactly one model call
     per recorded tool call plus one for the answer; no nudge, retry or bookkeeping round is added by the app.
  2. Calls for a chart request: a model that calls chart_field_by_category once is done in 2 model calls, within request_costs'
     CHART_CALL_BUDGET (3); the 2026-11-20 chart request took 22 before that tool existed.
  3. Payload per model call (system prompt + offered schemas, characters as sent) for each class of the 168 routing rows, by length:
     short (12 words or fewer), medium (13 to 30), long (more than 30). Ceilings are the measured maxima rounded up by about 5 %,
     plus one ceiling for the compact-schemas setting (LR-24, PLAN-078).
What this does NOT budget: the model's own choices (how many tools a real model calls) and real token counts; those need a live run saved
as a project (tools/request_costs.py)."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import cartogen_ai.core.agent.agent_orchestrator as agent_mod
from cartogen_ai.core.agent.prompts import build_system_prompt
from cartogen_ai.core.agent.tools import TOOLS_SCHEMA
from cartogen_ai.core.services import schema_compaction as sc
from cartogen_ai.core.services.tool_router import ToolRouter
from tests.test_agent_runner import _make_bare_agent
from tests.test_recorded_sessions_replay import SESSIONS, _ScriptedModel
from tests.test_routing_requests_data import ROWS as ROUTING_ROWS

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import request_costs

# Measured maxima 2026-12-10: short 88,658, medium 77,437, long 65,508; compact on, any class 59,257.
PAYLOAD_CEILING = {"short": 93000, "medium": 81000, "long": 69000}
COMPACT_PAYLOAD_CEILING = 62000


def request_class(prompt):
    words = len(prompt.split())
    return "short" if words <= 12 else "medium" if words <= 30 else "long"


def _run_scripted(model, request, execute):
    agent = _make_bare_agent(model)
    with patch.object(agent_mod.CartogenAi, "_apply_auto_model_selection", lambda self, q: None), \
         patch.object(agent_mod.CartogenAi, "_execute_tool", execute), \
         patch("cartogen_ai.core.agent.agent_orchestrator.build_system_prompt", return_value="sys"), \
         patch("cartogen_ai.core.agent.agent_orchestrator.TOOLS_SCHEMA", []), \
         patch("cartogen_ai.core.agent.agent_orchestrator.time.sleep"):
        return agent.run(request)


class TestRounds(unittest.TestCase):
    def test_the_app_adds_no_round_to_any_recorded_session(self):
        problems = []
        for s in SESSIONS:
            results = {st["tool"] + json.dumps(st["arguments"], sort_keys=True): st["result"] for st in s["steps"]}

            def execute(self, name, args, results=results):
                args = json.loads(args) if isinstance(args, str) else args
                raw = results.get(name + json.dumps(args, sort_keys=True))
                try:
                    return json.loads(raw)
                except (TypeError, ValueError):
                    return {"result": raw}
            model = _ScriptedModel(s)
            _run_scripted(model, s["request"], execute)
            if model.calls != len(s["steps"]) + 1:
                problems.append(f"{s['id']}: {model.calls} model calls for {len(s['steps'])} tool calls")
        self.assertEqual(problems, [], "\n".join(problems))


class _ChartModel:
    def __init__(self):
        self.calls = 0

    def complete(self, messages, tools=None, max_tokens=None):
        self.calls += 1
        if self.calls == 1:
            return {"message": {"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "function": {
                "name": "chart_field_by_category", "arguments": json.dumps({"layer_name": "smoke_points", "category_field": "kind"})}}]}}
        return {"message": {"role": "assistant", "content": "The chart shows 3 kinds."}}


class TestChartBudget(unittest.TestCase):
    PROMPT = "make a bar chart of the number of smoke_points per kind"

    def test_the_one_call_chart_tool_is_offered_for_a_chart_request(self):
        self.assertTrue(request_costs.CHART_WORDS.search(self.PROMPT))
        offered = {t["function"]["name"] for t in ToolRouter(TOOLS_SCHEMA).filter_relevant_tools(self.PROMPT)}
        self.assertIn("chart_field_by_category", offered)

    def test_a_chart_done_in_one_tool_call_stays_within_the_chart_budget(self):
        model = _ChartModel()
        _run_scripted(model, self.PROMPT, lambda self, name, args: {"success": True, "categories": 3, "output_path": "chart.png"})
        self.assertEqual(model.calls, 2)
        self.assertLessEqual(model.calls, request_costs.CHART_CALL_BUDGET)


class TestPayloadPerClass(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        router = ToolRouter(TOOLS_SCHEMA)
        cls.sizes = []
        for row in ROUTING_ROWS:
            offered = router.filter_relevant_tools(row["prompt"])
            system = len(build_system_prompt(None, None, None, active_tool_names=[t["function"]["name"] for t in offered]))
            cls.sizes.append((row["prompt"], system + sc.size(offered), system + sc.size(sc.compact_offered(offered)[0])))

    def test_every_class_has_rows(self):
        self.assertEqual({request_class(p) for p, _f, _c in self.sizes}, set(PAYLOAD_CEILING))

    def test_no_request_passes_its_class_ceiling(self):
        over = [f"{request_class(p)} {full} > {PAYLOAD_CEILING[request_class(p)]}: {p[:60]!r}" for p, full, _c in self.sizes
                if full > PAYLOAD_CEILING[request_class(p)]]
        self.assertEqual(over, [], "\n".join(over))

    def test_with_compact_schemas_no_request_passes_the_compact_ceiling(self):
        over = [f"{short} > {COMPACT_PAYLOAD_CEILING}: {p[:60]!r}" for p, _f, short in self.sizes if short > COMPACT_PAYLOAD_CEILING]
        self.assertEqual(over, [], "\n".join(over))

    def test_request_class_boundaries(self):
        self.assertEqual(request_class(" ".join(["w"] * 12)), "short")
        self.assertEqual(request_class(" ".join(["w"] * 30)), "medium")
        self.assertEqual(request_class(" ".join(["w"] * 31)), "long")


if __name__ == "__main__":
    unittest.main()
