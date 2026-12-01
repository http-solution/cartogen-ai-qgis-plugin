"""Outlet position check of watershed_delineation.delineate (audit of the Wadi Musa case study, 2026-12-01): the real 79 km2 catchment gave 78.7 km2 one cell above the snapped outlet and 101.9 km2 on
it, and the reply said nothing. On a synthetic Y-junction with known branch sizes the check must say so at the junction, say so just above it, and stay quiet elsewhere. Pure numpy."""
import types
import unittest

try:
    import numpy as np
    HAVE_NUMPY = True
except ImportError:
    HAVE_NUMPY = False

if HAVE_NUMPY:
    from cartogen_ai.core.agent.tools import watershed_delineation as wd
from cartogen_ai.core.agent.tools.watershed_tools import hydrology_warnings

DX = DY = 30.0


def y_junction(rows=90, cols=50, fall=0.5):
    """Two V-shaped valleys (columns 12 and 38) that bend towards each other between rows 40 and 55 and run on as one trunk at column 25 to the south edge."""
    r, c = np.indices((rows, cols))
    t = np.clip((r - 40) / 15.0, 0.0, 1.0)
    left, right = 12 + 13 * t, 38 - 13 * t
    lateral = np.where(r <= 55, 10.0 * np.minimum(np.abs(c - left), np.abs(c - right)), 10.0 * np.abs(c - 25))
    return (rows - r) * fall + lateral


def _acc_and_down(dem):
    filled = wd.fill_depressions(dem)
    down = wd.flow_directions(filled, DX, DY)
    acc = wd.flow_accumulation(filled, down)
    return down, acc


@unittest.skipUnless(HAVE_NUMPY, "needs numpy")
class TestOutletCheck(unittest.TestCase):
    def setUp(self):
        self.dem = y_junction()
        self.down, self.acc = _acc_and_down(self.dem)
        w = self.dem.shape[1]
        # the junction cell: the one whose two inflowing cells are both big branches
        self.junction = next(i for i in range(self.down.size) if len([j for j in np.flatnonzero(self.down == i) if self.acc[j] > 300]) == 2)
        self.jr, self.jc = divmod(self.junction, w)

    def _check(self, row, col):
        res = wd.delineate(self.dem, DX, DY, row=row, col=col, snap_radius_m=0, min_accumulation=5)
        self.assertTrue(res["success"], res)
        return res

    def test_an_outlet_on_the_junction_reports_the_branches(self):
        at = self._check(self.jr, self.jc)["outlet_check"]["confluence_at_outlet"]
        self.assertIsNotNone(at)
        self.assertEqual(at["branches"], 2)
        self.assertGreater(at["outlet_area_km2"], at["largest_branch_km2"])
        # two near-equal arms: the larger one carries well under 90 % of the junction's area
        self.assertLess(at["largest_branch_km2"], at["outlet_area_km2"] * 0.9)

    def test_an_outlet_two_cells_below_the_junction_says_a_confluence_lies_just_above(self):
        """The case of the real catchment: the snapped outlet is a cell or two below the junction, so the junction itself is not at the outlet."""
        res = self._check(self.jr + 2, self.jc)
        check = res["outlet_check"]
        self.assertIsNone(check["confluence_at_outlet"])
        self.assertIsNone(check["confluence_downstream"])
        self.assertEqual(check["confluence_upstream"]["cells_above_outlet"], 2)
        self.assertLess(check["confluence_upstream"]["largest_branch_km2"], check["confluence_upstream"]["outlet_area_km2"] * 0.9)

    def test_an_outlet_well_below_the_junction_is_quiet(self):
        check = self._check(self.jr + 8, self.jc)["outlet_check"]
        self.assertEqual(check, {"confluence_at_outlet": None, "confluence_upstream": None, "confluence_downstream": None})

    def test_an_outlet_one_or_two_cells_above_the_junction_warns_that_a_tributary_joins_below(self):
        above = next(i for i in np.flatnonzero(self.down == self.junction) if self.acc[i] > 300)      # the arm cell flowing into the junction: one cell above
        r, c = divmod(above, self.dem.shape[1])
        res = self._check(r, c)
        jump = res["outlet_check"]["confluence_downstream"]
        self.assertIsNotNone(jump)
        self.assertEqual(jump["cells_below_outlet"], 1)
        self.assertGreater(jump["area_there_km2"], jump["outlet_area_km2"] * 1.1)

    def test_a_straight_valley_has_nothing_to_report(self):
        r, c = np.indices((80, 50))
        dem = (80 - r) * 0.5 + 10.0 * np.abs(c - 25)
        res = wd.delineate(dem, DX, DY, row=60, col=25, snap_radius_m=0, min_accumulation=5)
        self.assertEqual(res["outlet_check"], {"confluence_at_outlet": None, "confluence_upstream": None, "confluence_downstream": None})


@unittest.skipUnless(HAVE_NUMPY, "needs numpy")
class TestWarningsSayIt(unittest.TestCase):
    BASE = types.MappingProxyType({"area_km2": 1.0, "touches_dem_edge": False, "snapped_to_channel": True, "snap_moved_m": 0, "H_m": 10.0})

    def test_confluence_at_the_outlet_becomes_a_plain_warning(self):
        res = dict(self.BASE, outlet_check={"confluence_at_outlet": {"branches": 2, "largest_branch_km2": 78.7, "other_branches_km2": 23.1, "outlet_area_km2": 101.9}, "confluence_downstream": None})
        text = " ".join(hydrology_warnings(res, 30))
        self.assertIn("sits on a confluence", text)
        self.assertIn("78.7", text)
        self.assertIn("101.9", text)

    def test_a_confluence_just_above_the_outlet_becomes_a_plain_warning(self):
        res = dict(self.BASE, outlet_check={"confluence_at_outlet": None, "confluence_downstream": None, "confluence_upstream": {
            "branches": 2, "outlet_area_km2": 101.9, "area_at_junction_km2": 101.9, "largest_branch_km2": 78.7, "other_branches_km2": 23.1, "cells_above_outlet": 1, "distance_m": 30.0}})
        text = " ".join(hydrology_warnings(res, 30))
        self.assertIn("A confluence lies 30 m above the outlet", text)
        self.assertIn("78.7", text)

    def test_a_tributary_below_the_outlet_becomes_a_plain_warning(self):
        res = dict(self.BASE, outlet_check={"confluence_at_outlet": None, "confluence_downstream": {"cells_below_outlet": 1, "distance_m": 30.0, "outlet_area_km2": 78.7, "area_there_km2": 101.9}})
        self.assertIn("A tributary joins 30 m below the outlet", " ".join(hydrology_warnings(res, 30)))

    def test_no_check_no_extra_warning(self):
        res = dict(self.BASE)
        self.assertNotIn("confluence", " ".join(hydrology_warnings(res, 30)))


if __name__ == "__main__":
    unittest.main()
