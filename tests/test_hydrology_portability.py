"""The portability study's fixed rules: which site is chosen, how the error is signed, and how a result is judged (the real run needs QGIS and the internet; docs/validation holds its results)."""
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("hydrology_portability", ROOT / "tools" / "hydrology_portability.py")
hp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hp)


def row(site, area, lat="35.0", lon="-82.0"):
    return {"site_no": site, "station_nm": f"Creek {site}", "drain_area_va": str(area), "dec_lat_va": lat, "dec_long_va": lon, "dec_coord_datum_cd": "NAD83"}


class TestSiteRule(unittest.TestCase):
    def test_the_site_closest_to_forty_square_miles_is_chosen_within_the_range(self):
        site = hp.choose_site([row("A", 12), row("B", 45), row("C", 39), row("D", 200), row("E", 5)])
        self.assertEqual(site["site_no"], "C")
        self.assertEqual(site["n_candidates"], 3)                  # 200 and 5 are outside 10 to 80
        self.assertAlmostEqual(site["published_area_km2"], 39 * 2.58999, places=1)

    def test_ties_go_to_the_lowest_site_number_and_rows_without_an_area_or_a_position_are_skipped(self):
        self.assertEqual(hp.choose_site([row("0002", 38), row("0001", 42), row("0003", "", ), row("0004", 40, lat="")])["site_no"], "0001")
        self.assertIsNone(hp.choose_site([row("X", 1000)]))


class TestVerdict(unittest.TestCase):
    def test_signed_error_and_the_four_verdicts(self):
        self.assertEqual(hp.error_percent(110, 100), 10.0)
        self.assertEqual(hp.error_percent(90, 100), -10.0)
        self.assertEqual(hp.verdict({"computed_km2": 105, "error_percent": 5.0, "basin_closed": True}), "pass")
        self.assertEqual(hp.verdict({"computed_km2": 500, "error_percent": 400.0, "basin_closed": True}), "fail")
        self.assertEqual(hp.verdict({"computed_km2": 500, "error_percent": 400.0, "basin_closed": False}), "flagged")
        self.assertEqual(hp.verdict({"computed_km2": None}), "refused")


class TestTheCommittedStudy(unittest.TestCase):
    def test_the_sites_file_was_fixed_before_the_runs_and_the_results_name_the_same_sites(self):
        sites = json.loads((ROOT / "docs/validation/hydrology_portability_sites_2026-12-04.json").read_text(encoding="utf-8"))
        run1 = json.loads((ROOT / "docs/validation/hydrology_portability_run1_2026-12-04.json").read_text(encoding="utf-8"))
        run2 = json.loads((ROOT / "docs/validation/hydrology_portability_run2_2026-12-04.json").read_text(encoding="utf-8"))
        ids = [s["site_no"] for s in sites["sites"]]
        self.assertEqual(len(ids), 6)
        self.assertEqual([r["site_no"] for r in run1["results"]], ids)
        self.assertEqual([r["site"]["site_no"] for r in run2["results"]], ids)

    def test_every_committed_verdict_follows_the_fixed_rule(self):
        run2 = json.loads((ROOT / "docs/validation/hydrology_portability_run2_2026-12-04.json").read_text(encoding="utf-8"))
        for r in run2["results"]:
            self.assertEqual(r["verdict"], hp.verdict(r), r["site"]["site_no"])

    def test_run3_covers_the_frozen_sites_and_the_frozen_holdout_and_follows_the_rule(self):
        base = ROOT / "docs/validation"
        frozen = [s["site_no"] for f in ("hydrology_portability_sites_2026-12-04.json", "hydrology_portability_holdout_sites_2026-12-04.json")
                  for s in json.loads((base / f).read_text(encoding="utf-8"))["sites"]]
        run3 = json.loads((base / "hydrology_portability_run3_2026-12-04.json").read_text(encoding="utf-8"))
        self.assertEqual([r["site"]["site_no"] for r in run3["results"]], frozen)
        for r in run3["results"]:
            self.assertEqual(r["verdict"], hp.verdict(r), r["site"]["site_no"])
        verdicts = [r["verdict"] for r in run3["results"]]
        self.assertEqual((verdicts.count("pass"), verdicts.count("flagged"), verdicts.count("fail")), (10, 1, 1))

    def test_run4_is_the_third_frozen_set_and_follows_the_rule(self):
        base = ROOT / "docs/validation"
        frozen = [s["site_no"] for s in json.loads((base / "hydrology_portability_third_sites_2026-12-05.json").read_text(encoding="utf-8"))["sites"]]
        run4 = json.loads((base / "hydrology_portability_run4_third_2026-12-05.json").read_text(encoding="utf-8"))
        self.assertEqual([r["site"]["site_no"] for r in run4["results"]], frozen)
        for r in run4["results"]:
            self.assertEqual(r["verdict"], hp.verdict(r), r["site"]["site_no"])
        self.assertEqual(sorted(r["verdict"] for r in run4["results"]), ["fail", "pass", "pass", "pass", "pass", "pass"])

    def test_the_stream_burn_record_follows_the_rule_and_the_fourth_set_was_frozen_first(self):
        base = ROOT / "docs/validation"
        burn = json.loads((base / "hydrology_stream_burn_2026-12-05.json").read_text(encoding="utf-8"))
        fourth = [s["site_no"] for s in json.loads((base / "hydrology_portability_fourth_sites_2026-12-05.json").read_text(encoding="utf-8"))["sites"]]
        self.assertEqual([r["site_no"] for r in burn["fourth_burn_5m"]], fourth)
        self.assertEqual([r["site_no"] for r in burn["fourth_baseline"]], fourth)
        for key in ("baseline_18", "burn_10m_18", "burn_5m_18", "burn_3m_18", "fourth_baseline", "fourth_burn_5m"):
            for r in burn[key]:
                self.assertEqual(r["verdict"], hp.verdict(r), (key, r["site_no"]))
        wrong = sum(1 for k in ("burn_5m_18", "fourth_burn_5m") for r in burn[k] if r["verdict"] == "fail")
        self.assertEqual(wrong, 4)


if __name__ == "__main__":
    unittest.main()


class TestInternationalRule(unittest.TestCase):
    def cand(self, site, area, lat=51.0, lon=-1.0):
        return {"site_no": site, "name": site, "area_km2": area, "lat": lat, "lon": lon}

    def test_the_station_closest_to_104_km2_in_the_band_is_chosen_and_ties_go_to_the_lowest_id(self):
        pick = hp.choose_by_area_km2([self.cand("A", 20), self.cand("B", 110), self.cand("C", 100), self.cand("D", 300), self.cand("E", 108)])
        self.assertEqual(pick["site_no"], "C")
        tie = hp.choose_by_area_km2([self.cand("B2", 100), self.cand("B1", 100)])
        self.assertEqual(tie["site_no"], "B1")
        self.assertIsNone(hp.choose_by_area_km2([self.cand("A", 20), self.cand("D", 300)]))

    def test_stations_without_a_usable_area_or_position_are_skipped(self):
        self.assertEqual(hp.choose_by_area_km2([self.cand("X", None), {"site_no": "Y", "area_km2": 100}, self.cand("Z", 90)])["site_no"], "Z")

    def test_uk_regions_are_fixed_boxes(self):
        self.assertEqual(hp.uk_region(57.18, -3.11), "UK-Scotland-north")
        self.assertEqual(hp.uk_region(51.652, -3.332), "UK-Wales-west")
        self.assertEqual(hp.uk_region(50.78, -3.257), "UK-England-south-west")
        self.assertEqual(hp.uk_region(51.642, -0.461), "UK-England-midlands-east")


class TestRealStreamsRule(unittest.TestCase):
    @staticmethod
    def _load():
        s = importlib.util.spec_from_file_location("hydrology_real_streams", ROOT / "tools" / "hydrology_real_streams.py")
        m = importlib.util.module_from_spec(s)
        s.loader.exec_module(m)
        return m

    def test_nhn_work_units_are_the_stations_prefix_and_the_letter_either_side(self):
        m = self._load()
        units = ["02PA000", "02PB000", "02PC000", "02PD001", "02PD002", "02PE000", "02QA000", "01DG000"]
        self.assertEqual(m.nhn_units("02PC", units), ["02PB000", "02PC000", "02PD001", "02PD002"])
        self.assertEqual(m.nhn_units("bogus", units), [])

    def test_a_closed_and_wrong_basin_is_a_fail_and_an_open_one_is_flagged(self):
        m = self._load()
        self.assertEqual(m.verdict(105.0, True, 100.0), "pass")
        self.assertEqual(m.verdict(200.0, True, 100.0), "fail")
        self.assertEqual(m.verdict(200.0, False, 100.0), "flagged")
        self.assertEqual(m.verdict(None, None, 100.0), "refused")


class TestOutlineClass(unittest.TestCase):
    def test_outline_classes_follow_the_rules_fixed_before_the_run(self):
        # PLAN-077 step 7: right place = overlap (IoU) of at least 0.8; wrong place = under half of our basin inside USGS's outline; anything else = right place, wrong extent.
        self.assertEqual(hp.outline_class(0.85, 0.95), "right place")
        self.assertEqual(hp.outline_class(0.8, 0.9), "right place")
        self.assertEqual(hp.outline_class(0.6, 0.95), "right place, wrong extent")
        self.assertEqual(hp.outline_class(0.1, 0.49), "wrong place")
        self.assertEqual(hp.outline_class(0.1, 0.5), "right place, wrong extent")

    def test_a_basin_the_tool_calls_unreliable_is_flagged_not_failed(self):
        # PLAN-077 rule R2: a closed basin on too few analysis cells carries measurements_status UNRELIABLE; outside the band it counts as flagged, like an open one.
        rec = {"computed_km2": 1.89, "error_percent": -97.5, "basin_closed": True, "delineate": {"measurements_status": "UNRELIABLE: the basin spans too few analysis cells"}}
        self.assertEqual(hp.verdict(rec), "flagged")
        rec["delineate"] = {"measurements_status": None}
        self.assertEqual(hp.verdict(rec), "fail")
        rec.update(computed_km2=76.0, error_percent=-1.2, delineate={"measurements_status": "UNRELIABLE: x"})
        self.assertEqual(hp.verdict(rec), "pass", "an area inside the band is still a pass")
