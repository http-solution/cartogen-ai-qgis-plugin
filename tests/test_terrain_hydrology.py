"""PLAN-023 R4: known-answer tests of the terrain and flood arithmetic (terrain_hydrology.py), offline, numpy only."""
import unittest

try:
    import numpy as np
    HAVE_NUMPY = True
except ImportError:
    HAVE_NUMPY = False

if HAVE_NUMPY:
    from cartogen_ai.core.agent.tools import terrain_hydrology as th


def v_valley(rows=9, cols=9, slope=1.0):
    """A V-shaped valley draining south: the channel is the middle column, elevation = distance from it x slope plus a gentle fall toward the south edge."""
    z = np.zeros((rows, cols))
    mid = cols // 2
    for r in range(rows):
        for c in range(cols):
            z[r, c] = abs(c - mid) * slope + (rows - 1 - r) * 0.01
    return z


@unittest.skipUnless(HAVE_NUMPY, "requires numpy")
class TestStreamsAndHand(unittest.TestCase):
    def setUp(self):
        self.dem = v_valley()
        self.prep = th.prepare(self.dem, 30.0, 30.0)

    def test_the_channel_is_the_valley_floor(self):
        channel = th.channel_mask(self.prep["acc"], 6)
        self.assertTrue(channel[3:, 4].all())                  # the middle column collects the slopes on both sides
        self.assertFalse(channel[:, 0].any())

    def test_hand_is_the_distance_from_the_channel_in_a_v_valley(self):
        channel = th.channel_mask(self.prep["acc"], 6)
        out = th.hand(self.dem, self.prep, channel)
        for d in range(1, 4):                                  # d cells east or west of the channel: about d metres higher (the 0.01 m/row fall is the same on both)
            self.assertAlmostEqual(out[6, 4 + d], d, delta=0.05)
            self.assertAlmostEqual(out[6, 4 - d], d, delta=0.05)
        self.assertAlmostEqual(out[6, 4], 0.0, delta=1e-9)

    def test_a_stream_line_follows_the_channel_and_is_one_order_one_line(self):
        channel = th.channel_mask(self.prep["acc"], 6)
        lines = th.stream_lines(self.prep, channel, 30.0, 30.0)
        self.assertGreaterEqual(len(lines), 1)
        main = max(lines, key=lambda x: x["length_m"])
        self.assertTrue(all(c == 4 for _r, c in main["cells"]))
        self.assertEqual(main["strahler"], 1)
        self.assertAlmostEqual(main["length_m"], 30.0 * (len(main["cells"]) - 1))

    def test_two_tributaries_meeting_raise_the_order_to_two(self):
        # a Y: two heads at the top that join, then one trunk south
        z = np.full((9, 9), 20.0)
        for r in range(4):
            z[r, 2], z[r, 6] = 10 - r * 0.5, 10 - r * 0.5
        for k in range(1, 4):
            z[3 + k, 2 + k], z[3 + k, 6 - k] = 8.5 - k * 0.4, 8.5 - k * 0.4
        for r in range(7, 9):
            z[r, 4] = 6.5 - (r - 7) * 0.4
        prep = th.prepare(z, 30.0, 30.0)
        lines = th.stream_lines(prep, th.channel_mask(prep["acc"], 3), 30.0, 30.0)
        self.assertEqual(max(x["strahler"] for x in lines), 2)

    def test_a_threshold_below_one_cell_is_refused(self):
        with self.assertRaises(ValueError):
            th.channel_mask(self.prep["acc"], 0)

    def test_a_tiny_dem_is_refused(self):
        with self.assertRaises(ValueError):
            th.prepare(np.zeros((2, 2)), 30.0, 30.0)


@unittest.skipUnless(HAVE_NUMPY, "requires numpy")
class TestSubbasins(unittest.TestCase):
    def test_every_cell_that_drains_to_a_channel_belongs_to_exactly_one_reach_and_a_reach_owns_its_own_cells(self):
        dem = v_valley()
        prep = th.prepare(dem, 30.0, 30.0)
        channel = th.channel_mask(prep["acc"], 6)
        lines = th.stream_lines(prep, channel, 30.0, 30.0)
        labels = th.subbasin_labels(prep, channel, lines)
        for k, line in enumerate(lines, start=1):
            r, c = line["cells"][0]
            self.assertEqual(int(labels[r, c]), k)
        draining = np.isfinite(th.hand(dem, prep, channel))             # HAND is finite exactly where the flow meets a channel
        self.assertTrue(((labels > 0) == draining).all())
        self.assertEqual(int(labels.max()), len(lines))

    def test_a_branching_network_gives_one_sub_basin_per_reach_that_partitions_the_drained_ground(self):
        z = np.full((9, 9), 20.0)
        for r in range(4):
            z[r, 2], z[r, 6] = 10 - r * 0.5, 10 - r * 0.5
        for k in range(1, 4):
            z[3 + k, 2 + k], z[3 + k, 6 - k] = 8.5 - k * 0.4, 8.5 - k * 0.4
        for r in range(7, 9):
            z[r, 4] = 6.5 - (r - 7) * 0.4
        prep = th.prepare(z, 30.0, 30.0)
        channel = th.channel_mask(prep["acc"], 3)
        lines = th.stream_lines(prep, channel, 30.0, 30.0)
        labels = th.subbasin_labels(prep, channel, lines)
        self.assertGreaterEqual(len(lines), 3)
        self.assertEqual(sorted(set(labels.ravel().tolist()) - {0}), list(range(1, len(lines) + 1)))
        self.assertEqual(int((labels > 0).sum()), int(np.isfinite(th.hand(z, prep, channel)).sum()))


@unittest.skipUnless(HAVE_NUMPY, "requires numpy")
class TestBathtub(unittest.TestCase):
    def bowl(self):
        z = np.full((5, 5), 5.0)
        z[1:4, 1:4] = 2.0
        z[2, 2] = 0.0
        return z

    def test_a_level_of_one_floods_only_the_centre_cell_at_one_metre_depth(self):
        out = th.bathtub(self.bowl(), 1.0, [(2, 2)])
        self.assertEqual(int(out["flooded"].sum()), 1)
        self.assertAlmostEqual(out["depth"][2, 2], 1.0)

    def test_a_level_of_three_floods_the_whole_bowl_with_known_depths(self):
        out = th.bathtub(self.bowl(), 3.0, [(2, 2)])
        self.assertEqual(int(out["flooded"].sum()), 9)
        self.assertAlmostEqual(out["depth"][2, 2], 3.0)
        self.assertAlmostEqual(out["depth"][1, 1], 1.0)
        self.assertEqual(float(out["depth"][0, 0]), 0.0)

    def test_a_separate_pit_below_the_level_is_not_flooded_and_is_counted(self):
        z = np.full((7, 7), 5.0)
        z[2:5, 2:5] = 2.0
        z[3, 3] = 0.0
        z[0, 0] = 1.0                                          # a pit in the corner, walled off from the bowl by the rim
        out = th.bathtub(z, 3.0, [(3, 3)])
        self.assertFalse(out["flooded"][0, 0])
        self.assertEqual((out["excluded_cells"], out["excluded_components"]), (1, 1))

    def test_a_source_above_the_level_floods_nothing_and_is_listed(self):
        out = th.bathtub(self.bowl(), 1.0, [(0, 0)])
        self.assertEqual(int(out["flooded"].sum()), 0)
        self.assertEqual(out["dry_sources"], [(0, 0)])

    def test_connectivity_four_does_not_cross_a_diagonal_gap(self):
        z = np.full((3, 3), 5.0)
        z[0, 0] = z[1, 1] = 0.0
        self.assertEqual(int(th.bathtub(z, 1.0, [(0, 0)], 4)["flooded"].sum()), 1)
        self.assertEqual(int(th.bathtub(z, 1.0, [(0, 0)], 8)["flooded"].sum()), 2)

    def test_depth_classes_follow_the_edges(self):
        depth = np.array([[0.2, 0.5, 1.0, 1.5, 2.4, 2.5, 4.0, 0.0]])
        flooded = depth > 0
        out = th.depth_classes(depth, flooded)
        self.assertEqual(out.tolist(), [[1, 2, 2, 3, 3, 4, 4, 0]])
        with self.assertRaises(ValueError):
            th.depth_classes(depth, flooded, edges=(1.5, 0.5))


@unittest.skipUnless(HAVE_NUMPY, "requires numpy")
class TestCutFill(unittest.TestCase):
    def test_a_constant_two_metre_rise_over_a_hundred_30_m_cells_is_180000_m3_of_fill(self):
        before = np.zeros((10, 10))
        out = th.cut_fill(before, before + 2.0, 900.0)
        self.assertAlmostEqual(out["fill_m3"], 180000.0)
        self.assertEqual(out["cut_m3"], 0.0)
        self.assertAlmostEqual(out["net_m3"], 180000.0)

    def test_half_up_half_down_by_one_metre_gives_equal_cut_and_fill_of_45000_m3(self):
        before = np.zeros((10, 10))
        after = before.copy()
        after[:5, :] = 1.0
        after[5:, :] = -1.0
        out = th.cut_fill(before, after, 900.0)
        self.assertAlmostEqual(out["fill_m3"], 45000.0)
        self.assertAlmostEqual(out["cut_m3"], 45000.0)
        self.assertAlmostEqual(out["net_m3"], 0.0)

    def test_nodata_and_cells_outside_the_boundary_are_left_out_and_counted(self):
        before = np.zeros((4, 4))
        after = np.ones((4, 4))
        after[0, 0] = np.nan
        mask = np.ones((4, 4), dtype=bool)
        mask[:, 3] = False
        out = th.cut_fill(before, after, 100.0, mask)
        self.assertEqual(out["cells_used"], 11)
        self.assertEqual(out["cells_left_out"], 5)
        self.assertAlmostEqual(out["fill_m3"], 11 * 100.0)

    def test_surfaces_of_different_size_are_refused(self):
        with self.assertRaises(ValueError):
            th.cut_fill(np.zeros((2, 2)), np.zeros((3, 3)), 1.0)


if __name__ == "__main__":
    unittest.main()
