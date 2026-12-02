"""DEF-18: population_access_gap says what its travel limit rests on. Pure wording, no QGIS."""
import unittest

from cartogen_ai.core.agent.tools.logistics_tools import ASSUMED_SPEED_FIELD, access_speed_basis


class TestAccessSpeedBasis(unittest.TestCase):
    def test_distance_reach_says_speeds_do_nothing(self):
        text = access_speed_basis("shortest", None, 50)
        self.assertIn("DISTANCE", text)
        self.assertIn("change nothing", text)

    def test_assumed_class_speeds_say_default_speed_barely_matters_and_how_to_change_the_speeds(self):
        text = access_speed_basis("fastest", ASSUMED_SPEED_FIELD, 50)
        self.assertIn("ASSUMED speeds by road class", text)
        self.assertIn("not a flat 50 km/h", text)
        self.assertIn("speed_field", text)
        self.assertIn("estimate", text)

    def test_a_given_speed_field_is_named_with_the_fallback_speed(self):
        text = access_speed_basis("fastest", "kmh", 30)
        self.assertIn("'kmh'", text)
        self.assertIn("otherwise 30 km/h", text)

    def test_no_field_at_all_is_a_flat_speed(self):
        text = access_speed_basis("fastest", None, 40)
        self.assertIn("flat 40 km/h on every road", text)

    def test_the_strategy_word_is_read_in_any_case(self):
        self.assertIn("TRAVEL TIME", access_speed_basis("Fastest", None, 50))


if __name__ == "__main__":
    unittest.main()
