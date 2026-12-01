"""PLAN-023 R4-5: the engineering title block, the cut and fill and HAND ramps, and the index-contour rule. Pure: no QGIS."""
import unittest

from cartogen_ai.core.agent.tools import layout_style as ls
from cartogen_ai.core.agent.tools.corridor_tools import index_flag


FULL = {"project": "Wadi Mujib culvert", "datum": "EGM96 (heights above mean sea level)", "units": "metres", "revision": "B", "drawn_by": "A. Engineer", "sheet": "1 of 3"}


class TestEngineeringBlock(unittest.TestCase):

    def test_every_field_is_printed_with_its_label_and_the_standing_note_is_last(self):
        text, missing = ls.engineering_block(FULL)
        self.assertEqual(missing, [])
        for label, value in (("PROJECT", "Wadi Mujib culvert"), ("DATUM", "EGM96"), ("UNITS", "metres"), ("REVISION", "B"), ("DRAWN BY", "A. Engineer"), ("SHEET", "1 of 3")):
            self.assertIn(f"{label}: {value}", text)
        self.assertTrue(text.endswith(ls.ENGINEERING_NOTE))
        self.assertIn("not survey-grade", text)
        self.assertIn("not for construction", text)

    def test_a_missing_datum_or_unit_is_printed_as_not_stated_and_named_never_guessed(self):
        text, missing = ls.engineering_block({"project": "Site A"})
        self.assertEqual(missing, ["datum", "units", "revision", "drawn_by", "sheet"])
        self.assertIn("DATUM: not stated", text)
        self.assertIn("UNITS: not stated", text)

    def test_a_long_value_is_cut_so_the_block_always_fits_and_a_non_dict_is_all_missing(self):
        text, _ = ls.engineering_block({"project": "x" * 500})
        self.assertLessEqual(len(text.splitlines()[0]), len("PROJECT: ") + ls.ENGINEERING_VALUE_MAX)
        text2, missing2 = ls.engineering_block(None)
        self.assertEqual(len(missing2), 6)
        self.assertIn("PROJECT: not stated", text2)


class TestIndexContours(unittest.TestCase):
    def test_every_fifth_ten_metre_line_is_an_index_line_counted_from_zero(self):
        flags = {e: index_flag(e, 10, 5) for e in (0, 10, 40, 50, 60, 100, 150)}
        self.assertEqual(flags, {0: 1, 10: 0, 40: 0, 50: 1, 60: 0, 100: 1, 150: 1})

    def test_a_float_a_hair_off_a_multiple_still_counts(self):
        self.assertEqual(index_flag(100.0000001, 10, 5), 1)
        self.assertEqual(index_flag(95.0, 10, 5), 0)


class TestRamps(unittest.TestCase):
    def test_the_cut_and_fill_ramp_is_symmetric_about_zero_with_white_in_the_middle(self):
        from cartogen_ai.core.agent.tools import terrain_flood_tools as tf
        items = tf.cut_fill_ramp_items(4.0)
        self.assertEqual([v for v, _c, _l in items], [-4.0, -2.0, 0.0, 2.0, 4.0])
        self.assertEqual(items[2][1], "#f7f7f7")
        self.assertIn("cut", items[0][2])
        self.assertIn("fill", items[-1][2])
        with self.assertRaises(ValueError):
            tf.cut_fill_ramp_items(0)

    def test_the_ramps_and_depth_colours_are_the_style_registrys_not_their_own(self):
        """One colour registry (core/representation/style_profiles.py); its palettes are the ones tests/test_style_profiles.py checks for colour-vision safety."""
        from cartogen_ai.core.agent.tools import terrain_flood_tools as tf
        from cartogen_ai.core.representation import style_profiles
        self.assertEqual([c for _v, c, _l in tf.cut_fill_ramp_items(4.0)], [c.lower() for c in style_profiles.colours("PuOr")])
        self.assertEqual([c for _v, c, _l in tf.hand_ramp_items(15)], [c.lower() for c in reversed(style_profiles.colours("Blues"))])
        self.assertEqual(list(tf.DEPTH_COLOURS), [c.lower() for c in style_profiles.colours("Blues")[1:]])
        self.assertEqual(style_profiles.spec("engineering", "difference")["palette"], "PuOr")        # the registry names this palette for cut and fill

    def test_the_hand_ramp_runs_from_the_stream_to_the_limit(self):
        from cartogen_ai.core.agent.tools import terrain_flood_tools as tf
        items = tf.hand_ramp_items(15)
        self.assertEqual(items[0][0], 0.0)
        self.assertEqual(items[-1][0], 15.0)
        self.assertEqual(items[0][2], "on the stream")
        with self.assertRaises(ValueError):
            tf.hand_ramp_items(-1)


if __name__ == "__main__":
    unittest.main()
