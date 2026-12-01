"""Cross-sections from a DEM, the reach solve and the corridor depth (PLAN-075 items C2 and C3; src/cartogen_ai/core/agent/tools/reach_hydraulics.py) on synthetic valleys with known answers.

A straight V-shaped valley, side slope 10 horizontal to 1 vertical (1 m of rise per 10 m cell), falling at a chosen bed slope. The reference depth is Manning's normal depth of a triangular
channel, solved here by a plain bisection that shares no code with the solver. Pure numpy; skipped without numpy."""
import math
import unittest

try:
    import numpy as np
    HAVE_NUMPY = True
except ImportError:
    HAVE_NUMPY = False

if HAVE_NUMPY:
    from cartogen_ai.core.agent.tools import reach_hydraulics as rh
    from cartogen_ai.core.agent.tools import terrain_hydrology as th

DX = 10.0
SIDE = 10.0          # horizontal per vertical
N = 0.035


def v_valley(rows=80, cols=61, slope=0.002):
    r, c = np.indices((rows, cols))
    return (rows - r) * DX * slope + np.abs(c - cols // 2) * DX / SIDE


def tri_q(y, s, n=N):
    a, p = SIDE * y * y, 2 * y * math.sqrt(1 + SIDE * SIDE)
    return (1.0 / n) * a ** (5 / 3) / p ** (2 / 3) * math.sqrt(s)


def tri_depth(q, s, n=N):
    lo, hi = 1e-6, 30.0
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if tri_q(mid, s, n) < q:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def path(rows=80, col=30):
    return [(r, col) for r in range(rows)]


@unittest.skipUnless(HAVE_NUMPY, "needs numpy")
class TestSections(unittest.TestCase):
    def test_a_section_is_a_v_with_the_right_stations_and_the_thalweg_at_the_path(self):
        built = rh.build_sections(v_valley(), DX, DX, path(), 50.0, 100.0, N, N)
        stations, z, n = built["sections"][3]
        self.assertEqual(len(stations), 21)
        self.assertAlmostEqual(stations[10], 100.0)
        self.assertAlmostEqual(z[10], built["thalweg"][3])
        self.assertAlmostEqual(z[11] - z[10], 1.0, places=6)           # one metre of rise per 10 m cell
        self.assertAlmostEqual(z[9] - z[10], 1.0, places=6)
        self.assertEqual(len(n), 20)

    def test_a_half_width_that_is_not_whole_cells_is_rounded_so_the_centre_is_a_station(self):
        built = rh.build_sections(v_valley(), DX, DX, path(), 50.0, 33.0, N, N)
        stations, z, _n = built["sections"][2]
        self.assertEqual(len(stations), 7)                              # 3 cells each side
        self.assertAlmostEqual(z[3], built["thalweg"][2])

    def test_the_channel_gets_its_own_roughness_and_the_overbanks_theirs(self):
        built = rh.build_sections(v_valley(), DX, DX, path(), 50.0, 100.0, 0.03, 0.09)
        n = built["sections"][2][2]
        self.assertIn(0.03, n)
        self.assertIn(0.09, n)
        self.assertEqual(n[0], 0.09)
        self.assertEqual(n[10], 0.03)

    def test_a_section_that_leaves_the_dem_is_refused_in_plain_words(self):
        with self.assertRaisesRegex(ValueError, "leaves the DEM"):
            rh.build_sections(v_valley(), DX, DX, path(col=5), 50.0, 100.0, N, N)

    def test_a_path_too_short_for_the_spacing_is_refused(self):
        with self.assertRaisesRegex(ValueError, "too short"):
            rh.build_sections(v_valley(), DX, DX, path(rows=6), 50.0, 100.0, N, N)

    def test_too_many_sections_are_refused_with_the_remedy(self):
        with self.assertRaisesRegex(ValueError, "section spacing"):
            rh.build_sections(v_valley(rows=900), DX, DX, path(rows=900), 10.0, 50.0, N, N)


@unittest.skipUnless(HAVE_NUMPY, "needs numpy")
class TestSolve(unittest.TestCase):
    def test_uniform_subcritical_flow_gives_manning_normal_depth_all_along_the_reach(self):
        s, y = 0.002, 2.0
        q = tri_q(y, s)
        built = rh.build_sections(v_valley(slope=s), DX, DX, path(), 50.0, 100.0, N, N)
        solved = rh.solve_reach(built, q)
        self.assertEqual(solved["regime"], "subcritical")
        for row in solved["rows"]:
            self.assertAlmostEqual(row["depth"], tri_depth(q, s), delta=0.02)
            self.assertLess(row["froude"], 1.0)
        self.assertAlmostEqual(solved["rows"][5]["velocity"], q / (SIDE * y * y), delta=0.03)

    def test_uniform_supercritical_flow_is_found_and_solved_from_the_upstream_end(self):
        s = 0.03
        q = tri_q(2.0, 0.002)                                          # the same flow on a steep bed
        built = rh.build_sections(v_valley(slope=s), DX, DX, path(), 50.0, 100.0, N, N)
        solved = rh.solve_reach(built, q)
        self.assertEqual(solved["regime"], "supercritical")
        for row in solved["rows"]:
            self.assertAlmostEqual(row["depth"], tri_depth(q, s), delta=0.02)
            self.assertGreater(row["froude"], 1.0)

    def test_a_reach_that_changes_regime_is_flagged_and_says_jumps_are_not_modelled(self):
        rows, cols = 80, 61
        r, c = np.indices((rows, cols))
        s_up, s_down = 0.03, 0.002
        fall = np.where(r < 40, (40 - r) * DX * s_up + 40 * DX * s_down, (rows - r) * DX * s_down)
        dem = fall + np.abs(c - 30) * DX / SIDE
        built = rh.build_sections(dem, DX, DX, path(), 50.0, 100.0, N, N)
        solved = rh.solve_reach(built, tri_q(2.0, 0.002))
        self.assertEqual(solved["regime"], "mixed")
        self.assertTrue(any("jump" in w for w in solved["warnings"]))

    def test_a_flat_reach_without_a_boundary_is_refused_and_with_one_it_runs(self):
        dem = v_valley(slope=0.0)
        built = rh.build_sections(dem, DX, DX, path(), 50.0, 100.0, N, N)
        with self.assertRaisesRegex(ValueError, "flat"):
            rh.solve_reach(built, 20.0)
        solved = rh.solve_reach(built, 20.0, boundary_wse=float(built["thalweg"][-1]) + 2.0)
        self.assertEqual(solved["regime"], "subcritical")

    def test_no_discharge_no_model(self):
        built = rh.build_sections(v_valley(), DX, DX, path(), 50.0, 100.0, N, N)
        with self.assertRaisesRegex(ValueError, "discharge"):
            rh.solve_reach(built, 0.0)

    def test_a_section_too_short_for_the_water_is_flagged(self):
        s = 0.002
        q = tri_q(2.0, s)
        built = rh.build_sections(v_valley(slope=s), DX, DX, path(), 50.0, 10.0, N, N)     # half-width 10 m: the water is 20 m wide each side
        solved = rh.solve_reach(built, q)
        self.assertTrue(any(r["reached_edge"] for r in solved["rows"]))
        self.assertTrue(any("end of the cross-section" in w for w in solved["warnings"]))


@unittest.skipUnless(HAVE_NUMPY, "needs numpy")
class TestCorridor(unittest.TestCase):
    def test_depth_across_the_valley_is_the_solved_level_minus_the_ground(self):
        s, y = 0.002, 2.0
        q = tri_q(y, s)
        dem = v_valley(slope=s)
        p = path()
        built = rh.build_sections(dem, DX, DX, p, 50.0, 100.0, N, N)
        solved = rh.solve_reach(built, q)
        prep = th.prepare(dem, DX, DX)
        channel = np.zeros(dem.shape, dtype=bool)
        for r, c in p:
            channel[r, c] = True
        drain = th.nearest_drainage(prep, channel)
        cells = [r * dem.shape[1] + c for r, c in p]
        depth, speed = rh.corridor_depth(dem, drain, cells, built, solved, DX, DX, 100.0)
        self.assertAlmostEqual(float(depth[40, 30]), y, delta=0.05)
        self.assertAlmostEqual(float(depth[40, 29]), y - 1.0, delta=0.05)
        self.assertAlmostEqual(float(depth[40, 31]), y - 1.0, delta=0.05)
        self.assertTrue(np.isnan(depth[40, 28]))                       # the water just reaches this cell: no depth
        self.assertTrue(np.isnan(depth[40, 10]))                       # far above the water
        self.assertAlmostEqual(float(speed[40, 30]), q / (SIDE * y * y), delta=0.05)
        self.assertGreater(int(np.isfinite(depth).sum()), 100)


@unittest.skipUnless(HAVE_NUMPY, "needs numpy")
class TestNearestDrainage(unittest.TestCase):
    def test_every_cell_of_a_v_valley_drains_to_the_channel_cell_in_its_own_row_or_below(self):
        dem = v_valley()
        prep = th.prepare(dem, DX, DX)
        channel = np.zeros(dem.shape, dtype=bool)
        channel[:, 30] = True
        drain = th.nearest_drainage(prep, channel)
        w = dem.shape[1]
        for r, c in ((10, 5), (40, 20), (70, 55)):
            d = int(drain[r * w + c])
            self.assertGreaterEqual(d, 0)
            self.assertEqual(d % w, 30)
            self.assertGreaterEqual(d // w, r)


if __name__ == "__main__":
    unittest.main()
