"""fetch_national_stream_network: which countries a point can belong to, the NHN download address, and the refusals that need no data (no QGIS, no network). The file handling is exercised on synthetic
national files in tests/test_national_stream_tools_live.py."""
import unittest

from cartogen_ai.core.agent.tools import national_stream_tools as ns


def _never(_url):
    raise AssertionError("no download expected")


class TestPureRules(unittest.TestCase):
    def test_a_point_is_a_candidate_for_the_countries_whose_boxes_hold_it(self):
        self.assertEqual(ns.candidate_countries(51.64, -0.46), ["GB"])
        self.assertEqual(ns.candidate_countries(46.7, -71.7), ["CA"])
        self.assertEqual(ns.candidate_countries(-1.0, 36.8), [])
        self.assertEqual(ns.candidate_countries(34.8, -112.4), [])          # Arizona: the US tool is fetch_nhd_flowlines

    def test_an_nhn_work_unit_has_a_fixed_download_address_and_nothing_else_is_accepted(self):
        self.assertEqual(ns.nhn_url("02PC000"), "https://ftp.maps.canada.ca/pub/nrcan_rncan/vector/geobase_nhn_rhn/shp_en/02/nhn_rhn_02pc000_shp_en.zip")
        self.assertEqual(ns.nhn_url("02pd001").split("/")[-1], "nhn_rhn_02pd001_shp_en.zip")
        for bad in ("", None, "../../etc/passwd", "http://evil/x", "02PC", "02PC000/../x"):
            self.assertIsNone(ns.nhn_url(bad), bad)

    def test_the_window_is_a_square_of_the_requested_half_width(self):
        w, s, e, n = ns.bbox_around(51.0, 0.0, 20.0)
        self.assertAlmostEqual((n - s) / 2 * 110.54, 20.0, delta=0.01)
        self.assertAlmostEqual((e - w) / 2 * 111.32 * 0.6293, 20.0, delta=0.1)


class TestRefusalsNeedNoData(unittest.TestCase):
    def test_bad_numbers_and_ranges_are_plain_errors(self):
        self.assertIn("must be numbers", ns.lines_with(_never, "x", 0, 10)["error"])
        self.assertIn("outside the valid range", ns.lines_with(_never, 95.0, 0, 10)["error"])

    def test_a_point_outside_both_countries_says_where_to_go_instead(self):
        out = ns.lines_with(_never, -1.0, 36.8, 10)
        self.assertTrue(out["no_data"])
        self.assertIn("fetch_nhd_flowlines", out["message"])
        self.assertIn("fetch_osm_features", out["message"])


if __name__ == "__main__":
    unittest.main()
