"""An extraction that returns nothing says why (DEF-22).

Why: in the owner's Taiz run (2026-11-01) native:extractbyexpression and native:extractbylocation both returned 0 features and the reply
only said "check the inputs". The log held no arguments, so the real cause is unknown; the reply now shows what the layer holds."""
import unittest

from cartogen_ai.core.agent.tools import processing_allowlist_tools as tools


class TestEmptyExtractSaysWhy(unittest.TestCase):
    def test_an_expression_miss_lists_the_values_the_field_holds(self):
        hint = tools.empty_extract_hint("native:extractbyexpression", {
            "input_name": "yem_adm2", "input_count": 333, "fields": ["ADM1_EN", "ADM2_EN"],
            "values": {"ADM1_EN": ["Aden", "Taizz", "Sana'a"]}, "expression": "\"ADM1_EN\" = 'Taiz'"})
        self.assertIn("none of the 333 features in yem_adm2", hint)
        self.assertIn("'Taizz'", hint)
        self.assertIn("spelling and case", hint)

    def test_a_value_typed_against_the_wrong_field_is_found_in_the_right_one(self):
        """The likeliest cause of the owner's Taiz result: 'Taiz' is a governorate, filtered here on the DISTRICT field."""
        counts = {"ADM1_EN": {"Taizz": 23, "Aden": 8, "Sana'a": 15}, "ADM2_EN": {"Al Mudhaffar": 1, "Salah": 1, "Sabir Al Mawadim": 1}}
        found = tools.literal_matches("Taizz", counts)
        self.assertEqual(found["exact"], [("ADM1_EN", 23)])
        hint = tools.empty_extract_hint("native:extractbyexpression", {
            "input_name": "yem_adm2", "input_count": 333, "fields": ["ADM1_EN", "ADM2_EN"], "values": {"ADM2_EN": ["Al Mudhaffar", "Salah"]},
            "expression": "\"ADM2_EN\" = 'Taizz'", "literals": {"Taizz": found}})
        self.assertIn("'Taizz' is not a value of the field(s) in the expression, but it IS a value of field 'ADM1_EN' (23 features)", hint)
        self.assertIn("wrong field", hint)

    def test_a_near_spelling_is_offered(self):
        found = tools.literal_matches("Taiz", {"NAME": {"Ta'izz": 5, "Aden": 3}})
        self.assertEqual(found["exact"], [])
        self.assertEqual(found["near"], [("NAME", "Ta'izz")])
        hint = tools.empty_extract_hint("native:extractbyexpression", {"input_count": 8, "fields": ["NAME"], "values": {"NAME": ["Aden"]}, "literals": {"Taiz": found}})
        self.assertIn("Close spellings: 'Ta'izz' in field 'NAME'", hint)

    def test_a_value_that_exists_nowhere_says_so(self):
        found = tools.literal_matches("Atlantis", {"NAME": {"Aden": 1, "Sanaa": 1}})
        hint = tools.empty_extract_hint("native:extractbyexpression", {"input_name": "d", "input_count": 2, "fields": ["NAME"], "values": {"NAME": ["Aden", "Sanaa"]}, "literals": {"Atlantis": found}})
        self.assertIn("'Atlantis' is not a value of any text field of d", hint)

    def test_quoted_values_are_read_from_an_expression_with_escapes_and_no_repeats(self):
        self.assertEqual(tools.expression_literals("\"a\" = 'Taiz' OR \"b\" = 'O''Brien' OR \"c\" = 'Taiz'"), ["Taiz", "O'Brien"])
        self.assertEqual(tools.expression_literals("\"pop\" > 100"), [])
        self.assertEqual(tools.expression_literals(None), [])

    def test_a_value_found_in_the_field_the_expression_uses_is_not_called_the_wrong_field(self):
        found = tools.literal_matches("Aden", {"ADM1_EN": {"Aden": 8}})
        hint = tools.empty_extract_hint("native:extractbyexpression", {"input_count": 8, "fields": ["ADM1_EN"], "values": {"ADM1_EN": ["Aden"]}, "literals": {"Aden": found}})
        self.assertNotIn("wrong field", hint)

    def test_a_long_value_list_is_cut(self):
        hint = tools.empty_extract_hint("native:extractbyexpression", {
            "input_count": 50, "values": {"F": [f"v{i}" for i in range(30)]}})
        self.assertIn("'v11'", hint)
        self.assertNotIn("'v12'", hint)
        self.assertIn("...", hint)

    def test_an_empty_input_is_blamed_not_the_filter(self):
        hint = tools.empty_extract_hint("native:extractbyexpression", {"input_name": "taiz", "input_count": 0})
        self.assertIn("input is empty, not the filter", hint)

    def test_a_location_miss_names_different_crs_and_non_overlap(self):
        hint = tools.empty_extract_hint("native:extractbylocation", {
            "input_name": "facilities", "input_count": 900, "other_name": "taiz_districts", "other_count": 23,
            "crs_input": "EPSG:4326", "crs_other": "EPSG:32638"})
        self.assertIn("different coordinate systems (EPSG:4326 and EPSG:32638)", hint)
        far = tools.empty_extract_hint("native:extractbylocation", {
            "input_count": 5, "other_count": 3, "extents_intersect": False})
        self.assertIn("extents do not overlap", far)

    def test_an_empty_comparison_layer_is_named(self):
        hint = tools.empty_extract_hint("native:extractbylocation", {
            "input_name": "facilities", "input_count": 900, "other_name": "taiz_clean", "other_count": 0})
        self.assertIn("taiz_clean is empty", hint)

    def test_other_algorithms_get_no_hint(self):
        self.assertEqual(tools.empty_extract_hint("native:buffer", {"input_count": 3}), "")
        self.assertNotIn("native:buffer", tools._EMPTY_HINT_ALGORITHM_IDS)

    def test_output_report_adds_why_empty_only_for_a_zero_feature_extraction(self):
        class Layer:
            def featureCount(self):
                return 0
        plain = tools._output_report(Layer(), "native:buffer", {})
        self.assertNotIn("why_empty", plain)
        self.assertIn("warning", plain)


if __name__ == "__main__":
    unittest.main()
