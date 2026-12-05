"""IODA internet-outage events, pure part, on shapes read live on 2026-12-05 (entity lookup; outage events in 'codf' format). No network."""
import unittest

from cartogen_ai.core.agent.tools import ioda_tools as io

NOW = 1796510000
EVENTS = {"data": [
    {"location": "country/FI", "start": NOW - 600000, "duration": 574200, "uncertainty": None, "method": "sarima", "datasource": "gtr", "status": 0, "fraction": None, "score": 339562.6369811773, "location_name": "Finland"},
    {"location": "country/SD", "start": NOW - 7200, "duration": 3600, "method": "ping-slash24-loss", "datasource": "ping-slash24", "status": 0, "score": 1234.5, "location_name": "Sudan"},
    {"location": "country/XX", "start": "bad", "duration": 1}, "junk", None],
    "copyright": "This data is Copyright (c) 2021-2025 Georgia Tech Research Corporation. All Rights Reserved."}
LOOKUP_SD = {"data": [{"code": "SD", "name": "Sudan", "type": "country"}]}
LOOKUP_SOUTH = {"data": [{"code": "SS", "name": "South Sudan"}, {"code": "SD", "name": "Sudan"}]}


def fake(events=EVENTS, lookup=LOOKUP_SD):
    def fetch(url):
        return lookup if "entities/query" in url else events
    return fetch


class TestParse(unittest.TestCase):
    def test_events_are_newest_first_in_hours_with_the_source_named_and_rows_in_the_wrong_shape_dropped(self):
        rows = io.parse_events(EVENTS, NOW)
        self.assertEqual([r["code"] for r in rows], ["SD", "FI"])
        self.assertEqual((rows[1]["duration_hours"], rows[1]["source"], rows[1]["method"]), (159.5, "Google transparency report traffic", "sarima"))
        self.assertEqual(rows[0]["source"], "active probing")

    def test_an_event_that_ended_within_the_last_hour_is_ongoing_and_an_old_one_is_not(self):
        rows = io.parse_events(EVENTS, NOW)
        self.assertTrue(rows[0]["ongoing"])
        self.assertFalse(rows[1]["ongoing"])

    def test_answers_that_are_not_the_documented_shape_give_no_events(self):
        for bad in (None, [], "x", {"data": "x"}, {"data": [None, 3]}):
            self.assertEqual(io.parse_events(bad, NOW), [])


class TestCountry(unittest.TestCase):
    def test_a_code_or_an_exact_name_resolves_and_an_ambiguous_name_asks_for_the_code(self):
        self.assertEqual(io.resolve_country(fake(), "sd"), ("SD", "Sudan"))
        self.assertEqual(io.resolve_country(fake(lookup=LOOKUP_SOUTH), "Sudan"), ("SD", "Sudan"))
        code, why = io.resolve_country(fake(lookup=LOOKUP_SOUTH), "Sud")
        self.assertIsNone(code)
        self.assertIn("South Sudan (SS)", why)

    def test_an_unknown_country_and_an_empty_one_are_plain_messages(self):
        self.assertIn("knows no country", io.resolve_country(fake(lookup={"data": []}), "Narnia")[1])
        self.assertIn("empty", io.resolve_country(fake(), "")[1])


class TestTool(unittest.TestCase):
    def test_a_country_request_sends_the_code_and_the_window_and_returns_the_caution_and_the_copyright(self):
        seen = []

        def fetch(url):
            seen.append(url)
            return LOOKUP_SD if "entities/query" in url else EVENTS
        r = io.events_with(fetch, "Sudan", 7, 10, now=NOW)
        events_url = next(u for u in seen if "outages/events" in u)
        self.assertIn("entityCode=SD", events_url)
        self.assertIn(f"from={NOW - 7 * 86400}", events_url)
        self.assertIn("All Rights Reserved", r["service_copyright"])
        self.assertIn("check its terms", r["terms_note"])
        self.assertIn("does not prove normal service", r["caution"])
        self.assertEqual(r["scope"], "Sudan")

    def test_no_events_says_so_without_calling_it_proof_of_normal_service(self):
        r = io.events_with(fake(events={"data": []}), "SD", 14, 25, now=NOW)
        self.assertTrue(r["no_events"])
        self.assertIn("does not prove normal service", r["message"])

    def test_bad_input_and_service_failures_are_plain_errors_and_a_wrong_shape_is_not_an_empty_success(self):
        self.assertIn("numbers", io.events_with(fake(), None, "x", 5)["error"])

        def boom(url):
            raise io.IodaError("IODA could not be reached.")
        self.assertIn("could not be reached", io.events_with(boom, None, 7, 5)["error"])
        self.assertIn("error", io.events_with(lambda url: {"detail": "x"}, None, 7, 5))
        self.assertIn("error", io.events_with(lambda url: [], None, 7, 5))

    def test_short_events_are_hidden_and_counted_and_a_full_page_says_older_ones_may_be_missing(self):
        short = {"location": "country/PH", "start": NOW - 1000, "duration": 360, "method": "median", "datasource": "merit-nt", "score": 5.0, "location_name": "Philippines"}
        r = io.events_with(fake(events={"data": [short, EVENTS["data"][0]]}), None, 7, 25, now=NOW)
        self.assertEqual((r["matched"], r["hidden_shorter_than_min_hours"]), (1, 1))
        self.assertIn("1 event(s) shorter than 0.5 h were left out", r["message"])
        full = {"data": [dict(EVENTS["data"][0], start=NOW - i * 10000 - 700000) for i in range(200)]}
        self.assertIn("limit of 200", io.events_with(fake(events=full), None, 30, 5, now=NOW)["message"])
        self.assertEqual(io.events_with(fake(events={"data": [short]}), "SD", 7, 5, now=NOW)["hidden_shorter_than_min_hours"], 1)

    def test_days_and_limit_are_capped(self):
        seen = []
        io.events_with(lambda url: seen.append(url) or {"data": []}, None, 500, 5000, now=NOW)
        self.assertIn(f"from={NOW - 90 * 86400}", seen[0])


if __name__ == "__main__":
    unittest.main()
