"""tools/eval_tool_choice.py (DEF-17, HT-3): the harness that measures which tool a model picks first for the runbook rows. Offline: a scripted client stands in for the provider.
These tests prove the harness builds the request the agent would build, grades and summarises correctly and never leaks the key. They say NOTHING about any model: that needs a key and a run."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import eval_tool_choice as ev

ROWS = {"S5": ("set up a forecast trigger for flooding with no threshold", ["evaluate_forecast_trigger"]),
        "A5": ("get building footprints for a small area in Aden", ["fetch_building_footprints", "geocode_and_enrich"])}


def reply(*names, text=None):
    message = {"role": "assistant", "content": text}
    if names:
        message["tool_calls"] = [{"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": "{}"}} for i, n in enumerate(names)]
    return {"message": message}


class Scripted:
    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []

    def complete(self, messages, tools=None, max_tokens=None):
        self.requests.append((messages, tools, max_tokens))
        item = self.replies[min(len(self.requests) - 1, len(self.replies) - 1)]
        if isinstance(item, Exception):
            raise item
        return item


class TestPure(unittest.TestCase):
    def test_picked_tools_reads_the_openai_shape_in_order_and_tolerates_empty(self):
        self.assertEqual(ev.picked_tools(reply("a", "b")), ["a", "b"])
        self.assertEqual(ev.picked_tools(reply(text="what threshold?")), [])
        self.assertEqual(ev.picked_tools(None), [])
        self.assertEqual(ev.picked_tools({"message": {"tool_calls": [{"function": {}}, {}]}}), [])

    def test_asking_in_words_is_accepted_only_for_the_row_that_tests_not_inventing(self):
        self.assertEqual(ev.grade(["evaluate_forecast_trigger"], [], "S5"), "asked-ok")
        self.assertEqual(ev.grade(["fetch_building_footprints"], [], "A5"), "asked")
        self.assertEqual(ev.grade(["evaluate_forecast_trigger"], ["get_layers"], "S5"), "wrong")
        self.assertEqual(ev.grade(["evaluate_forecast_trigger"], ["evaluate_forecast_trigger"], "S5"), "pass")

    def test_grade_passes_on_any_needed_tool_asks_on_none_and_calls_the_rest_wrong(self):
        self.assertEqual(ev.grade(["x", "y"], ["z", "y"]), "pass")
        self.assertEqual(ev.grade(["x"], []), "asked")
        self.assertEqual(ev.grade(["x"], ["z"]), "wrong")


class TestRequest(unittest.TestCase):
    def test_the_request_carries_the_routers_tools_and_a_system_prompt_built_for_them(self):
        messages, tools = ev.build_request(ROWS["S5"][0])
        names = [t["function"]["name"] for t in tools]
        self.assertIn("evaluate_forecast_trigger", names)
        self.assertEqual([m["role"] for m in messages], ["system", "user"])
        self.assertEqual(messages[1]["content"], ROWS["S5"][0])
        self.assertGreater(len(messages[0]["content"]), 5000)

    def test_a_layer_request_is_not_given_the_place_lookup_the_router_would_leave_out(self):
        _messages, tools = ev.build_request("buffer roads by 200 metres and dissolve the result")
        self.assertNotIn("geocode_and_enrich", [t["function"]["name"] for t in tools])


class TestRun(unittest.TestCase):
    def test_each_row_and_repeat_is_one_call_with_the_offered_tools_and_a_verdict(self):
        client = Scripted(reply("evaluate_forecast_trigger"), reply(text="What threshold should I use?"), reply("geocode_and_enrich"), reply("get_layers"))
        results = ev.run(client, ROWS, repeats=2)
        self.assertEqual(len(results), 4)
        self.assertEqual(len(client.requests), 4)
        self.assertEqual([r["verdict"] for r in results], ["pass", "asked-ok", "pass", "wrong"])      # S5 may answer in words
        self.assertIn("What threshold", results[1]["said"])
        self.assertTrue(all(r["offered"] for r in results))
        self.assertTrue(client.requests[0][1], "the offered tools were passed to the client")

    def test_a_provider_error_is_recorded_and_the_run_goes_on(self):
        client = Scripted(RuntimeError("HTTP 529 overloaded"), reply("evaluate_forecast_trigger"))
        results = ev.run(client, {"S5": ROWS["S5"]}, repeats=2)
        self.assertEqual([r["verdict"] for r in results], ["error", "pass"])
        self.assertIn("overloaded", results[0]["error"])

    def test_a_failure_the_cli_bridge_reports_as_a_reply_is_an_error_not_a_model_answer(self):
        client = Scripted({"error": "Claude Code CLI not found. Install it and sign in."}, reply("evaluate_forecast_trigger"))
        results = ev.run(client, {"S5": ROWS["S5"]}, repeats=2)
        self.assertEqual([r["verdict"] for r in results], ["error", "pass"])
        self.assertIn("not found", results[0]["error"])

    def test_the_summary_counts_passes_and_says_what_the_model_did_instead(self):
        client = Scripted(reply("evaluate_forecast_trigger"), reply(text="which threshold?"), reply("geocode_and_enrich"), reply("get_layers"))
        text = ev.summarize(ev.run(client, ROWS, repeats=2))
        self.assertIn("| S5 | 2/2 |", text)
        self.assertIn("ACCEPTED", text)
        self.assertIn("answered in words", text)
        self.assertIn("| A5 | 1/2 |", text)
        self.assertIn("called get_layers", text)
        self.assertIn("3 of 4 replies called a needed tool", text)
        self.assertIn("arguments and later moves were not tested", text)


class TestClientAndCli(unittest.TestCase):
    def test_no_key_means_a_plain_message_naming_the_variable_and_no_client(self):
        client, problem = ev.make_client("claude", env={})
        self.assertIsNone(client)
        self.assertIn("ANTHROPIC_API_KEY", problem)
        self.assertIn("never printed", problem)

    def test_the_cli_provider_needs_no_key_and_builds_a_client(self):
        client, problem = ev.make_client("claude_cli", env={})
        self.assertIsNone(problem)
        self.assertEqual(type(client).__name__, "ClaudeCliClient")

    def test_an_unknown_provider_is_refused(self):
        self.assertIn("unknown provider", ev.make_client("nope", env={})[1])

    def test_unknown_rows_are_refused_by_name(self):
        with self.assertRaises(SystemExit) as cm:
            ev.load_rows("A5,Z9")
        self.assertIn("Z9", str(cm.exception))
        self.assertEqual(list(ev.load_rows("A5,C1")), ["A5", "C1"])

    def test_the_key_is_never_printed_or_written(self):
        secret = "-".join(["not", "a", "real", "key", "9f3a1c7e5b"])      # built at run time so no key-shaped literal sits in the source (gitleaks); a fake, to prove the value is never echoed
        out = os.path.join(tempfile.mkdtemp(), "r.json")
        fake = Scripted(reply("evaluate_forecast_trigger"))
        saved = ev.make_client
        ev.make_client = lambda provider, model=None, env=None: (fake, None)
        buf_out, buf_err = io.StringIO(), io.StringIO()
        try:
            os.environ["ANTHROPIC_API_KEY"] = secret
            with redirect_stdout(buf_out), redirect_stderr(buf_err):
                code = ev.main(["--provider", "claude", "--rows", "S5", "--repeats", "1", "--out", out])
        finally:
            ev.make_client = saved
            os.environ.pop("ANTHROPIC_API_KEY", None)
        self.assertEqual(code, 0)
        text = buf_out.getvalue() + buf_err.getvalue() + Path(out).read_text(encoding="utf-8")
        self.assertNotIn(secret, text)
        data = json.loads(Path(out).read_text(encoding="utf-8"))
        self.assertEqual(data["results"][0]["verdict"], "pass")


class TestTwoTurn(unittest.TestCase):
    def test_canned_result_uses_only_words_from_the_prompt(self):
        r = ev.canned_look_result("get_layers", "block roads near bridges_grid_fixture using speed_kmh")
        self.assertEqual([x["name"] for x in r["layers"]], ["bridges_grid_fixture"])
        self.assertEqual(r["layers"][0]["fields"], ["speed_kmh"])
        self.assertEqual(ev.canned_look_result("get_attributes", "x_fixture with a_b")["fields"], ["a_b"])

    def test_a_look_first_reply_gets_a_second_turn_and_is_graded_again(self):
        class Client:
            def __init__(self): self.calls = []
            def complete(self, messages, tools=None, max_tokens=None):
                self.calls.append(messages)
                name = "get_layers" if len(self.calls) == 1 else "apply_network_barriers"
                return {"message": {"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "function": {"name": name, "arguments": "{}"}}]}}
        c = Client()
        rows = {"C1": ("block roads near bridges_grid_fixture using speed_kmh", ["apply_network_barriers"])}
        out = ev.run(c, rows, repeats=1, two_turn=True)[0]
        self.assertEqual((out["verdict"], out["second_verdict"]), ("wrong", "pass"))
        self.assertEqual(len(c.calls), 2)
        self.assertEqual(c.calls[1][-1]["role"], "tool")
        self.assertIn("1 of 1 then called a needed tool", ev.summarize([out]))

    def test_without_the_flag_there_is_no_second_call(self):
        class Client:
            n = 0
            def complete(self, messages, tools=None, max_tokens=None):
                Client.n += 1
                return {"message": {"role": "assistant", "content": None, "tool_calls": [{"function": {"name": "get_layers"}}]}}
        ev.run(Client(), {"C1": ("x_fixture", ["apply_network_barriers"])}, repeats=1)
        self.assertEqual(Client.n, 1)


class TestFixtureProject(unittest.TestCase):
    """HT-3, 2026-12-10: the 2026-12-03 two-turn run told the model only what the prompt named, so 8 of 12 second moves asked for a layer the stand-in lacked
    (the road network for C3/C4, the JIAF table for E2). The fixtures stand-in answers as a project with every hand-test fixture loaded would."""

    @classmethod
    def setUpClass(cls):
        cls.project = ev.fixture_project()
        cls.by_name = {la["name"]: la for la in cls.project}

    def test_the_layers_the_first_run_lacked_are_there_with_their_real_fields(self):
        self.assertIn("speed_kmh", self.by_name["roads_grid_fixture"]["fields"])
        self.assertEqual(self.by_name["roads_grid_fixture"]["geometry"], "LineString")
        self.assertEqual(self.by_name["jiaf_hxl_fixture"]["type"], "table")
        self.assertEqual(self.by_name["admin_units_fixture"]["features"], 6)
        self.assertIn("ADM2_PCODE", self.by_name["admin_units_fixture"]["fields"])
        self.assertEqual(self.by_name["population_fixture"]["type"], "raster")

    def test_a_field_the_prompt_invents_is_not_in_the_project(self):
        # C3 says "using speed_blocked": that field exists only after C1 runs, so the stand-in must NOT hand it over the way the prompt stand-in does
        self.assertNotIn("speed_blocked", self.by_name["roads_grid_fixture"]["fields"])

    def test_get_layers_lists_everything_and_a_layer_look_answers_for_that_layer_only(self):
        listed = ev.canned_look_result("get_layers", "anything", self.project)
        self.assertEqual(len(listed["layers"]), len(self.project))
        one = ev.canned_look_result("get_attributes", "x", self.project, {"layer_name": "msna_fixture"})
        self.assertEqual(one["fields"], ["governorate", "water_access", "weight"])
        missing = ev.canned_look_result("get_layer_info", "x", self.project, {"layer_name": "no_such"})
        self.assertFalse(missing["success"])
        self.assertIn("roads_grid_fixture", missing["available_layers"])

    def test_the_second_turn_gets_the_fixture_answer_for_the_layer_the_model_named(self):
        class Client:
            def __init__(self): self.calls = []
            def complete(self, messages, tools=None, max_tokens=None):
                self.calls.append(messages)
                if len(self.calls) == 1:
                    return {"message": {"role": "assistant", "content": None, "tool_calls": [
                        {"id": "c1", "function": {"name": "get_attributes", "arguments": json.dumps({"layer_name": "roads_grid_fixture"})}}]}}
                return reply("travel_time_matrix")
        c = Client()
        out = ev.run(c, {"C4": ("travel times from origin_fixture to hospitals_grid_fixture", ["travel_time_matrix"])}, repeats=1, two_turn=True,
                     project=self.project)[0]
        self.assertEqual((out["second_verdict"], out["canned"]), ("pass", "fixtures"))
        told = json.loads(c.calls[1][-1]["content"])
        self.assertEqual(told["name"], "roads_grid_fixture")
        self.assertIn("every hand-test fixture loaded", ev.summarize([out]))


class TestCompactFlag(unittest.TestCase):
    def test_compact_offers_the_same_tools_in_short_form(self):
        from cartogen_ai.core.services import schema_compaction as sc
        prompt = ROWS["S5"][0]
        _m, full = ev.build_request(prompt)
        _m2, short = ev.build_request(prompt, compact=True)
        self.assertEqual([t["function"]["name"] for t in short], [t["function"]["name"] for t in full])
        self.assertLessEqual(sc.size(short), sc.size(full))


if __name__ == "__main__":
    unittest.main()
