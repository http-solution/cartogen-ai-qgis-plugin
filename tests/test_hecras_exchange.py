"""Offline tests of the HEC-RAS exchange (PLAN-075 item C5; src/cartogen_ai/core/agent/tools/hecras_exchange.py). Pure Python, no QGIS.

The fixtures are shaped like the samples in the HEC-RAS 5.0 User's Manual, Appendix B (RAS GIS Import and Export Files) and like a profile output table saved as CSV. No file here has been through
HEC-RAS itself, which is not available: these tests prove the writer follows the documented layout and the parsers and comparison do the arithmetic, not that HEC-RAS accepts the file."""
import unittest

from cartogen_ai.core.agent.tools import hecras_exchange as hx

EXPORT_SAMPLE = """# RAS export file created on DAY
BEGIN HEADER:
  UNITS: METRIC
  NUMBER OF PROFILES: 2
  PROFILE NAMES:
    50yr
    100yr
  NUMBER OF CROSS-SECTIONS: 2
END HEADER:

BEGIN CROSS-SECTIONS:

   CROSS-SECTION:
     STREAM ID:Baxter River
     REACH ID:Upper Reach
     STATION:1.500000
     NODE NAME:
     CUT LINE:
        10.0 , 20.0
        30.0 , 20.0
     REACH LENGTHS:50,50,50
     WATER ELEVATION:70.39,76.72
     PROFILE ID:50yr
       VELOCITIES:
         0.3, 1.5
         0.5, 3.8
     PROFILE ID:100yr
       VELOCITIES:
         0.3, 2.9
         0.5, 5.0
   END:
   CROSS-SECTION:
     STREAM ID:Baxter River
     REACH ID:Upper Reach
     STATION:1.450000
     NODE NAME:
     WATER ELEVATION:69.10,75.30
   END:
END CROSS-SECTIONS:
"""

TABLE = """HEC-RAS Plan: Plan 01   River: Wadi   Reach: Main
Reach,River Sta,Profile,Q Total,Min Ch El,W.S. Elev,Crit W.S.,E.G. Elev,E.G. Slope,Vel Chnl,Flow Area,Top Width,Froude # Chl
,,,(m3/s),(m),(m),(m),(m),(m/m),(m/s),(m2),(m),
Main,1.5,100yr,30,100.0,101.20,101.00,101.50,0.004,2.5,12.0,20.0,0.80
Main,1.45*,100yr,30,99.8,101.10,100.90,101.40,0.004,2.4,12.5,20.5,0.78
Main,1.4,100yr,30,99.6,101.00,100.80,101.30,0.004,2.4,12.5,20.5,0.76
Main,1.5,500yr,60,100.0,102.00,101.60,102.40,0.005,3.0,20.0,25.0,0.90
"""


def plugin(station, wse, velocity=2.5, froude=0.8):
    return {"station_km": station, "wse": wse, "velocity": velocity, "froude": froude}


class TestWriter(unittest.TestCase):
    def _sections(self):
        return [{"station_km": km, "cut_xy": [(100.0, 50.0), (140.0, 50.0)], "stations": [0.0, 10.0, 20.0, 30.0, 40.0], "elevations": [105.0, 100.0, 99.0, 100.0, 106.0],
                 "n_per_segment": [0.06, 0.035, 0.035, 0.06], "bank_fractions": (0.25, 0.75), "reach_lengths": (100.0, 100.0, 100.0)} for km in (1.5, 1.4)]

    def test_the_file_has_the_documented_blocks_in_order(self):
        text = hx.write_import_sdf("Wadi", "Main", [(100.0, 50.0, 100.0, 200.0), (140.0, 50.0, 99.0, 0.0)], self._sections())
        for a, b in [("BEGIN HEADER:", "UNITS: METRIC"), ("END HEADER:", "BEGIN STREAM NETWORK:"), ("REACH:", "CENTERLINE:"), ("END STREAM NETWORK:", "BEGIN CROSS-SECTIONS:"),
                     ("CROSS-SECTION:", "STATION: 1.500000"), ("NVALUES:", "CUT LINE:"), ("CUT LINE:", "SURFACE LINE:")]:
            self.assertLess(text.index(a), text.index(b), (a, b))
        self.assertEqual([ln.strip() for ln in text.splitlines()].count("CROSS-SECTION:"), 2)
        self.assertIn("NUMBER OF CROSS-SECTIONS: 2", text)
        self.assertTrue(text.rstrip().endswith("END CROSS-SECTIONS:"))

    def test_surface_line_runs_along_the_cut_line_with_the_elevations(self):
        text = hx.write_import_sdf("Wadi", "Main", [(100.0, 50.0, 100.0, 200.0), (140.0, 50.0, 99.0, 0.0)], self._sections())
        block = text.split("SURFACE LINE:")[1].split("END:")[0].strip().splitlines()
        pts = [tuple(float(v) for v in ln.split(",")) for ln in block]
        self.assertEqual(pts[0], (100.0, 50.0, 105.0))
        self.assertEqual(pts[2], (120.0, 50.0, 99.0))
        self.assertEqual(pts[-1], (140.0, 50.0, 106.0))

    def test_n_values_are_contiguous_stretches_by_fraction(self):
        self.assertEqual(hx.n_value_fractions([0, 10, 20, 30, 40], [0.06, 0.035, 0.035, 0.06]), [(0.0, 0.06), (0.25, 0.035), (0.75, 0.06)])

    def test_orientation_is_reversed_to_left_to_right(self):
        st, z, n = hx.orient_left_to_right([0.0, 10.0, 40.0], [105.0, 100.0, 120.0], [0.06, 0.035])
        self.assertEqual(st, [0.0, 30.0, 40.0])
        self.assertEqual(z, [120.0, 100.0, 105.0])
        self.assertEqual(n, [0.035, 0.06])

    def test_stations_count_up_stream_in_kilometres(self):
        self.assertEqual(hx.station_km(0.0, 2500.0), 2.5)
        self.assertEqual(hx.station_km(2500.0, 2500.0), 0.0)

    def test_refuses_us_units_and_a_reach_with_no_sections(self):
        with self.assertRaises(ValueError):
            hx.write_import_sdf("W", "M", [(0, 0, 0, 1), (1, 1, 0, 0)], self._sections(), units="US CUSTOMARY")
        with self.assertRaises(ValueError):
            hx.write_import_sdf("W", "M", [(0, 0, 0, 1), (1, 1, 0, 0)], self._sections()[:1])
        with self.assertRaises(ValueError):
            hx.write_import_sdf(" ", "M", [(0, 0, 0, 1), (1, 1, 0, 0)], self._sections())


class TestParsers(unittest.TestCase):
    def test_profile_table_skips_title_and_units_and_flags_interpolated(self):
        rows = hx.parse_profile_table(TABLE)
        self.assertEqual(len(rows), 4)
        self.assertEqual([r["interpolated"] for r in rows], [False, True, False, False])
        self.assertEqual(rows[0]["wse"], 101.20)
        self.assertEqual(rows[0]["velocity_kind"], "channel")
        self.assertEqual(rows[3]["profile"], "500yr")
        self.assertEqual(rows[1]["station_value"], 1.45)

    def test_profile_table_without_a_header_is_refused_in_plain_words(self):
        with self.assertRaises(ValueError) as e:
            hx.parse_profile_table("a,b,c\n1,2,3\n")
        self.assertIn("Profile Table", str(e.exception))

    def test_tab_separated_tables_read_the_same(self):
        rows = hx.parse_profile_table(TABLE.replace(",", "\t"))
        self.assertEqual(rows[0]["wse"], 101.20)

    def test_export_sdf_gives_a_row_per_section_and_profile_with_the_maximum_velocity(self):
        rows, units = hx.parse_export_sdf(EXPORT_SAMPLE)
        self.assertEqual(units, "METRIC")
        self.assertEqual(len(rows), 4)
        first = next(r for r in rows if r["station_value"] == 1.5 and r["profile"] == "100yr")
        self.assertEqual(first["wse"], 76.72)
        self.assertEqual(first["velocity"], 5.0)
        self.assertEqual(first["velocity_kind"], "max")

    def test_a_file_that_is_not_an_export_is_refused(self):
        with self.assertRaises(ValueError):
            hx.parse_export_sdf("BEGIN HEADER:\nEND HEADER:\n")

    def test_read_results_picks_the_parser_by_content(self):
        self.assertEqual(hx.read_results(TABLE)[1], "")
        self.assertEqual(hx.read_results(EXPORT_SAMPLE)[1], "METRIC")


class TestHelpers(unittest.TestCase):
    def test_bank_positions_are_the_channel_stretch(self):
        self.assertEqual(hx.bank_fractions_from_n([0, 10, 20, 30, 40], [0.06, 0.035, 0.035, 0.06], 0.035), (0.25, 0.75))
        self.assertIsNone(hx.bank_fractions_from_n([0, 10, 20], [0.04, 0.04], 0.04))
        self.assertIsNone(hx.bank_fractions_from_n([0, 10, 20], [0.04, 0.06], 0.03))

    def test_utm_zone_for_any_point_on_earth(self):
        self.assertEqual(hx.utm_epsg(35.5, 30.3), 32636)
        self.assertEqual(hx.utm_epsg(-70.0, -33.0), 32719)
        self.assertEqual(hx.utm_epsg(179.9, 10.0), 32660)
        self.assertEqual(hx.utm_epsg(-180.0, 10.0), 32601)
        with self.assertRaises(ValueError):
            hx.utm_epsg(0.0, 85.0)


class TestCompare(unittest.TestCase):
    def setUp(self):
        self.ras = [r for r in hx.parse_profile_table(TABLE) if r["profile"] == "100yr"]

    def test_known_differences_come_out_with_the_right_sign_and_size(self):
        res = hx.compare([plugin(1.5, 101.30), plugin(1.4, 100.95)], self.ras, discharge_m3s=30.0)
        d = {r["station_km"]: r["delta_wse_m"] for r in res["per_station"]}
        self.assertAlmostEqual(d[1.5], 0.10)
        self.assertAlmostEqual(d[1.4], -0.05)
        self.assertEqual(res["statistics"]["max_abs_wse_m"], 0.1)
        self.assertEqual(res["statistics"]["mean_abs_wse_m"], 0.075)
        self.assertEqual(res["interpolated_hecras_rows_skipped"], 1)

    def test_inside_the_band_passes_and_outside_fails(self):
        ok = hx.compare([plugin(1.5, 101.22, 2.5, 0.8), plugin(1.4, 100.99, 2.4, 0.76)], self.ras)
        self.assertEqual(ok["verdict"], "within band")
        bad = hx.compare([plugin(1.5, 101.80), plugin(1.4, 101.60)], self.ras)
        self.assertEqual(bad["verdict"], "outside band")
        self.assertTrue(any("largest difference" in n for n in bad["notes"]))

    def test_the_band_is_the_one_fixed_beforehand_unless_the_caller_changes_it(self):
        self.assertEqual(hx.DEFAULT_BAND["max_abs_wse_m"], 0.15)
        loose = hx.compare([plugin(1.5, 101.80), plugin(1.4, 101.60)], self.ras, band={"max_abs_wse_m": 1.0, "mean_abs_wse_m": 1.0, "max_abs_froude": 1.0})
        self.assertEqual(loose["verdict"], "within band")

    def test_several_profiles_need_a_choice_and_a_wrong_name_is_refused(self):
        both = hx.parse_profile_table(TABLE)
        with self.assertRaises(ValueError):
            hx.compare([plugin(1.5, 101.2), plugin(1.4, 101.0)], both)
        with self.assertRaises(ValueError):
            hx.compare([plugin(1.5, 101.2), plugin(1.4, 101.0)], both, profile="10yr")

    def test_different_discharge_is_not_the_same_case(self):
        with self.assertRaises(ValueError) as e:
            hx.compare([plugin(1.5, 101.2), plugin(1.4, 101.0)], self.ras, discharge_m3s=45.0)
        self.assertIn("not the same case", str(e.exception))

    def test_stations_that_do_not_line_up_are_refused_not_guessed(self):
        with self.assertRaises(ValueError) as e:
            hx.compare([plugin(7.0, 101.2), plugin(7.1, 101.0)], self.ras)
        self.assertIn("match", str(e.exception))

    def test_a_missing_froude_means_only_the_level_is_judged(self):
        rows, _ = hx.parse_export_sdf(EXPORT_SAMPLE)
        res = hx.compare([plugin(1.5, 70.40), plugin(1.45, 69.12)], rows, profile="50yr")
        self.assertEqual(res["verdict"], "within band")
        self.assertIsNone(res["statistics"]["max_abs_froude"])
        self.assertTrue(any("no Froude" in n for n in res["notes"]))


if __name__ == "__main__":
    unittest.main()
