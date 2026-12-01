"""Design flood core (PLAN-075 item B; src/cartogen_ai/core/agent/tools/hydrology_design.py). Reference answers: the NRCS National Engineering Handbook equations worked by hand here, the printed
Table 16-1 integrated numerically (its area must reproduce the handbook's own 484 against 645.33, and its mass curve column must reproduce itself), unit conversion for the SI peak rate factor, and
volume conservation. Pure Python."""
import math
import unittest
from itertools import pairwise

from cartogen_ai.core.agent.tools import hydrology_design as hd


class TestRunoff(unittest.TestCase):
    def test_cn_80_and_100_mm_by_hand(self):
        s = 25.4 * (1000 / 80 - 10)                                    # 63.5 mm
        ia = 0.2 * s                                                    # 12.7 mm
        self.assertAlmostEqual(hd.scs_storage_mm(80), s, places=9)
        self.assertAlmostEqual(hd.scs_runoff_mm(100.0, 80), (100 - ia) ** 2 / (100 - ia + s), places=9)
        self.assertAlmostEqual(hd.scs_runoff_mm(100.0, 80), 50.54, delta=0.01)

    def test_the_handbook_form_in_inches_gives_the_same_depth(self):
        p_in, cn = 4.0, 75
        s_in = 1000 / cn - 10
        q_in = (p_in - 0.2 * s_in) ** 2 / (p_in + 0.8 * s_in)
        self.assertAlmostEqual(hd.scs_runoff_mm(p_in * 25.4, cn), q_in * 25.4, places=6)

    def test_rain_below_the_initial_abstraction_gives_no_runoff_and_cn_100_gives_all(self):
        self.assertEqual(hd.scs_runoff_mm(10.0, 80), 0.0)
        self.assertAlmostEqual(hd.scs_runoff_mm(37.0, 100), 37.0, places=9)

    def test_a_bad_curve_number_or_negative_rain_is_refused(self):
        for bad in (0, -5, 101):
            with self.assertRaises(ValueError):
                hd.scs_storage_mm(bad)
        with self.assertRaises(ValueError):
            hd.scs_runoff_mm(-1.0, 80)

    def test_composite_cn_is_area_weighted(self):
        self.assertAlmostEqual(hd.composite_cn([1, 3], [60, 80]), 75.0, places=9)
        with self.assertRaises(ValueError):
            hd.composite_cn([1], [60, 80])


class TestUnitHydrographTable(unittest.TestCase):
    def test_the_table_has_matching_columns_and_peaks_at_one(self):
        self.assertEqual(len(hd.DUH_TIME), len(hd.DUH_Q))
        self.assertEqual(hd.DUH_Q[hd.DUH_TIME.index(1.0)], 1.0)
        self.assertEqual(max(hd.DUH_Q), 1.0)

    def test_its_area_reproduces_the_handbooks_484_against_645_33(self):
        area = sum((b - a) * (q1 + q2) / 2 for (a, q1), (b, q2) in pairwise(zip(hd.DUH_TIME, hd.DUH_Q, strict=True)))
        self.assertAlmostEqual(area, 645.33 / 484.0, delta=0.015)

    def test_the_rising_limb_holds_three_eighths_of_the_area_as_printed_in_the_mass_curve(self):
        total = sum((b - a) * (q1 + q2) / 2 for (a, q1), (b, q2) in pairwise(zip(hd.DUH_TIME, hd.DUH_Q, strict=True)))
        rising = sum((b - a) * (q1 + q2) / 2 for (a, q1), (b, q2) in pairwise(zip(hd.DUH_TIME, hd.DUH_Q, strict=True)) if b <= 1.0 + 1e-9)
        self.assertAlmostEqual(rising / total, 0.375, delta=0.01)

    def test_the_si_peak_rate_factor_is_the_conversion_of_484(self):
        self.assertAlmostEqual(hd.PRF_SI, 0.2083, delta=0.0005)

    def test_time_to_peak_and_peak_follow_the_handbook_example(self):
        # NEH 630 ch.16 worked example: Tc 2.3 h, dD 0.3 h gives Tp = 0.3 / 2 + 0.6 * 2.3 = 1.53 h; qp = 484 A Q / Tp = 1455 cfs for A = 4.6 mi2, Q = 1 in
        _ordinates, tp, qp = hd.unit_hydrograph(4.6 * 2.589988110, 2.3, 0.3)
        self.assertAlmostEqual(tp, 1.53, places=9)
        self.assertAlmostEqual(qp * 25.4 / 0.0283168466, 1455.0, delta=1.5)           # qp is per millimetre of excess: 25.4 mm is the handbook's 1 inch, 0.0283168 m3/s one cfs

    def test_non_positive_inputs_are_refused(self):
        with self.assertRaises(ValueError):
            hd.unit_hydrograph(0, 1.0, 0.1)


class TestStormPattern(unittest.TestCase):
    def test_uniform_conserves_the_depth(self):
        r = hd.hyetograph(80.0, 6.0, 0.5)
        self.assertEqual(len(r), 12)
        self.assertAlmostEqual(sum(r), 80.0, places=9)
        self.assertEqual(len(set(r)), 1)

    def test_alternating_block_conserves_the_depth_and_puts_the_largest_block_in_the_middle(self):
        r = hd.hyetograph(80.0, 6.0, 0.5, "alternating_block", 0.5)
        self.assertAlmostEqual(sum(r), 80.0, places=9)
        self.assertEqual(r.index(max(r)), (len(r) - 1) // 2)
        self.assertGreater(max(r), 80.0 / len(r))

    def test_alternating_block_needs_the_exponent_from_the_caller(self):
        with self.assertRaisesRegex(ValueError, "exponent"):
            hd.hyetograph(80.0, 6.0, 0.5, "alternating_block")
        with self.assertRaises(ValueError):
            hd.hyetograph(80.0, 6.0, 0.5, "alternating_block", 1.5)

    def test_unknown_patterns_and_too_many_steps_are_refused(self):
        with self.assertRaises(ValueError):
            hd.hyetograph(80.0, 6.0, 0.5, "scs_type_ii")
        with self.assertRaisesRegex(ValueError, "too many"):
            hd.hyetograph(80.0, 1000.0, 0.01)


class TestGumbel(unittest.TestCase):
    def test_the_hundred_year_depth_of_a_known_sample_by_hand(self):
        xs = list(range(1, 21))                                         # mean 10.5, sample sd 5.916
        depth, params = hd.gumbel_depth(xs, 100)
        sd = math.sqrt(sum((x - 10.5) ** 2 for x in xs) / 19)
        beta = sd * math.sqrt(6) / math.pi
        mu = 10.5 - 0.5772156649 * beta
        self.assertAlmostEqual(depth, mu - beta * math.log(-math.log(0.99)), places=9)
        self.assertAlmostEqual(depth, 29.06, delta=0.05)
        self.assertEqual(params["sample_size"], 20)

    def test_longer_return_periods_give_deeper_rain(self):
        xs = [30, 42, 55, 38, 61, 47, 52, 36, 70, 44, 58, 40, 49, 66, 33, 51]
        self.assertLess(hd.gumbel_depth(xs, 10)[0], hd.gumbel_depth(xs, 100)[0])

    def test_a_short_record_is_refused_with_the_remedy(self):
        with self.assertRaisesRegex(ValueError, "at least 15"):
            hd.gumbel_depth([30, 40, 50, 60, 70], 100)

    def test_a_return_period_of_one_year_or_less_is_refused(self):
        with self.assertRaises(ValueError):
            hd.gumbel_depth(list(range(1, 21)), 1.0)


class TestDesignFlood(unittest.TestCase):
    def test_one_unit_step_storm_gives_runoff_times_the_unit_peak_exactly(self):
        # dt = 1 h, Tc = 2.5 h gives Tp = 0.5 + 1.5 = 2 h, a whole number of steps, so the peak ordinate falls on a sample
        out = hd.design_flood(40.0, 80, 2.5, 100.0, 1.0, step_h=1.0)
        self.assertAlmostEqual(out["peak_m3s"], hd.scs_runoff_mm(100.0, 80) * out["unit_hydrograph_qp_m3s_per_mm"], places=6)
        self.assertAlmostEqual(out["time_to_peak_h"], 2.0, places=9)

    def test_the_hydrograph_volume_equals_the_runoff_volume(self):
        out = hd.design_flood(25.0, 78, 3.0, 90.0, 6.0)
        h = out["hydrograph"]
        volume = sum((b[0] - a[0]) * 3600.0 * (a[1] + b[1]) / 2 for a, b in pairwise(h))
        self.assertAlmostEqual(volume, out["runoff_volume_m3"], delta=0.02 * out["runoff_volume_m3"])

    def test_a_deeper_storm_gives_a_bigger_peak_and_a_larger_basin_a_bigger_peak(self):
        small = hd.design_flood(25.0, 78, 3.0, 60.0, 6.0)["peak_m3s"]
        self.assertGreater(hd.design_flood(25.0, 78, 3.0, 120.0, 6.0)["peak_m3s"], small)
        self.assertGreater(hd.design_flood(50.0, 78, 3.0, 60.0, 6.0)["peak_m3s"], small)

    def test_the_warnings_say_what_the_method_does_not_cover(self):
        text = " ".join(hd.design_flood(80.0, 78, 3.0, 5.0, 1.0)["warnings"])
        for phrase in ("20 square miles", "no runoff", "shorter than the time of concentration", "United States", "transmission loss"):
            self.assertIn(phrase, text)

    def test_no_rain_over_the_abstraction_gives_a_zero_peak_not_an_error(self):
        out = hd.design_flood(10.0, 70, 1.0, 5.0, 2.0)
        self.assertEqual(out["peak_m3s"], 0.0)
        self.assertEqual(out["runoff_mm"], 0.0)


if __name__ == "__main__":
    unittest.main()
