"""The second-surface check: tile arithmetic, terrarium decoding, the agree/disagree rule and the download path's failure handling (no QGIS, no network). The real comparison on 36 gauges is
docs/validation/hydrology_two_surface_run_2026-12-06.json; the file writer is exercised on synthetic tiles in tests/test_watershed_second_surface_live.py."""
import unittest

from cartogen_ai.core.agent.tools import watershed_second_surface as ss


class TestTileArithmetic(unittest.TestCase):
    def test_a_point_falls_in_the_expected_zoom_12_tile(self):
        self.assertEqual(ss.tile_xy(0.0, 0.0), (2048, 2048))
        self.assertEqual(ss.tile_xy(51.5, -0.12), (2046, 1362))          # central London: lon -0.12 is 2046.6 tiles from the antimeridian edge

    def test_the_window_is_a_square_of_the_requested_half_width(self):
        west, south, east, north = ss.bbox_around(50.0, 10.0, 30.0)
        self.assertAlmostEqual((north - south) / 2 * 110.54, 30.0, delta=0.01)
        self.assertAlmostEqual((east - west) / 2 * 111.32 * 0.6428, 30.0, delta=0.1)       # cos(50 degrees)

    def test_a_30_km_window_needs_a_few_dozen_tiles_and_a_huge_one_is_counted(self):
        self.assertLess(ss.tiles_needed(45.0, -70.0, 30.0)[1], 120)
        self.assertGreater(ss.tiles_needed(45.0, -70.0, 300.0)[1], ss.MAX_TILES)


class TestDecode(unittest.TestCase):
    def test_terrarium_channels_give_metres(self):
        self.assertEqual(ss.decode_terrarium(128, 0, 0), 0.0)
        self.assertEqual(ss.decode_terrarium(128, 100, 128), 100.5)
        self.assertEqual(ss.decode_terrarium(127, 255, 0), -1.0)


class TestVerdict(unittest.TestCase):
    def test_two_close_closed_basins_agree(self):
        v = ss.compare_areas({"area": 100.0, "closed": True}, {"area": 108.0, "closed": True})
        self.assertEqual(v["verdict"], "AGREE")

    def test_areas_more_than_twenty_percent_of_the_larger_apart_disagree(self):
        v = ss.compare_areas({"area": 118.0, "closed": True}, {"area": 148.0, "closed": True})        # Pennsylvania: 20.3 percent
        self.assertEqual(v["verdict"], "DISAGREE")
        self.assertIn("differ by 20 percent", v["reason"])

    def test_a_basin_not_confirmed_whole_on_either_surface_disagrees_even_with_equal_areas(self):
        self.assertEqual(ss.compare_areas({"area": 563.0, "closed": False}, {"area": 561.0, "closed": False})["verdict"], "DISAGREE")
        self.assertEqual(ss.compare_areas({"area": 100.0, "closed": True}, {"area": 100.0, "closed": False})["verdict"], "DISAGREE")

    def test_no_second_basin_is_unchecked_not_agreement(self):
        self.assertEqual(ss.compare_areas({"area": 100.0, "closed": True}, {"error": "x"})["verdict"], "UNCHECKED")
        self.assertEqual(ss.compare_areas({"area": 100.0, "closed": True}, None)["verdict"], "UNCHECKED")
        self.assertEqual(ss.compare_areas(None, {"area": 1.0, "closed": True})["verdict"], "UNCHECKED")


class TestDownloadPath(unittest.TestCase):
    def test_a_point_outside_the_tile_coverage_or_a_bad_number_is_refused_before_any_download(self):
        def never(_url):
            raise AssertionError("no download expected")
        self.assertIn("60 S to 80 N", ss.check_with(never, 75.0 + 6.0, 10.0, 30.0)["error"])
        self.assertIn("must be numbers", ss.check_with(never, "x", 10.0, 30.0)["error"])

    def test_a_tile_that_cannot_be_fetched_is_a_plain_error_not_a_crash(self):
        def boom(_url):
            raise ss.SecondSurfaceError("a terrain tile could not be fetched after 4 tries (OSError)")
        try:
            out = ss.check_with(boom, 45.0, -70.0, 30.0)
        except ImportError:
            self.skipTest("numpy or GDAL not installed here")
        self.assertIn("could not be built", out["error"])

    def test_a_huge_window_is_clamped_to_the_limit_not_refused_for_ever(self):
        self.assertLessEqual(ss.tiles_needed(45.0, -70.0, ss.MAX_RADIUS_KM)[1], ss.MAX_TILES)


if __name__ == "__main__":
    unittest.main()
