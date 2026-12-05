"""ESA WorldCover and ISRIC SoilGrids tools, pure part: tile names, class shares, the USDA texture rule and the SoilGrids reply, on shapes read live on 2026-12-05. No network."""
import json
import unittest

from cartogen_ai.core.agent.tools import land_soil_data_tools as ls

# SoilGrids answer for 39.96, -75.8 read on 2026-12-05 (clay, sand and silt in g/kg, d_factor 10), trimmed to two depths
SOILGRIDS = {"type": "Feature", "properties": {"layers": [
    {"name": "clay", "unit_measure": {"d_factor": 10, "mapped_units": "g/kg"}, "depths": [{"label": "0-5cm", "values": {"mean": 227, "uncertainty": 34}}, {"label": "5-15cm", "values": {"mean": 243, "uncertainty": 29}}]},
    {"name": "sand", "unit_measure": {"d_factor": 10, "mapped_units": "g/kg"}, "depths": [{"label": "0-5cm", "values": {"mean": 302, "uncertainty": 18}}, {"label": "5-15cm", "values": {"mean": 310, "uncertainty": 18}}]},
    {"name": "silt", "unit_measure": {"d_factor": 10, "mapped_units": "g/kg"}, "depths": [{"label": "0-5cm", "values": {"mean": 471, "uncertainty": 17}}, {"label": "5-15cm", "values": {"mean": 447, "uncertainty": 18}}]},
    {"name": "bdod", "unit_measure": {"d_factor": 100}, "depths": [{"label": "0-5cm", "values": {"mean": 130}}]}]}}


class TestWorldCoverTiles(unittest.TestCase):
    def test_tile_names_use_the_south_west_corner_of_the_three_degree_cell(self):
        self.assertEqual(ls.worldcover_tile(39.96, -75.8), "N39W078")
        self.assertEqual(ls.worldcover_tile(32.0, 35.8), "N30E033")
        self.assertEqual(ls.worldcover_tile(-1.2, 36.8), "S03E036")
        self.assertEqual(ls.worldcover_tile(0.5, -0.5), "N00W003")

    def test_a_box_pulls_in_every_tile_it_touches_and_an_edge_does_not_pull_in_the_next(self):
        self.assertEqual(ls.tiles_for_box(-75.9, 39.9, -75.7, 40.0), ["N39W078"])
        self.assertEqual(sorted(ls.tiles_for_box(-78.1, 39.9, -77.9, 40.0)), ["N39W078", "N39W081"])
        self.assertEqual(ls.tiles_for_box(-78.0, 39.0, -75.0, 42.0), ["N39W078"])

    def test_the_url_names_the_2021_v200_product(self):
        self.assertTrue(ls.worldcover_url("N39W078").endswith("v200/2021/map/ESA_WorldCover_10m_2021_v200_N39W078_Map.tif"))

    def test_the_planned_window_is_refused_outside_the_coverage_and_when_too_large(self):
        self.assertIn("60 S to 84 N", ls._plan(-75, 0, 5)[1])
        self.assertIn("between 0 and 20", ls._plan(40, -75, 50)[1])
        self.assertIn("numbers", ls._plan("x", 0, 5)[1])
        plan, err = ls._plan(39.96, -75.8, 10)
        self.assertIsNone(err)
        self.assertEqual(plan["tiles"], ["N39W078"])

    def test_an_explicit_window_is_refused_when_too_large_or_outside_the_coverage_and_otherwise_gets_its_tiles(self):
        plan, err = ls._plan_box((-75.9, 39.9, -75.7, 40.0))
        self.assertIsNone(err)
        self.assertEqual(plan["tiles"], ["N39W078"])
        self.assertIn("too large", ls._plan_box((-80.0, 35.0, -70.0, 45.0))[1])
        self.assertIn("60 S to 84 N", ls._plan_box((10.0, -70.0, 10.1, -69.9))[1])
        self.assertIn("finite", ls._plan_box((float("nan"), 39.9, -75.7, 40.0))[1])          # audit 2026-12-05: NaN extent passed the cell test and crashed tiles_for_box
        self.assertIn("finite", ls._plan_box((-75.9, 39.9, float("inf"), 40.0))[1])

    def test_class_shares_are_largest_first_in_percent_and_square_kilometres(self):
        rows = ls.class_shares({10: 600, 40: 300, 50: 100, 77: 0}, 0.0001)
        self.assertEqual([r["code"] for r in rows], [10, 40, 50])
        self.assertEqual((rows[0]["name"], rows[0]["percent"], rows[0]["area_km2"]), ("Tree cover", 60.0, 0.06))
        self.assertEqual(ls.class_shares({77: 5}, 1.0)[0]["name"], "code 77")


class TestUsdaTexture(unittest.TestCase):
    def test_the_twelve_classes_at_canonical_points(self):
        for (sand, silt, clay), expected in {(92, 5, 3): "sand", (82, 12, 6): "loamy sand", (65, 25, 10): "sandy loam", (40, 40, 20): "loam", (20, 65, 15): "silt loam", (8, 88, 4): "silt",
                                             (60, 15, 25): "sandy clay loam", (32, 34, 34): "clay loam", (10, 56, 34): "silty clay loam", (52, 6, 42): "sandy clay", (6, 47, 47): "silty clay",
                                             (20, 20, 60): "clay"}.items():
            self.assertEqual(ls.usda_texture(sand, silt, clay), expected, (sand, silt, clay))

    def test_the_philadelphia_point_is_a_loam_and_a_nonsense_triple_is_not_classified(self):
        self.assertEqual(ls.usda_texture(30.2, 47.1, 22.7), "loam")
        self.assertIn("unclassified", ls.usda_texture(0, 0, 0))


class TestSoilGrids(unittest.TestCase):
    def test_grams_per_kilogram_become_percent_and_each_depth_gets_a_texture(self):
        t = ls.parse_soilgrids(SOILGRIDS)
        self.assertEqual(set(t), {"0-5cm", "5-15cm"})
        self.assertEqual((t["0-5cm"]["clay_pct"], t["0-5cm"]["sand_pct"], t["0-5cm"]["silt_pct"], t["0-5cm"]["texture"]), (22.7, 30.2, 47.1, "loam"))
        self.assertEqual(t["0-5cm"]["uncertainty"], {"clay": 34, "sand": 18, "silt": 17})

    def test_other_properties_in_the_answer_are_ignored(self):
        self.assertNotIn("bdod", json.dumps(ls.parse_soilgrids(SOILGRIDS)))

    def test_the_reply_says_it_is_a_texture_and_not_a_soil_group_and_cites_soilgrids(self):
        r = ls.fetch_soilgrids_network_phase(39.96, -75.8, ["0-5cm", "5-15cm"], fetch=lambda url: json.dumps(SOILGRIDS))
        self.assertTrue(r["success"])
        self.assertIn("a TEXTURE, not a hydrologic soil group", r["not_a_soil_group"])
        self.assertIn("Poggio", r["citation"])
        self.assertEqual(list(r["depths"]), ["0-5cm", "5-15cm"])

    def test_an_answer_that_is_not_the_documented_shape_is_no_data_not_a_crash(self):
        for answer in (None, [], "text", 3, {"properties": None}, {"properties": {"layers": "x"}}, {"properties": {"layers": [None, {"name": "clay", "depths": [None, {"label": "0-5cm", "values": []}]}]}}):
            r = ls.fetch_soilgrids_network_phase(39.96, -75.8, fetch=lambda url, a=answer: json.dumps(a))
            self.assertTrue(r.get("no_data") or r.get("error"), answer)

    def test_the_request_carries_the_point_every_property_and_each_depth(self):
        seen = []
        ls.fetch_soilgrids_network_phase(39.96, -75.8, ["0-5cm", "30-60cm", "bad"], fetch=lambda url: seen.append(url) or json.dumps(SOILGRIDS))
        self.assertIn("lon=-75.80000&lat=39.96000", seen[0])
        for part in ("property=sand", "property=silt", "property=clay", "depth=0-5cm", "depth=30-60cm"):
            self.assertIn(part, seen[0])
        self.assertNotIn("depth=bad", seen[0])

    def test_bad_input_and_empty_answers_are_plain_replies(self):
        self.assertIn("numbers", ls.fetch_soilgrids_network_phase("x", 1)["error"])
        self.assertIn("between", ls.fetch_soilgrids_network_phase(95, 1)["error"])
        self.assertIn("some of", ls.fetch_soilgrids_network_phase(39, -75, ["x"])["error"])
        empty = ls.fetch_soilgrids_network_phase(0, -30, fetch=lambda url: json.dumps({"properties": {"layers": []}}))
        self.assertTrue(empty["no_data"])
        self.assertIn("do not invent", empty["message"])


if __name__ == "__main__":
    unittest.main()
