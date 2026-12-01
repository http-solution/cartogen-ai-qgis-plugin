"""Flood hazard to people (src/cartogen_ai/core/agent/tools/flood_hazard_people.py): the formula, the debris-factor table and the class edges exactly as printed in Defra and Environment Agency
FD2321/TR2 (read 2026-12-01). Pure Python; the array form needs numpy."""
import unittest

try:
    import numpy as np
    HAVE_NUMPY = True
except ImportError:
    HAVE_NUMPY = False

from cartogen_ai.core.agent.tools import flood_hazard_people as fh


class TestFormula(unittest.TestCase):
    def test_hr_is_d_times_v_plus_half_plus_the_debris_factor(self):
        self.assertAlmostEqual(fh.hazard_rating(1.0, 1.0, "pasture_arable"), 1.0 * 1.5 + 0.5, places=9)       # d > 0.75: DF 0.5
        self.assertAlmostEqual(fh.hazard_rating(0.5, 1.0, "urban"), 0.5 * 1.5 + 1.0, places=9)                  # 0.25 < d <= 0.75: DF 1
        self.assertAlmostEqual(fh.hazard_rating(0.2, 0.4, "woodland"), 0.2 * 0.9 + 0.0, places=9)              # d <= 0.25: DF 0

    def test_the_debris_factor_table_row_by_row(self):
        for use, expect in (("pasture_arable", (0.0, 0.0, 0.5)), ("woodland", (0.0, 0.5, 1.0)), ("urban", (0.0, 1.0, 1.0))):
            self.assertEqual(fh.debris_factor(0.2, 0.5, use), expect[0])
            self.assertEqual(fh.debris_factor(0.5, 0.5, use), expect[1])
            self.assertEqual(fh.debris_factor(0.9, 0.5, use), expect[2])

    def test_a_velocity_above_two_gives_the_top_row_even_when_shallow(self):
        self.assertEqual(fh.debris_factor(0.1, 2.5, "woodland"), 1.0)
        self.assertEqual(fh.debris_factor(0.1, 2.0, "woodland"), 0.0)           # "above 2", so exactly 2 is not

    def test_class_edges_are_the_sources_and_an_edge_belongs_to_the_higher_class(self):
        self.assertEqual(fh.hazard_class(0.74), 0)
        self.assertEqual(fh.hazard_class(0.75), 1)
        self.assertEqual(fh.hazard_class(1.49), 1)
        self.assertEqual(fh.hazard_class(1.5), 2)
        self.assertEqual(fh.hazard_class(2.49), 2)
        self.assertEqual(fh.hazard_class(2.5), 3)
        self.assertEqual(fh.hazard_class(19.0), 3)

    def test_bad_inputs_are_refused(self):
        with self.assertRaises(ValueError):
            fh.hazard_rating(-1, 1, "urban")
        with self.assertRaises(ValueError):
            fh.hazard_rating(1, 1, "desert")

    def test_the_source_and_its_limits_are_named(self):
        self.assertIn("FD2321/TR2", fh.HAZARD_SOURCE)
        self.assertEqual(len(fh.CLASS_NAMES), 4)


@unittest.skipUnless(HAVE_NUMPY, "needs numpy")
class TestArrays(unittest.TestCase):
    def test_the_array_form_agrees_with_the_scalar_form_cell_by_cell(self):
        depth = np.array([[0.1, 0.5, 1.2], [2.0, np.nan, 0.8]])
        speed = np.array([[0.3, 1.0, 1.5], [3.0, 1.0, np.nan]])
        for use in fh.LAND_USES:
            hr, cls = fh.hazard_arrays(depth, speed, use)
            for r in range(2):
                for c in range(3):
                    if np.isnan(depth[r, c]) or np.isnan(speed[r, c]):
                        self.assertTrue(np.isnan(hr[r, c]))
                        self.assertEqual(cls[r, c], 0)
                    else:
                        want = fh.hazard_rating(float(depth[r, c]), float(speed[r, c]), use)
                        self.assertAlmostEqual(float(hr[r, c]), want, places=9)
                        self.assertEqual(int(cls[r, c]), fh.hazard_class(want) + 1)


if __name__ == "__main__":
    unittest.main()
