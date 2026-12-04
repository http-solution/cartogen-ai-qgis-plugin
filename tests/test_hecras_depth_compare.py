"""compare_flood_depth_rasters: the agreement statistics (pure; the raster reading needs GDAL and runs in the live job)."""
import unittest

from cartogen_ai.core.agent.tools import hecras_depth_compare as dc


class TestDepthAgreement(unittest.TestCase):
    def test_identical_depths_fit_perfectly_and_pass(self):
        a = [0.0, 0.5, 1.0, 2.0, None]
        r = dc.depth_agreement(a, list(a))
        self.assertEqual(r["fit_index"], 1.0)
        self.assertEqual(r["mean_abs_depth_diff_m"], 0.0)
        self.assertTrue(r["within_band"])
        self.assertEqual(r["cells_compared"], 4)             # the no-data cell is left out

    def test_a_shifted_extent_lowers_the_fit_and_fails(self):
        ours = [1.0, 1.0, 1.0, 0.0, 0.0]
        ref = [0.0, 1.0, 1.0, 1.0, 0.0]
        r = dc.depth_agreement(ours, ref)
        self.assertEqual((r["wet_in_both"], r["wet_only_in_plugin"], r["wet_only_in_reference"]), (2, 1, 1))
        self.assertEqual(r["fit_index"], 0.5)
        self.assertFalse(r["within_band"])
        self.assertTrue(any("fit" in p for p in r["outside_band_because"]))

    def test_depth_bias_is_plugin_minus_reference_on_cells_wet_in_both(self):
        r = dc.depth_agreement([1.2, 2.2], [1.0, 2.0])
        self.assertAlmostEqual(r["depth_bias_m"], 0.2)
        self.assertAlmostEqual(r["max_abs_depth_diff_m"], 0.2)
        self.assertFalse(r["within_band"])                    # 0.2 m mean difference is above 0.15 m
        self.assertTrue(any("depth difference" in p for p in r["outside_band_because"]))

    def test_the_caller_can_change_the_band_and_the_reply_carries_it(self):
        r = dc.depth_agreement([1.2, 2.2], [1.0, 2.0], band={"max_mean_abs_depth_m": 0.25})
        self.assertTrue(r["within_band"])
        self.assertEqual(r["band"]["max_mean_abs_depth_m"], 0.25)
        self.assertEqual(r["band"]["min_fit"], 0.80)

    def test_nothing_wet_anywhere_is_not_a_pass(self):
        r = dc.depth_agreement([0.0, 0.01], [0.0, 0.0])
        self.assertIsNone(r["fit_index"])
        self.assertFalse(r["within_band"])

    def test_wet_in_both_nowhere_cannot_compare_depths(self):
        r = dc.depth_agreement([1.0, 0.0], [0.0, 1.0])
        self.assertFalse(r["within_band"])
        self.assertTrue(any("depths cannot be compared" in p for p in r["outside_band_because"]))

    def test_unequal_lengths_and_no_shared_cells_are_refused(self):
        with self.assertRaises(ValueError):
            dc.depth_agreement([1.0], [1.0, 2.0])
        with self.assertRaises(ValueError):
            dc.depth_agreement([None, 1.0], [1.0, None])

    def test_nan_counts_as_no_data(self):
        r = dc.depth_agreement([float("nan"), 1.0], [1.0, 1.0])
        self.assertEqual(r["cells_compared"], 1)


class TestToolRegistration(unittest.TestCase):
    def test_the_tool_is_registered_with_the_band_and_the_honest_status(self):
        from cartogen_ai.core.agent.prompts import TOOLS_SCHEMA
        names = {t["function"]["name"] for t in TOOLS_SCHEMA}
        self.assertIn("compare_flood_depth_rasters", names)
        self.assertIn("not a standard", dc.STATUS)
        self.assertEqual(dc.DEFAULT_BAND, {"min_fit": 0.80, "max_mean_abs_depth_m": 0.15})


if __name__ == "__main__":
    unittest.main()
