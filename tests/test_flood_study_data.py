"""plan_flood_study_data (PLAN-075; src/cartogen_ai/core/agent/tools/flood_study_data.py): the data plan answers from coordinates, anywhere, never claims a capability the plugin lacks, and never
fills in local data. Pure Python."""
import re
import unittest
from pathlib import Path

from cartogen_ai.core.agent.tools import flood_study_data as fsd
from cartogen_ai.core.agent.tools.registry import TOOL_REGISTRY

MODULE_TEXT = (Path(fsd.__file__)).read_text(encoding="utf-8")


class TestRegistryCannotDrift(unittest.TestCase):
    def test_a_built_source_names_a_registered_tool(self):
        for src in fsd.SOURCES:
            if src["status"] == fsd.BUILT:
                self.assertIn(src["tool"], TOOL_REGISTRY, src["id"])

    def test_a_source_that_is_not_built_names_no_tool(self):
        for src in fsd.SOURCES:
            if src["status"] != fsd.BUILT:
                self.assertIsNone(src["tool"], src["id"])

    def test_every_source_says_provider_link_licence_and_caveat(self):
        for src in fsd.SOURCES:
            for key in ("name", "provider", "url", "licence", "caveat", "use", "access", "need"):
                self.assertTrue(src[key], f"{src['id']} {key}")
            self.assertTrue(src["url"].startswith("https://"), src["id"])
            self.assertIn(src["status"], (fsd.BUILT, fsd.PLANNED, fsd.NOT_BUILT))

    def test_source_ids_are_unique(self):
        ids = [s["id"] for s in fsd.SOURCES]
        self.assertEqual(len(ids), len(set(ids)))


class TestCoverage(unittest.TestCase):
    def test_latitude_rules_include_their_edge_and_exclude_beyond(self):
        self.assertTrue(fsd.covers("lat50", 50.0))
        self.assertTrue(fsd.covers("lat50", -50.0))
        self.assertFalse(fsd.covers("lat50", 50.01))
        self.assertTrue(fsd.covers("lat60", -60.0))
        self.assertFalse(fsd.covers("lat60", 60.5))

    def test_global_is_true_and_an_unpublished_rule_is_unknown_not_a_guess(self):
        self.assertTrue(fsd.covers("global", 89.0))
        self.assertIsNone(fsd.covers("check", 10.0))

    def test_a_high_latitude_point_is_outside_the_rainfall_products_that_stop_short_of_it(self):
        plan = fsd.plan_for(70.0, 20.0)
        outside = " ".join(plan["outside_coverage"])
        self.assertIn("CHIRPS", outside)
        self.assertIn("IMERG", outside)
        self.assertIn("fetch_dem", plan["fetch_now_with"])

    def test_the_same_question_works_on_every_continent(self):
        for lat, lon in ((48.2, 16.4), (-33.9, 151.2), (-1.3, 36.8), (35.7, 139.7), (40.7, -74.0), (-12.0, -77.0), (28.6, 77.2), (31.95, 35.93)):
            plan = fsd.plan_for(lat, lon, 10)
            self.assertIn("fetch_dem", plan["fetch_now_with"], (lat, lon))
            self.assertEqual(len(plan["sources"]), len(fsd.SOURCES))


class TestNothingLocalIsInvented(unittest.TestCase):
    def test_local_inputs_are_never_filled_in_and_name_who_holds_them(self):
        for item in fsd.LOCAL_INPUTS:
            self.assertTrue(item["never_invented"])
            self.assertTrue(item["held_by"])
            self.assertNotIn("tool", item)

    def test_the_plan_carries_the_rules_the_agent_must_keep(self):
        text = " ".join(fsd.plan_for(10.0, 10.0)["rules"])
        for phrase in ("licence", "Never state", "planned or not built", "stated source"):
            self.assertIn(phrase, text)

    def test_the_plan_lists_the_local_inputs(self):
        plan = fsd.plan_for(10.0, 10.0)
        joined = " ".join(x["input"] for x in plan["local_inputs_not_in_any_global_dataset"])
        for word in ("rainfall gauge", "river gauge", "flood records", "structures"):
            self.assertIn(word, joined)

    def test_a_source_whose_tool_is_not_registered_in_this_session_is_downgraded(self):
        plan = fsd.plan_for(10.0, 10.0, registered_tools=set())
        self.assertEqual(plan["fetch_now_with"], [])
        self.assertTrue(all(s["plugin_status"] != fsd.BUILT for s in plan["sources"]))


class TestNoSiteIsWiredIn(unittest.TestCase):
    def test_no_place_name_appears_in_the_module(self):
        for word in ("jordan", "india", "petra", "mumbai", "amman", "kerala", "wadi", "egypt", "yemen", "sudan"):
            self.assertIsNone(re.search(word, MODULE_TEXT, re.I), word)


class TestInputsAndTool(unittest.TestCase):
    def test_bad_coordinates_are_refused_in_a_sentence(self):
        for args in ((95, 0, 10), (0, 200, 10), ("x", 0, 10), (0, 0, 0), (0, 0, 500)):
            with self.assertRaises(ValueError):
                fsd.plan_for(*args)

    def test_the_tool_returns_the_plan_and_changes_nothing(self):
        out = fsd.plan_flood_study_data(10.0, 10.0, 5)
        self.assertTrue(out["success"])
        self.assertEqual(out["location"]["radius_km"], 5.0)

    def test_the_tool_refuses_bad_input_instead_of_raising(self):
        self.assertIn("error", fsd.plan_flood_study_data(95, 0))

    def test_the_tool_is_registered(self):
        self.assertIn("plan_flood_study_data", TOOL_REGISTRY)


if __name__ == "__main__":
    unittest.main()
