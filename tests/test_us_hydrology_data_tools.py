"""The US hydrology data tools (NOAA Atlas 14, USGS gauges and peaks, NLDI basin, NHD lines), pure part: parsers and network phases on excerpts of the REAL responses read on 2026-12-05
(Atlas 14 for 39.96, -75.8; NWIS rdb and JSON shapes; NHD GeoJSON properties). No network."""
import unittest
from types import MappingProxyType

from cartogen_ai.core.agent.tools import us_hydrology_data_tools as u

ATLAS = """Point precipitation frequency estimates (millimeters)
NOAA Atlas 14 Volume 2 Version 3
Data type: Precipitation depth
Time series type: Partial duration
Project area: Ohio River Basin
Latitude: 39.96 Degree


PRECIPITATION FREQUENCY ESTIMATES
by duration for ARI (years):, 1,2,5,10,25,50,100,200,500,1000
5-min:, 9,11,12,14,15,16,17,18,19,19
60-min:, 30,37,45,52,60,66,71,77,84,89
24-hr:, 69,83,103,121,146,167,189,213,249,278
2-day:, 80,96,120,140,168,191,216,242,279,309

Date/time (GMT):  Sat Dec  5 21:05:07 2026
"""
OUT_OF_COVERAGE = "result = 'none'; \nErrorMsg =  'Error 3.0: Selected location is not within a project area'; \n \n"
PEAKS = """# header comment
agency_cd\tsite_no\tpeak_dt\tpeak_tm\tpeak_va\tpeak_cd\tgage_ht\tgage_ht_cd
5s\t15s\t10d\t6s\t8s\t27s\t8s\t13s
USGS\t01480617\t1960-08-13\t\t1200\t\t5.1\t
USGS\t01480617\t1999-09-16\t\t4500\t2\t9.9\t
USGS\t01480617\t2011-08-28\t\t\t\t\t
USGS\t01480617\t1975-09-27\t\t2900\t\t7.2\t
# USGS 01480617 West Branch Brandywine Creek at Modena, PA
"""
SITES = """# comments
agency_cd\tsite_no\tstation_nm\tdec_lat_va\tdec_long_va\tdrain_area_va
5s\t15s\t50s\t16s\t16s\t8s
USGS\t01480617\tWEST BRANCH BRANDYWINE CREEK AT MODENA, PA\t39.9617734\t-75.8013341\t55
USGS\t01480500\tNO COORDINATES\t\t\t10
"""
IV = {"value": {"timeSeries": [
    {"sourceInfo": {"siteCode": [{"value": "01480617"}]}, "variable": {"variableCode": [{"value": "00060"}]}, "values": [{"value": [{"value": "50.0", "dateTime": "t1"}, {"value": "61.1", "dateTime": "2026-12-05T10:30"}]}]},
    {"sourceInfo": {"siteCode": [{"value": "01480617"}]}, "variable": {"variableCode": [{"value": "00065"}]}, "values": [{"value": [{"value": "3.17", "dateTime": "2026-12-05T10:30"}]}]},
    {"sourceInfo": {"siteCode": [{"value": "01480700"}]}, "variable": {"variableCode": [{"value": "00060"}]}, "values": [{"value": [{"value": "-999999", "dateTime": "t"}]}]}]}}


class TestAtlas14(unittest.TestCase):
    def test_the_table_is_read_with_every_duration_and_return_period(self):
        t = u.parse_atlas14(ATLAS)
        self.assertEqual((t["volume"], t["project_area"], t["aris"][0], t["aris"][-1]), ("NOAA Atlas 14 Volume 2 Version 3", "Ohio River Basin", 1, 1000))
        self.assertEqual([d["label"] for d in t["durations"]], ["5-min", "60-min", "24-hr", "2-day"])
        self.assertEqual(t["durations"][2]["depths_mm"][100], 189.0)

    def test_duration_labels_become_hours(self):
        self.assertEqual((u.duration_hours("24-hr:"), u.duration_hours("2-day"), round(u.duration_hours("5-min:"), 4), u.duration_hours("nonsense")), (24, 48, 0.0833, None))

    def test_a_point_outside_the_service_says_so_in_plain_words(self):
        with self.assertRaises(u.UsDataError) as ctx:
            u.parse_atlas14(OUT_OF_COVERAGE)
        self.assertIn("United States only", str(ctx.exception))

    def test_an_answer_with_no_table_is_an_error_not_an_empty_table(self):
        with self.assertRaises(u.UsDataError):
            u.parse_atlas14("<html>maintenance</html>")

    def test_one_depth_comes_with_a_ready_block_for_the_design_flood_tool_and_its_source_sentence(self):
        r = u.fetch_atlas14_network_phase(39.96, -75.8, 24, 100, fetch=lambda url: ATLAS)
        self.assertEqual((r["depth_mm"], r["duration_h"], r["mean_intensity_mm_per_h"]), (189.0, 24.0, 7.88))
        block = r["for_calculate_design_flood"]
        self.assertEqual((block["rainfall_depth_mm"], block["return_period_years"]), (189.0, 100))
        self.assertIn("NOAA Atlas 14", block["rainfall_source"])
        self.assertIn("point precipitation frequency", block["rainfall_source"])

    def test_a_duration_or_return_period_not_in_the_table_lists_what_is(self):
        r = u.fetch_atlas14_network_phase(39.96, -75.8, 7, 100, fetch=lambda url: ATLAS)
        self.assertIn("5-min, 60-min, 24-hr, 2-day", r["error"])
        r = u.fetch_atlas14_network_phase(39.96, -75.8, 24, 30, fetch=lambda url: ATLAS)
        self.assertIn("1, 2, 5, 10", r["error"])

    def test_the_whole_table_is_returned_when_no_duration_is_asked_for(self):
        r = u.fetch_atlas14_network_phase(39.96, -75.8, fetch=lambda url: ATLAS)
        self.assertNotIn("for_calculate_design_flood", r)
        self.assertEqual(r["table_mm"]["60-min"][10], 52.0)

    def test_bad_input_and_a_failing_service_are_plain_errors(self):
        self.assertIn("numbers", u.fetch_atlas14_network_phase("x", 1)["error"])
        self.assertIn("between", u.fetch_atlas14_network_phase(95, 1)["error"])
        self.assertIn("'pds'", u.fetch_atlas14_network_phase(39, -75, series="x")["error"])

        def boom(url):
            raise u.UsDataError("The service could not be reached.")
        self.assertIn("could not be reached", u.fetch_atlas14_network_phase(39, -75, fetch=boom)["error"])

    def test_the_url_carries_the_point_and_the_metric_units(self):
        seen = []
        u.fetch_atlas14_network_phase(39.96, -75.8, fetch=lambda url: seen.append(url) or ATLAS)
        self.assertIn("lat=39.96000&lon=-75.80000", seen[0])
        self.assertIn("units=metric", seen[0])


class TestUsgs(unittest.TestCase):
    def test_rdb_files_are_read_skipping_comments_and_the_format_row(self):
        rows = u.parse_rdb(SITES)
        self.assertEqual((len(rows), rows[0]["site_no"], rows[0]["drain_area_va"]), (2, "01480617", "55"))

    def test_peaks_are_in_date_order_in_m3s_and_a_row_with_no_flow_is_dropped(self):
        peaks = u.parse_peaks(PEAKS)
        self.assertEqual([p["date"] for p in peaks], ["1960-08-13", "1975-09-27", "1999-09-16"])
        self.assertEqual(peaks[2]["peak_m3s"], round(4500 * u.CFS_TO_M3S, 3))
        self.assertTrue(peaks[2]["qualified"])
        self.assertFalse(peaks[0]["qualified"])

    def test_the_peak_summary_names_the_largest_the_record_length_and_the_station(self):
        r = u.get_usgs_peak_flows_network_phase("01480617", fetch=lambda url: PEAKS)
        self.assertEqual((r["years_of_record"], r["largest_peak_date"], r["station"]), (3, "1999-09-16", "West Branch Brandywine Creek at Modena, PA"))
        self.assertIn("regulation", r["note"])

    def test_a_bad_station_number_or_an_empty_record_is_a_plain_reply(self):
        self.assertIn("8 to 15 digits", u.get_usgs_peak_flows_network_phase("abc")["error"])
        self.assertTrue(u.get_usgs_peak_flows_network_phase("01480617", fetch=lambda url: "# nothing\n")["no_data"])

    def test_the_latest_reading_is_the_last_value_and_a_missing_data_code_is_dropped(self):
        latest = u.parse_latest_values(IV)
        self.assertEqual(latest["01480617"], {"discharge_cfs": 61.1, "time": "2026-12-05T10:30", "stage_ft": 3.17})
        self.assertNotIn("01480700", latest)

    def test_gauges_are_converted_to_metric_and_a_site_without_coordinates_is_skipped(self):
        import json

        def fetch(url):
            return SITES if "/site/" in url else json.dumps(IV)
        r = u.gauges_with(fetch, 39.96, -75.8, 20)
        self.assertEqual(len(r["gauges"]), 1)
        g = r["gauges"][0]
        self.assertEqual((g["drainage_km2"], g["discharge_m3s"], g["stage_m"]), (142.4, round(61.1 * u.CFS_TO_M3S, 3), round(3.17 * 0.3048, 3)))

    def test_no_gauge_nearby_says_so_and_the_radius_is_capped(self):
        r = u.gauges_with(lambda url: "# none\nagency_cd\tsite_no\n5s\t15s\n", 48.0, 2.0, 500)
        self.assertTrue(r["no_data"])
        self.assertIn("within 50 km", r["message"])

    def test_the_search_square_has_the_right_size(self):
        w, s, e, n = u.bbox_around(40.0, -75.0, 10)
        self.assertAlmostEqual(n - s, 2 * 10 / 111.32, places=3)
        self.assertGreater(e - w, n - s)                      # a degree of longitude is shorter than a degree of latitude at 40 degrees north


class TestBasinAndFlowlines(unittest.TestCase):
    POLY = MappingProxyType({"type": "Polygon", "coordinates": [[[-75.9, 39.9], [-75.8, 39.9], [-75.8, 40.0], [-75.9, 39.9]]]})

    def test_the_basin_comes_back_with_the_published_area_in_km2(self):
        def fetch_json(url):
            return {"features": [{"geometry": dict(self.POLY)}]}
        r = u.basin_with(fetch_json, lambda url: SITES, "01480617")
        self.assertEqual((r["site_no"], r["published_area_km2"]), ("01480617", round(55 * u.SQMI_TO_KM2, 2)))

    def test_no_basin_for_a_station_is_a_plain_reply(self):
        r = u.basin_with(lambda url: {"features": []}, lambda url: SITES, "01480617")
        self.assertTrue(r["no_data"])

    def test_geojson_becomes_wkt_for_polygons_and_multipolygons_and_refuses_anything_else(self):
        self.assertTrue(u._geojson_to_wkt(dict(self.POLY)).startswith("POLYGON(("))
        self.assertTrue(u._geojson_to_wkt({"type": "MultiPolygon", "coordinates": [self.POLY["coordinates"]]}).startswith("MULTIPOLYGON("))
        with self.assertRaises(u.UsDataError):
            u._geojson_to_wkt({"type": "Point", "coordinates": [0, 0]})

    def test_the_flowline_filter_names_the_ftypes_asked_for(self):
        self.assertEqual(u.nhd_where(False, True), "FTYPE IN (460,558)")
        self.assertEqual(u.nhd_where(True, True), "FTYPE IN (460,558,336)")
        self.assertEqual(u.nhd_where(False, False), "FTYPE IN (460)")

    def test_flowlines_are_paged_until_a_short_page_and_capped(self):
        pages = [{"features": [{"i": i} for i in range(u.NHD_PAGE)], "exceededTransferLimit": True}, {"features": [{"i": 1}] * 5}]
        calls = []

        def fetch_json(url):
            calls.append(url)
            return pages[len(calls) - 1]
        r = u.flowlines_with(fetch_json, 39.96, -75.8, 10)
        self.assertEqual((len(r["features"]), r["truncated"], len(calls)), (u.NHD_PAGE + 5, False, 2))
        self.assertIn("resultOffset=1000", calls[1])
        self.assertIn("FTYPE+IN+%28460%2C558%29", calls[0])

    def test_no_stream_lines_nearby_says_the_nhd_is_us_only(self):
        r = u.flowlines_with(lambda url: {"features": []}, 32.0, 35.8, 10)
        self.assertTrue(r["no_data"])
        self.assertIn("United States only", r["message"])


class TestHostileAnswers(unittest.TestCase):
    """The repo's every-tool test feeds null, [] and an HTML page as the service's answer; none of these may raise (CI failure on the first NHD version, 2026-12-05)."""
    ANSWERS = (None, [], "<html>down</html>", 3, {"value": []}, {"features": "x"}, {"features": [None]}, {"features": [{"geometry": None}]})

    def test_no_tool_raises_on_an_answer_that_is_not_the_documented_shape(self):
        import json
        for answer in self.ANSWERS:
            text = json.dumps(answer) if not isinstance(answer, str) else answer
            for label, call in (("gauges", lambda a=answer, x=text: u.gauges_with(lambda url: x, 39.96, -75.8, 10)),
                                ("basin", lambda a=answer, x=text: u.basin_with(lambda url: a, lambda url: x, "01480617")),
                                ("flowlines", lambda a=answer: u.flowlines_with(lambda url: a, 39.96, -75.8, 10)),
                                ("atlas", lambda x=text: u.fetch_atlas14_network_phase(39.96, -75.8, fetch=lambda url: x)),
                                ("peaks", lambda x=text: u.get_usgs_peak_flows_network_phase("01480617", fetch=lambda url: x))):
                try:
                    result = call()
                except Exception as e:      # the assertion below names the answer and the tool
                    self.fail(f"{label} raised {type(e).__name__}: {e} on {answer!r}")
                self.assertIsInstance(result, dict, (label, answer))
                self.assertTrue(result.get("error") or result.get("no_data") or result.get("success"), (label, answer, result))


class TestRegistration(unittest.TestCase):
    def test_the_five_tools_are_registered_with_the_right_operations_and_phases(self):
        from cartogen_ai.core import tool_operations as ops
        from cartogen_ai.core.agent.tools import TOOL_REGISTRY
        for name in ("fetch_atlas14_rainfall", "get_usgs_peak_flows", "fetch_usgs_gauges", "fetch_usgs_basin_outline", "fetch_nhd_flowlines"):
            self.assertIn(name, TOOL_REGISTRY)
        self.assertEqual(ops.get_tool_operation_type("fetch_atlas14_rainfall"), ops.READ)
        self.assertEqual(ops.get_tool_operation_type("get_usgs_peak_flows"), ops.READ)
        for name in ("fetch_usgs_gauges", "fetch_usgs_basin_outline", "fetch_nhd_flowlines"):
            self.assertEqual(ops.get_tool_operation_type(name), ops.CREATE, name)


if __name__ == "__main__":
    unittest.main()


class TestDurationTolerance(unittest.TestCase):
    def test_a_rounded_decimal_hour_still_matches_the_five_minute_column(self):
        table = {"aris": [2, 100], "durations": [{"hours": 5 / 60, "label": "5-min", "depths_mm": {2: 10.0, 100: 20.0}}, {"hours": 1.0, "label": "60-min", "depths_mm": {2: 30.0, 100: 60.0}}]}
        for hours in (5 / 60, 0.0833, 0.08333):
            self.assertEqual(u.pick_depth(table, hours, 100)[0], 20.0)
        self.assertIsNone(u.pick_depth(table, 0.5, 100)[0])
