"""Known-answer tests of the plugin's own one-dimensional steady hydraulic core (PLAN-075 item C1; src/cartogen_ai/core/agent/tools/open_channel_hydraulics.py). Pure Python, no QGIS.

The reference answers are closed-form or computed here by a method that shares no code with the solver: Manning's equation solved by a plain bisection written in the test, the critical depth of a
rectangle (Q^2 / g b^2)^(1/3), and an independent fourth-order Runge-Kutta integration of the gradually varied flow equation dy/dx = (S0 - Sf) / (1 - Fr^2) for a backwater curve."""
import math
import unittest
from itertools import pairwise

from cartogen_ai.core.agent.tools import open_channel_hydraulics as oc

G = oc.G


def rect(b, bed=0.0, wall=10.0):
    """Rectangular channel b metres wide with walls `wall` metres high; stations and elevations of an irregular section."""
    return [0.0, 0.0, b, b], [bed + wall, bed, bed, bed + wall]


def rect_section(b, n, bed=0.0):
    x, z = rect(b, bed)
    return x, z, n


def manning_q(b, y, n, s):
    a, p = b * y, b + 2 * y
    return (1.0 / n) * a ** (5.0 / 3.0) / p ** (2.0 / 3.0) * math.sqrt(s)


def manning_depth(b, q, n, s):
    lo, hi = 1e-6, 50.0
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if manning_q(b, mid, n, s) < q:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


class TestSectionProperties(unittest.TestCase):
    def test_a_rectangle_has_the_textbook_area_perimeter_and_top_width(self):
        x, z = rect(10.0)
        pr = oc.properties(x, z, 0.03, 2.0)
        self.assertAlmostEqual(pr["area"], 20.0, places=9)
        self.assertAlmostEqual(pr["perimeter"], 14.0, places=9)
        self.assertAlmostEqual(pr["top_width"], 10.0, places=9)
        self.assertAlmostEqual(pr["conveyance"], (1 / 0.03) * 20.0 ** (5 / 3) / 14.0 ** (2 / 3), places=6)
        self.assertAlmostEqual(pr["alpha"], 1.0, places=9)

    def test_a_triangle_is_clipped_where_the_water_meets_the_ground(self):
        pr = oc.properties([0, 5, 10], [5, 0, 5], 0.03, 2.0)       # a V: at depth 2 the water is 4 m wide
        self.assertAlmostEqual(pr["top_width"], 4.0, places=9)
        self.assertAlmostEqual(pr["area"], 4.0, places=9)
        self.assertAlmostEqual(pr["perimeter"], 2 * math.hypot(2.0, 2.0 * 5 / 5), places=9)

    def test_subdivisions_are_contiguous_runs_so_two_overbanks_of_one_n_are_not_merged(self):
        # left overbank 2 m high from x 0-10, channel bed 0 from 10-20 with vertical banks, right overbank from 20-30; water at 3 m
        x, z = [0, 10, 10, 20, 20, 30], [2, 2, 0, 0, 2, 2]
        n = [0.1, 0.03, 0.03, 0.03, 0.1]
        pr = oc.properties(x, z, n, 3.0)
        overbank = (1 / 0.1) * 10.0 ** (5 / 3) / 11.0 ** (2 / 3)      # area 10, wetted perimeter 10 + the 1 m wall at the end
        channel = (1 / 0.03) * 30.0 ** (5 / 3) / 14.0 ** (2 / 3)      # area 30, perimeter 2 + 10 + 2
        self.assertAlmostEqual(pr["conveyance"], 2 * overbank + channel, places=6)
        self.assertGreater(pr["alpha"], 1.0)                          # a compound channel has a kinetic-energy coefficient above 1

    def test_water_higher_than_the_end_of_a_section_is_flagged_not_trusted(self):
        pr = oc.properties([0, 5, 10], [3, 0, 3], 0.03, 5.0)
        self.assertTrue(pr["reached_edge"])
        self.assertFalse(oc.properties([0, 5, 10], [3, 0, 3], 0.03, 2.0)["reached_edge"])


class TestNormalAndCriticalDepth(unittest.TestCase):
    def test_normal_depth_of_a_rectangle_matches_an_independent_manning_solution(self):
        x, z = rect(10.0)
        wse = oc.normal_depth_wse(x, z, 0.03, 30.0, 0.001)
        self.assertAlmostEqual(wse, manning_depth(10.0, 30.0, 0.03, 0.001), places=4)

    def test_critical_depth_of_a_rectangle_is_q2_over_g_b2_to_the_third(self):
        x, z = rect(10.0)
        self.assertAlmostEqual(oc.critical_wse(x, z, 0.03, 30.0), (30.0 ** 2 / (G * 10.0 ** 2)) ** (1 / 3), places=4)

    def test_the_froude_number_is_one_at_critical_depth(self):
        x, z = rect(10.0)
        wc = oc.critical_wse(x, z, 0.03, 30.0)
        self.assertAlmostEqual(oc.froude(x, z, 0.03, 30.0, wc), 1.0, places=3)

    def test_no_slope_means_no_normal_depth(self):
        x, z = rect(10.0)
        self.assertIsNone(oc.normal_depth_wse(x, z, 0.03, 30.0, 0.0))


class TestProfiles(unittest.TestCase):
    def _channel(self, n_sections, spacing, slope, b=10.0, n=0.03):
        """Sections from the downstream end upstream; the bed rises by slope * spacing from one to the next."""
        sections = [rect_section(b, n, bed=i * slope * spacing) for i in range(n_sections)]
        return sections, [spacing] * (n_sections - 1)

    def test_uniform_subcritical_flow_stays_uniform(self):
        q, s = 30.0, 0.001
        yn = manning_depth(10.0, q, 0.03, s)
        self.assertLess(oc.froude(*rect_section(10.0, 0.03), q, yn), 1.0)
        sections, lengths = self._channel(21, 100.0, s)
        out = oc.profile(sections, lengths, q, boundary_wse=yn)
        for row in out:
            self.assertAlmostEqual(row["depth"], yn, delta=0.005)
            self.assertFalse(row["controlled"])

    def test_uniform_supercritical_flow_stays_uniform_marching_downstream(self):
        q, s = 30.0, 0.02
        yn = manning_depth(10.0, q, 0.03, s)
        self.assertGreater(oc.froude(*rect_section(10.0, 0.03), q, yn), 1.0)
        # sections ordered from upstream to downstream: the bed FALLS by slope * spacing
        sections = [rect_section(10.0, 0.03, bed=-i * s * 50.0) for i in range(15)]
        out = oc.profile(sections, [50.0] * 14, q, boundary_wse=yn, supercritical=True)
        for row in out:
            self.assertAlmostEqual(row["depth"], yn, delta=0.005)
            self.assertGreater(row["froude"], 1.0)

    def test_an_m1_backwater_curve_agrees_with_an_independent_numerical_integration(self):
        b, n, s, q = 10.0, 0.03, 0.001, 30.0
        y_down, spacing, count = 3.0, 50.0, 41
        sections, lengths = self._channel(count, spacing, s, b, n)
        out = oc.profile(sections, lengths, q, boundary_wse=y_down, contraction=0.0, expansion=0.0)

        def dydx(y):
            a = b * y
            sf = (q / ((1 / n) * a ** (5 / 3) / (b + 2 * y) ** (2 / 3))) ** 2
            fr2 = q * q * b / (G * a ** 3)
            return (s - sf) / (1 - fr2)
        # integrate upstream (x decreasing) with RK4, 1 m steps, and compare at every section
        y, ys = y_down, [y_down]
        h = 1.0
        for _ in range(int(spacing * (count - 1))):
            k1 = dydx(y)
            k2 = dydx(y - 0.5 * h * k1)
            k3 = dydx(y - 0.5 * h * k2)
            k4 = dydx(y - h * k3)
            y -= h * (k1 + 2 * k2 + 2 * k3 + k4) / 6.0
            ys.append(y)
        for i, row in enumerate(out):
            self.assertAlmostEqual(row["depth"], ys[int(i * spacing)], delta=0.02, msg=f"section {i}")
        depths = [r["depth"] for r in out]
        self.assertTrue(all(a >= b_ - 1e-9 for a, b_ in pairwise(depths)))     # an M1 curve falls toward normal depth going upstream
        self.assertLess(depths[-1] - manning_depth(b, q, n, s), 0.25)

    def test_not_enough_energy_puts_critical_depth_at_the_section_and_says_so(self):
        q = 30.0
        a = rect_section(10.0, 0.03, bed=0.0)
        b = rect_section(10.0, 0.03, bed=2.0)                      # an adverse step of 2 m over 10 m: the energy cannot carry a subcritical profile over it
        out = oc.profile([a, b], [10.0], q, boundary_wse=1.0)
        self.assertTrue(out[1]["controlled"])
        yc = (q * q / (G * 100.0)) ** (1 / 3)
        self.assertAlmostEqual(out[1]["depth"], yc, places=3)

    def test_a_section_too_short_for_the_water_is_flagged_in_the_profile(self):
        low = ([0.0, 0.0, 10.0, 10.0], [1.5, 0.0, 0.0, 1.5], 0.03)             # walls only 1.5 m high
        out = oc.profile([low, low], [50.0], 30.0, boundary_wse=2.5)
        self.assertTrue(out[0]["reached_edge"])


class TestRefusals(unittest.TestCase):
    def test_stations_must_increase(self):
        with self.assertRaises(ValueError):
            oc.check_section([0, 5, 3], [1, 0, 1], 0.03)

    def test_roughness_must_be_positive_and_match_the_segments(self):
        with self.assertRaises(ValueError):
            oc.check_section([0, 5, 10], [1, 0, 1], 0.0)
        with self.assertRaises(ValueError):
            oc.check_section([0, 5, 10], [1, 0, 1], [0.03, 0.03, 0.03, 0.03])

    def test_a_discharge_of_zero_is_refused_everywhere(self):
        x, z = rect(10.0)
        with self.assertRaises(ValueError):
            oc.normal_depth_wse(x, z, 0.03, 0.0, 0.001)
        with self.assertRaises(ValueError):
            oc.critical_wse(x, z, 0.03, 0.0)
        with self.assertRaises(ValueError):
            oc.profile([rect_section(10.0, 0.03)] * 2, [10.0], 0.0, 1.0)

    def test_reach_lengths_must_match_and_be_positive(self):
        s = rect_section(10.0, 0.03)
        with self.assertRaises(ValueError):
            oc.profile([s, s], [], 30.0, 1.0)
        with self.assertRaises(ValueError):
            oc.profile([s, s], [0.0], 30.0, 1.0)


if __name__ == "__main__":
    unittest.main()
