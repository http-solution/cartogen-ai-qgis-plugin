"""The watershed window grows until the basin is closed (2026-12-04 portability study): block means, the growth radii, the closure rule and the cell budget, on a synthetic valley with a known basin."""
import unittest

try:
    import numpy as np
except ImportError:                      # the plain offline job has no numpy; the live QGIS job does
    np = None

from cartogen_ai.core.agent.tools import watershed_delineation as wd


def valley(rows=240, cols=240, cell=10.0):
    """A V valley draining to an outlet at the bottom of the axis, closed by a ridge at |x| = 40 cells and at y = 60 cells above the outlet. Rows count down from y = +rows/2.
    The sideways slope (0.5 per cell) is far steeper than the slope along the axis (0.01 per cell), so D8 sends every cell straight sideways to the axis and then down it: the basin of the
    outlet is exactly the cells with |x| <= 40 and 0 <= y <= 60, 81 x 61 cells (a gentler sideways slope would send water diagonally and shrink it)."""
    ys, xs = np.mgrid[0:rows, 0:cols]
    y = (rows // 2) - ys
    x = xs - cols // 2
    ax = np.abs(x)
    lateral = np.where(ax <= 40, 0.5 * ax, 0.5 * 40 - 0.5 * (ax - 40))
    along = np.where(y <= 60, 0.01 * y, 0.01 * 60 - 0.1 * (y - 60))
    return 100.0 + lateral + along, (rows // 2, cols // 2), cell


@unittest.skipIf(np is None, "numpy is not installed here")
class TestBlockMean(unittest.TestCase):
    def test_a_block_mean_averages_and_drops_the_remainder(self):
        a = np.arange(25, dtype=float).reshape(5, 5)
        out = wd.block_mean(a, 2)
        self.assertEqual(out.shape, (2, 2))
        self.assertAlmostEqual(out[0, 0], (0 + 1 + 5 + 6) / 4)

    def test_no_data_is_ignored_inside_a_block_and_a_empty_block_stays_no_data(self):
        a = np.array([[1.0, np.nan], [3.0, np.nan]])
        self.assertAlmostEqual(wd.block_mean(a, 2)[0, 0], 2.0)
        self.assertTrue(np.isnan(wd.block_mean(np.full((2, 2), np.nan), 2)[0, 0]))

    def test_a_factor_of_one_changes_nothing(self):
        a = np.arange(9, dtype=float).reshape(3, 3)
        self.assertTrue((wd.block_mean(a, 1) == a).all())


class TestRadii(unittest.TestCase):
    def test_the_first_radius_leads_and_larger_ones_follow_up_to_the_maximum(self):
        self.assertEqual(wd.growth_radii(8, 40), [8.0, 12.0, 18.0, 27.0, 40.0])
        self.assertEqual(wd.growth_radii(15, 40), [15.0, 18.0, 27.0, 40.0])
        self.assertEqual(wd.growth_radii(5, 12), [5.0, 8.0, 12.0])
        self.assertEqual(wd.growth_radii(8, 8), [8.0])


@unittest.skipIf(np is None, "numpy is not installed here")
class TestGrowing(unittest.TestCase):
    def setUp(self):
        self.dem, (self.row, self.col), self.cell = valley()
        self.extent = (self.dem.shape[1], self.dem.shape[0])
        self.read = lambda x0, y0, x1, y1: self.dem[y0:y1, x0:x1].copy()
        self.true_km2 = 81 * 61 * (self.cell ** 2) / 1e6

    def run_growing(self, radii, max_cells=400_000, snap=0.0):               # snap 0: the outlet stays on the axis cell, so the known basin applies
        return wd.delineate_growing(self.read, self.extent, self.row, self.col, self.cell, self.cell, radii, max_cells, snap_radius_m=snap)

    def test_a_small_first_window_cuts_the_basin_and_growth_recovers_it(self):
        small = wd.delineate(self.dem[self.row - 30:self.row + 31, self.col - 30:self.col + 31], self.cell, self.cell, 30, 30, snap_radius_m=100.0)
        self.assertLess(small["area_km2"], 0.8 * self.true_km2)                          # one fixed small window loses a large share
        grown = self.run_growing([0.3, 0.5, 0.7, 1.0])
        self.assertTrue(grown["growth"]["closed"], grown["growth"])
        self.assertAlmostEqual(grown["area_km2"] / self.true_km2, 1.0, delta=0.06)
        self.assertGreater(len(grown["growth"]["attempts"]), 2)                          # it had to grow, and one more window confirmed the area

    def test_a_basin_is_not_called_closed_until_a_larger_window_agrees(self):
        grown = self.run_growing([0.7])                                                  # one window only: closed cannot be confirmed
        self.assertFalse(grown["growth"]["closed"])

    def test_the_cell_budget_coarsens_the_window_and_says_so(self):
        grown = self.run_growing([0.7, 1.0], max_cells=40_000)
        self.assertGreater(grown["resample_factor"], 1)
        self.assertEqual(grown["analysis_cell_m"][0], self.cell * grown["resample_factor"])
        self.assertAlmostEqual(grown["area_km2"] / self.true_km2, 1.0, delta=0.15)

    def test_a_window_that_would_need_cells_coarser_than_the_limit_stops_growth_and_says_why(self):
        grown = self.run_growing([0.5, 1.0], max_cells=1_500)      # 1 km window = 40,000 cells -> factor 6 -> 60 m; limit is 120 m, so push it further
        wd_limit = wd.MAX_ANALYSIS_CELL_M
        self.assertLessEqual(max(grown["analysis_cell_m"]), wd_limit)
        err = wd.delineate_growing(self.read, self.extent, self.row, self.col, 40.0, 40.0, [3.0], 400, snap_radius_m=100.0)
        self.assertIn("error", err)
        self.assertIn("coarser", err["error"])

    def test_a_full_raster_window_whose_area_still_changed_is_not_called_closed(self):
        """Montana holdout 2026-12-04: the last window was the whole DEM, the basin did not touch the edge, and the area had jumped from the previous window; it was wrongly called closed."""
        res = self.run_growing([0.3, 5.0])                    # 0.3 km cuts the basin; 5 km is the whole 2.4 km raster: it cannot be compared with a larger window
        self.assertAlmostEqual(res["area_km2"] / self.true_km2, 1.0, delta=0.06)
        self.assertFalse(res["growth"]["closed"])
        self.assertIn("still changed", res["growth"]["limit"])

    def test_the_outlet_found_in_the_first_window_is_carried_into_the_coarser_ones(self):
        """The caller's coordinate is 6 cells off the axis; coarse windows must keep the same channel and report the move from the CALLER's coordinate."""
        off = self.run_growing([0.3, 0.5, 0.7, 1.0], max_cells=12_000, snap=100.0)
        self.assertGreater(off["resample_factor"], 1)
        self.assertGreater(off["area_km2"], 0.5 * self.true_km2)      # never the tiny side channel that a fresh snap in a coarse window can land on
        shifted = wd.delineate_growing(self.read, self.extent, self.row, self.col + 6, self.cell, self.cell, [0.3, 0.5, 0.7, 1.0], 12_000, snap_radius_m=100.0)
        self.assertGreater(shifted["area_km2"], 0.5 * self.true_km2)
        self.assertGreaterEqual(shifted["snap_moved_m"], 40.0)         # moved to the axis, measured from where the caller pointed

    def test_a_carried_outlet_searches_further_out_until_it_drains_the_area_the_last_window_gave(self):
        # Montana holdout (2026-12-04): after averaging, the channel lay 5 cells from the carried outlet and a 2-cell search chose a 0.05 km2 side cell.
        dem, (r, c), cell = valley()
        near = wd.delineate(dem, cell, cell, r, c + 5, snap_radius_m=20.0, snap_mode="nearest_main")
        carried = wd.delineate(dem, cell, cell, r, c + 5, snap_radius_m=20.0, snap_mode="nearest_main", keep_area_km2=0.49)
        self.assertLess(near["area_km2"], 0.1)
        self.assertGreater(carried["area_km2"], 0.2)
        self.assertLessEqual(abs(carried["outlet_rc"][1] - c), 1)

    def test_a_dem_that_is_used_up_is_reported_as_the_limit_not_as_closed(self):
        tiny = self.dem[self.row - 70:self.row + 71, self.col - 20:self.col + 21].copy()    # narrower than the basin: the basin touches the layer edge
        res = wd.delineate_growing(lambda x0, y0, x1, y1: tiny[y0:y1, x0:x1].copy(), (tiny.shape[1], tiny.shape[0]), 70, 20, self.cell, self.cell, [0.3, 0.5, 0.7], 400_000, snap_radius_m=100.0)
        self.assertFalse(res["growth"]["closed"])
        self.assertIn("DEM layer", res["growth"]["limit"])


@unittest.skipIf(np is None, "numpy is not installed here")
class TestStreamBurn(unittest.TestCase):
    @staticmethod
    def _plane_and_line():
        """A plane draining south (0.02 per cell) and a diagonal line from the north-west towards the outlet column."""
        ys, _xs = np.mgrid[0:200, 0:200]
        dem = 100.0 - 0.02 * ys
        line = np.zeros((200, 200), dtype=bool)
        for i in range(121):
            line[40 + i // 2, 20 + int(i * 80 / 120)] = True
        return dem, line

    def test_the_burn_cuts_only_the_line_cells_and_leaves_no_data_alone(self):
        dem = np.array([[5.0, 5.0], [np.nan, 5.0]])
        out = wd.burn_streams(dem, np.array([[True, False], [True, False]]), 3.0)
        self.assertEqual(out[0, 0], 2.0)
        self.assertEqual(out[0, 1], 5.0)
        self.assertTrue(np.isnan(out[1, 0]))
        with self.assertRaises(ValueError):
            wd.burn_streams(dem, np.zeros((3, 3), dtype=bool), 3.0)

    def test_block_any_marks_a_coarse_cell_when_any_fine_cell_has_a_line(self):
        m = np.zeros((4, 4), dtype=bool)
        m[1, 3] = True
        self.assertEqual(wd.block_any(m, 2).tolist(), [[False, True], [False, False]])
        self.assertTrue((wd.block_any(m, 1) == m).all())

    def test_a_burned_line_collects_water_the_bare_terrain_sends_elsewhere(self):
        dem, line = self._plane_and_line()
        read = lambda x0, y0, x1, y1: dem[y0:y1, x0:x1].copy()                                    # noqa: E731
        streams = lambda x0, y0, x1, y1: line[y0:y1, x0:x1].copy()                                # noqa: E731
        bare = wd.delineate_growing(read, (200, 200), 100, 100, 10.0, 10.0, [1.5], 10**6, snap_radius_m=0.0)
        burned = wd.delineate_growing(read, (200, 200), 100, 100, 10.0, 10.0, [1.5], 10**6, snap_radius_m=0.0, read_streams=streams, burn_depth_m=10.0)
        self.assertEqual(burned["window_origin"], (0, 0))
        self.assertTrue(burned["mask"][41, 21])                  # the far end of the line, 60 rows up and 80 columns away, now drains to the outlet
        self.assertFalse(bare["mask"][41, 21])                   # on the bare plane it drains straight south, away from it
        self.assertGreater(burned["area_km2"], bare["area_km2"])
        self.assertGreater(burned["burned_cells"], 50)
        self.assertEqual(bare["burned_cells"], 0)

    def test_no_depth_means_no_burn(self):
        dem, line = self._plane_and_line()
        read = lambda x0, y0, x1, y1: dem[y0:y1, x0:x1].copy()                                    # noqa: E731
        streams = lambda x0, y0, x1, y1: line[y0:y1, x0:x1].copy()                                # noqa: E731
        a = wd.delineate_growing(read, (200, 200), 100, 100, 10.0, 10.0, [1.5], 10**6, snap_radius_m=0.0)
        b = wd.delineate_growing(read, (200, 200), 100, 100, 10.0, 10.0, [1.5], 10**6, snap_radius_m=0.0, read_streams=streams, burn_depth_m=0.0)
        self.assertEqual(a["area_km2"], b["area_km2"])


class TestNextStep(unittest.TestCase):
    def test_a_basin_that_did_not_close_is_never_sent_on_to_a_peak_flow(self):
        from cartogen_ai.core.agent.tools import watershed_tools as wt
        text = wt.next_step_text(False)
        self.assertIn("do NOT compute a peak flow", text)
        self.assertNotIn("calculate_rational_watershed_peak_flow", text)
        self.assertIn("larger DEM", text)

    def test_a_closed_basin_goes_on_to_the_peak_flow_inputs_as_before(self):
        from cartogen_ai.core.agent.tools import watershed_tools as wt
        self.assertIn("calculate_rational_watershed_peak_flow", wt.next_step_text(True))


if __name__ == "__main__":
    unittest.main()


@unittest.skipIf(np is None, "numpy is not installed here")
class TestReferenceArea(unittest.TestCase):
    """A known (published) area picks the gauged stream among nearby ones, and says so when none matches."""

    def _acc(self):
        acc = np.ones((41, 41))
        acc[20, 10:31] = np.arange(1, 22) * 10          # a stream along row 20, drainage growing to the east
        acc[24, 10:31] = 600                            # a bigger parallel stream four cells south
        return acc

    def test_the_stream_cell_whose_basin_matches_the_reference_is_chosen_not_the_biggest_one(self):
        acc = self._acc()
        r, c, picked = wd.pick_by_reference(acc, 20, 20, 0.001, 0.1, (24, 20), min_accumulation=5, radius_m=300, cell_m=30)
        self.assertTrue(picked)
        self.assertAlmostEqual(acc[r, c] * 0.001, 0.1, delta=0.01)

    def test_with_no_cell_near_the_reference_the_current_outlet_is_kept(self):
        acc = self._acc()
        r, c, picked = wd.pick_by_reference(acc, 20, 20, 0.001, 50.0, (24, 20), min_accumulation=5, radius_m=300, cell_m=30)
        self.assertEqual((r, c, picked), (24, 20, False))

    def test_a_current_outlet_already_within_tolerance_is_not_replaced(self):
        acc = self._acc()
        r, c, picked = wd.pick_by_reference(acc, 20, 20, 0.001, 0.6, (24, 20), min_accumulation=5, radius_m=300, cell_m=30)
        self.assertEqual((r, c, picked), (24, 20, False))


@unittest.skipIf(np is None, "numpy is not installed here")
class TestCarriedOutletKeepsTheSmallStream(unittest.TestCase):
    """England north 26013: a small gauged stream beside a river holding several times its drainage."""

    def _acc(self):
        acc = np.ones((41, 41))
        acc[20, 5:36] = 300          # the small stream, drainage 300 cells
        acc[24, 5:36] = 1500         # a river four cells south, 5x larger
        return acc

    def test_without_an_anchor_the_larger_river_wins_as_before(self):
        r, _c, _m, _on = wd.snap_to_channel(self._acc(), 20, 20, 6, 25, mode="nearest_main")
        self.assertEqual(r, 24)

    def test_with_the_previous_area_as_anchor_the_stream_of_that_size_is_kept(self):
        r, _c, _m, _on = wd.snap_to_channel(self._acc(), 20, 20, 6, 25, mode="nearest_main", anchor_cells=150)
        self.assertEqual(r, 20)

    def test_an_anchor_no_cell_in_the_circle_reaches_falls_back_to_the_old_rule(self):
        r, _c, _m, _on = wd.snap_to_channel(self._acc(), 20, 20, 6, 25, mode="nearest_main", anchor_cells=5000)
        self.assertEqual(r, 24)


@unittest.skipIf(np is None, "numpy is not installed here")
class TestSnapToSuppliedLine(unittest.TestCase):
    def _acc(self):
        acc = np.ones((41, 41))
        acc[20, 5:36] = 300          # a small stream
        acc[24, 5:36] = 1500         # a river four cells away
        return acc

    def test_a_line_far_smaller_than_the_main_one_in_the_circle_is_not_taken_even_when_nearer(self):
        lines = np.zeros((41, 41), dtype=bool)
        lines[20, 5:36] = True          # 300 cells, nearer
        lines[24, 5:36] = True          # 1500 cells: the main line
        r, _c, _m, on = wd.snap_to_line(self._acc(), lines, 21, 20, 6, 25)
        self.assertEqual((r, on), (24, True))

    def test_cells_too_small_to_be_a_channel_and_a_circle_with_no_line_give_none(self):
        lines = np.zeros((41, 41), dtype=bool)
        lines[10, 5:36] = True       # a line, but draining 1 cell each
        self.assertIsNone(wd.snap_to_line(self._acc(), lines, 10, 20, 3, 25))
        self.assertIsNone(wd.snap_to_line(self._acc(), np.zeros((41, 41), dtype=bool), 20, 20, 6, 25))

    def test_an_anchor_prefers_a_line_cell_of_the_known_size(self):
        acc = self._acc()
        acc[19, 5:36] = 40           # a tiny tributary line right beside the stream
        lines = np.zeros((41, 41), dtype=bool)
        lines[19, 5:36] = True
        lines[20, 5:36] = True
        self.assertEqual(wd.snap_to_line(acc, lines, 19, 20, 5, 25)[0], 20)          # the tiny tributary line (40 cells) is below half the main line (300)
        self.assertEqual(wd.snap_to_line(acc, lines, 19, 20, 5, 25, anchor_cells=150)[0], 20)


@unittest.skipIf(np is None, "numpy is not installed here")
class TestSnapToSuppliedLineMainOnly(unittest.TestCase):
    """The second version: a small line cell beside the main river is not taken."""

    def test_a_tiny_drain_line_right_beside_the_gauge_does_not_win_over_the_river_line(self):
        acc = np.ones((41, 41))
        acc[20, 5:36] = 1000          # the river
        acc[21, 5:36] = 40            # a drain line one cell from the gauge point
        lines = np.zeros((41, 41), dtype=bool)
        lines[20, 5:36] = True
        lines[21, 5:36] = True
        self.assertEqual(wd.snap_to_line(acc, lines, 21, 20, 6, 25)[0], 20)

    def test_two_lines_of_similar_size_pick_the_nearer_one(self):
        acc = np.ones((41, 41))
        acc[20, 5:36] = 1000
        acc[24, 5:36] = 700
        lines = np.zeros((41, 41), dtype=bool)
        lines[20, 5:36] = True
        lines[24, 5:36] = True
        self.assertEqual(wd.snap_to_line(acc, lines, 23, 20, 6, 25)[0], 24)
