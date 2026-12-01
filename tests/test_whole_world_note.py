"""DEF-19 (1.18.4 smoke A7/A9): a Yemen request ended with worldwide GDACS and USGS layers because the model left the bbox out and the tool did not say the layer was global.
whole_world_note adds a plain warning to a successful, unscoped event-feed reply; scoped, failed and non-dict replies are left alone. Pure, no QGIS."""
import unittest
from unittest import mock

from cartogen_ai.core.agent.tools import event_data_tools, hazard_monitoring_tools
from cartogen_ai.core.agent.tools._layer_checks import whole_world_note


class TestWholeWorldNote(unittest.TestCase):
    def test_an_unscoped_success_is_told_it_is_global_and_how_to_scope_it(self):
        out = whole_world_note({"success": True, "event_count": 40}, "earthquake", False)
        self.assertIn("whole world", out["scope_warning"])
        self.assertIn("bbox", out["scope_warning"])
        self.assertEqual(out["event_count"], 40)

    def test_a_scoped_reply_a_failure_and_a_non_dict_are_left_alone(self):
        self.assertNotIn("scope_warning", whole_world_note({"success": True}, "x", True))
        self.assertNotIn("scope_warning", whole_world_note({"error": "down"}, "x", False))
        self.assertEqual(whole_world_note("text", "x", False), "text")


class TestTheFeedToolsUseIt(unittest.TestCase):
    def test_usgs_without_a_bbox_warns_and_with_one_does_not(self):
        ok = {"success": True, "event_count": 3}
        with mock.patch.object(event_data_tools, "fetch_usgs_earthquakes_network_phase", return_value={}), \
                mock.patch.object(event_data_tools, "add_usgs_earthquakes_layer_main_thread_phase", side_effect=lambda *_: dict(ok)):
            self.assertIn("scope_warning", event_data_tools.fetch_usgs_earthquakes())
            self.assertNotIn("scope_warning", event_data_tools.fetch_usgs_earthquakes(bbox=[42, 12, 54, 19]))

    def test_gdacs_is_scoped_by_a_bbox_or_a_country_either_is_enough(self):
        ok = {"success": True, "event_count": 3}
        with mock.patch.object(hazard_monitoring_tools, "fetch_gdacs_disaster_alerts_network_phase", return_value={}), \
                mock.patch.object(hazard_monitoring_tools, "add_gdacs_disaster_alerts_layer_main_thread_phase", side_effect=lambda *_: dict(ok)):
            self.assertIn("scope_warning", hazard_monitoring_tools.fetch_gdacs_disaster_alerts())
            self.assertNotIn("scope_warning", hazard_monitoring_tools.fetch_gdacs_disaster_alerts(country="Yemen"))
            self.assertNotIn("scope_warning", hazard_monitoring_tools.fetch_gdacs_disaster_alerts(bbox=[42, 12, 54, 19]))


if __name__ == "__main__":
    unittest.main()
