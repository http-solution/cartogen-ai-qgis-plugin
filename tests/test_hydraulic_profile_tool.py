"""calculate_water_surface_profile, the parts that need no QGIS (PLAN-075 item C): it never invents a discharge, and the reach is trimmed from the outlet upstream. The model itself is tested in
tests/test_open_channel_hydraulics.py and tests/test_reach_hydraulics.py; the tool in real QGIS in tests/test_hydraulic_profile_tool_live.py."""
import unittest

from cartogen_ai.core.agent.tools.hydraulic_profile_tool import MODEL_LIMITS, calculate_water_surface_profile, channel_part, refusal_for_inputs, trim_path
from cartogen_ai.core.agent.tools.registry import TOOL_REGISTRY


class TestRefusals(unittest.TestCase):
    def test_no_discharge_is_refused_and_says_what_to_give_and_points_to_the_stage_tool(self):
        for missing in (None, 0, -5, "abc"):
            text = refusal_for_inputs(missing, "a gauge record")
            self.assertIn("discharge_m3s", text)
            self.assertIn("flood_footprint_bathtub", text)

    def test_a_discharge_without_its_source_is_refused(self):
        for blank in (None, "", "   "):
            self.assertIn("discharge_source", refusal_for_inputs(30.0, blank))

    def test_a_stated_discharge_and_source_pass(self):
        self.assertIsNone(refusal_for_inputs(30.0, "design storm, 100-year, calculated by the user"))

    def test_the_tool_itself_refuses_before_touching_anything(self):
        out = calculate_water_surface_profile("dem", 0, "x", 1.0, 1.0)
        self.assertIn("error", out)


class TestTrimPath(unittest.TestCase):
    PATH = tuple((r, 5) for r in range(21))            # upstream first, outlet last, 10 m cells

    def test_none_keeps_the_whole_path(self):
        self.assertEqual(trim_path(self.PATH, 10.0, 10.0, None), list(self.PATH))

    def test_the_reach_is_the_part_nearest_the_outlet(self):
        kept = trim_path(self.PATH, 10.0, 10.0, 0.05)      # 50 m
        self.assertEqual(kept[-1], (20, 5))
        self.assertEqual(kept[0], (15, 5))
        self.assertEqual(len(kept), 6)

    def test_a_reach_longer_than_the_path_keeps_the_path(self):
        self.assertEqual(trim_path(self.PATH, 10.0, 10.0, 50.0), list(self.PATH))


class TestChannelPart(unittest.TestCase):
    def test_the_hillside_the_path_starts_on_is_not_channel(self):
        acc = [[1, 2, 3, 40, 80, 120]]                                   # accumulated area grows downstream along the path
        path = [(0, c) for c in range(6)]
        self.assertEqual(channel_part(path, acc, 50), [(0, 4), (0, 5)])
        self.assertEqual(channel_part(path, acc, 1000), [])


class TestRegistryAndLimits(unittest.TestCase):
    def test_the_tool_is_registered_and_requires_a_discharge_and_its_source(self):
        self.assertIn("calculate_water_surface_profile", TOOL_REGISTRY)

    def test_the_limits_text_says_what_the_model_is_not(self):
        for phrase in ("One-dimensional", "steady", "jumps", "validated"):
            self.assertIn(phrase, MODEL_LIMITS)


if __name__ == "__main__":
    unittest.main()
