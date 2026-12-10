"""Compact tool schemas (LR-24, PLAN-078; core/services/schema_compaction.py): the pure compaction, the measured saving over the routing
rows, and the agent loop's use of it (off by default; on, the called tool is sent in full afterwards). Offline only: whether a model picks
tools as well from the short form is NOT tested here (tools/eval_tool_choice.py --compact, with a model)."""
import json
import unittest
from unittest.mock import patch

import cartogen_ai.core.agent.agent_orchestrator as agent_mod
from cartogen_ai.core.agent.tools import TOOLS_SCHEMA
from cartogen_ai.core.services import schema_compaction as sc
from cartogen_ai.core.services.tool_router import ToolRouter
from tests.test_agent_runner import _make_bare_agent
from tests.test_routing_requests_data import ROWS as ROUTING_ROWS


def tool(name, description="Does a thing. More notes here.", params=None, required=None):
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": params or {}, "required": required or []}}}


class TestPure(unittest.TestCase):
    def test_short_form_keeps_names_types_enums_and_required_and_drops_notes(self):
        full = tool("t", "Buffers a layer. Use metres. Never degrees.", {
            "layer_name": {"type": "string", "description": "The layer."},
            "unit": {"type": "string", "enum": ["m", "km"], "description": "Unit.", "examples": ["m"]},
            "description": {"type": "string", "description": "A parameter that happens to be CALLED description."},
            "steps": {"type": "array", "items": {"type": "object", "properties": {"x": {"type": "number", "description": "x"}}}}},
            ["layer_name"])
        short = sc.compact_schema(full)["function"]
        self.assertEqual(short["description"], "Buffers a layer." + sc.SHORT_MARK)
        props = short["parameters"]["properties"]
        self.assertEqual(set(props), {"layer_name", "unit", "description", "steps"})
        self.assertEqual(props["unit"], {"type": "string", "enum": ["m", "km"]})
        self.assertEqual(props["description"], {"type": "string"})
        self.assertEqual(props["steps"]["items"]["properties"]["x"], {"type": "number"})
        self.assertEqual(short["parameters"]["required"], ["layer_name"])
        self.assertIn("Never degrees", full["function"]["description"], "the original must not be changed")

    def test_core_tools_and_the_first_six_others_stay_full_in_the_routers_order(self):
        names = ["get_layers", *[f"t{i}" for i in range(9)], "find_tools"]
        out, compacted = sc.compact_offered([tool(n) for n in names])
        self.assertEqual([t["function"]["name"] for t in out], names)
        self.assertEqual(compacted, {"t6", "t7", "t8"})
        self.assertNotIn(sc.SHORT_MARK, out[0]["function"]["description"])
        self.assertIn(sc.SHORT_MARK, out[-2]["function"]["description"])

    def test_expand_restores_only_the_called_tool(self):
        full = [tool(f"t{i}") for i in range(8)]
        out, compacted = sc.compact_offered(full)
        again, left = sc.expand(out, "t7", full, compacted)
        self.assertEqual(again[7], full[7])
        self.assertEqual(left, {"t6"})
        self.assertEqual(sc.expand(again, "t0", full, left), (again, left))

    def test_every_registered_tool_still_has_its_parameter_names_in_short_form(self):
        for t in TOOLS_SCHEMA:
            params = t["function"].get("parameters") or {}
            short = sc.compact_schema(t)["function"].get("parameters") or {}
            self.assertEqual(set(params.get("properties") or {}), set(short.get("properties") or {}), t["function"]["name"])
            self.assertEqual(params.get("required"), short.get("required"), t["function"]["name"])


class TestMeasuredSaving(unittest.TestCase):
    def test_the_saving_over_the_routing_rows_is_what_the_module_says(self):
        # Measured 2026-12-10: 3,769,385 to 2,479,650 characters (-34 %), worst request 60,458 to 31,057. A change that makes the short
        # form save less than 30 % or lets one request's schemas pass 33,000 characters must say so here.
        router = ToolRouter(TOOLS_SCHEMA)
        before = after = worst = 0
        for row in ROUTING_ROWS:
            offered = router.filter_relevant_tools(row["prompt"])
            short = sc.size(sc.compact_offered(offered)[0])
            before, after, worst = before + sc.size(offered), after + short, max(worst, short)
        self.assertLess(after / before, 0.70, f"{before} -> {after}")
        self.assertLessEqual(worst, 33000)


class _Recorder:
    """First call: asks for the 8th offered tool (a compacted one); second call: answers."""

    def __init__(self, target):
        self.target, self.sent = target, []

    def complete(self, messages, tools=None, max_tokens=None):
        self.sent.append(tools)
        if len(self.sent) == 1:
            return {"message": {"role": "assistant", "content": None, "tool_calls": [
                {"id": "c1", "function": {"name": self.target, "arguments": "{}"}}]}}
        return {"message": {"role": "assistant", "content": "done"}}


def _run(enabled):
    offered = ToolRouter(TOOLS_SCHEMA).filter_relevant_tools("buffer the roads layer by 500 metres and clip it to the districts")
    target = sc.compact_offered(offered)[0][-1]["function"]["name"]
    if target == "find_tools":
        target = sc.compact_offered(offered)[0][-2]["function"]["name"]
    client = _Recorder(target)
    agent = _make_bare_agent(client)
    agent._turn_counter = 1          # set by the real _prepare_turn_prompt, which this test replaces
    names = {t["function"]["name"] for t in offered}
    with patch.object(agent_mod.CartogenAi, "_apply_auto_model_selection", lambda self, q: None), \
         patch.object(agent_mod.CartogenAi, "_prepare_turn_prompt", lambda self, q, m: (list(offered), names, "sys")), \
         patch.object(agent_mod.CartogenAi, "_is_compact_schemas_enabled", lambda self: enabled), \
         patch.object(agent_mod.CartogenAi, "_execute_tool", lambda self, name, args: {"success": True}), \
         patch("cartogen_ai.core.agent.agent_orchestrator.time.sleep"):
        agent.run("buffer the roads layer by 500 metres and clip it to the districts")
    return offered, target, client.sent


class TestTheLoop(unittest.TestCase):
    def test_off_by_default_sends_exactly_the_routers_schemas(self):
        offered, _target, sent = _run(False)
        self.assertEqual(json.dumps(sent[0]), json.dumps(offered))

    def test_on_sends_short_forms_and_the_called_tool_in_full_afterwards(self):
        offered, target, sent = _run(True)
        self.assertLess(sc.size(sent[0]), sc.size(offered))
        first = {t["function"]["name"]: t for t in sent[0]}
        self.assertIn(sc.SHORT_MARK, first[target]["function"]["description"])
        second = {t["function"]["name"]: t for t in sent[1]}
        full = next(t for t in offered if t["function"]["name"] == target)
        self.assertEqual(second[target], full)
        self.assertEqual([t["function"]["name"] for t in sent[1]], [t["function"]["name"] for t in offered], "order kept")

    def test_the_setting_is_off_without_qgis(self):
        agent = _make_bare_agent(None)
        self.assertFalse(agent._is_compact_schemas_enabled())


if __name__ == "__main__":
    unittest.main()
