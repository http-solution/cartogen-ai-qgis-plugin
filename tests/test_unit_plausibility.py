"""HU-4: the raster-unit check also reads the raster's VALUES, not only its name (a density raster called pop.tif passed the name check)."""
import unittest

from cartogen_ai.core.agent.tools import raster_tools as rt


class TestUnitPlausibility(unittest.TestCase):
    def test_a_density_raster_read_as_counts_is_flagged(self):
        w = rt.unit_plausibility_warning("people_per_cell", band_max=9000.0, cell_km2=0.01)      # 100 m cell: limit about 2,000
        self.assertIn("DENSITY", w)

    def test_a_normal_count_raster_passes(self):
        self.assertIsNone(rt.unit_plausibility_warning("people_per_cell", band_max=35.0, cell_km2=0.01))
        self.assertIsNone(rt.unit_plausibility_warning("people_per_cell", band_max=900.0, cell_km2=1.0))

    def test_a_count_raster_read_as_density_is_flagged_only_past_any_real_density(self):
        self.assertIn("head-count", rt.unit_plausibility_warning("people_per_km2", band_max=500000.0, cell_km2=1.0))
        self.assertIsNone(rt.unit_plausibility_warning("people_per_km2", band_max=40000.0, cell_km2=1.0))

    def test_unknown_values_give_no_warning(self):
        self.assertIsNone(rt.unit_plausibility_warning("people_per_cell", None, 0.01))
        self.assertIsNone(rt.unit_plausibility_warning("people_per_cell", 5.0, None))
        self.assertIsNone(rt.unit_plausibility_warning("people_per_cell", 5.0, 0))


if __name__ == "__main__":
    unittest.main()
