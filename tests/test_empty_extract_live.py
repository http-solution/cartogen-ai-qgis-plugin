"""DEF-22: a zero-feature extraction names the likely cause, run through the real Processing algorithm.

Written without a QGIS install: CI's first run is its first execution."""
import unittest

try:
    from qgis.core import QgsFeature, QgsGeometry, QgsProject, QgsVectorLayer
    LIVE = True
except ImportError:
    LIVE = False


@unittest.skipUnless(LIVE, "requires real QGIS")
class TestEmptyExtractLive(unittest.TestCase):
    def setUp(self):
        from tests.test_network_units_live import _boot
        why = _boot()
        if why:
            self.skipTest(why)
        QgsProject.instance().clear()
        self.addCleanup(QgsProject.instance().clear)

    def _layer(self, name, geometry, rows, crs="EPSG:4326"):
        layer = QgsVectorLayer(f"{geometry}?crs={crs}&field=gov:string", name, "memory")
        feats = []
        for wkt, gov in rows:
            f = QgsFeature(layer.fields())
            f.setGeometry(QgsGeometry.fromWkt(wkt))
            f.setAttributes([gov])
            feats.append(f)
        layer.dataProvider().addFeatures(feats)
        QgsProject.instance().addMapLayer(layer)
        return layer

    def test_an_expression_that_matches_nothing_lists_the_field_values(self):
        from cartogen_ai.core.agent.tools import processing_allowlist_tools as tools
        self._layer("districts", "Polygon", [("POLYGON((0 0,1 0,1 1,0 1,0 0))", "Taizz"), ("POLYGON((2 2,3 2,3 3,2 3,2 2))", "Aden")])
        result = tools.run_allowlisted_processing_algorithm(
            "native:extractbyexpression", {"INPUT": "districts", "EXPRESSION": "\"gov\" = 'Taiz'"}, new_layer_name="taiz_only")
        self.assertTrue(result.get("success"), result)
        self.assertEqual(result.get("feature_count"), 0, result)
        self.assertIn("'Taizz'", result.get("why_empty", ""), result)

    def _two_level_layer(self):
        """Districts with a governorate field and a district field, as an admin-2 download has: 'Taizz' is a governorate, never a district name."""
        layer = QgsVectorLayer("Polygon?crs=EPSG:4326&field=ADM1_EN:string&field=ADM2_EN:string", "yem_adm2", "memory")
        rows = [("Taizz", "Al Mudhaffar"), ("Taizz", "Salah"), ("Taizz", "Sabir Al Mawadim"), ("Aden", "Crater"), ("Aden", "Sira")]
        feats = []
        for i, (gov, district) in enumerate(rows):
            f = QgsFeature(layer.fields())
            f.setGeometry(QgsGeometry.fromWkt(f"POLYGON(({i} 0,{i + 1} 0,{i + 1} 1,{i} 1,{i} 0))"))
            f.setAttributes([gov, district])
            feats.append(f)
        layer.dataProvider().addFeatures(feats)
        QgsProject.instance().addMapLayer(layer)

    def test_a_governorate_name_filtered_on_the_district_field_points_at_the_right_field(self):
        """The likeliest cause of the owner's Taiz result (DEF-22): the filter names ADM2_EN but 'Taizz' lives in ADM1_EN."""
        from cartogen_ai.core.agent.tools import processing_allowlist_tools as tools
        self._two_level_layer()
        result = tools.run_allowlisted_processing_algorithm(
            "native:extractbyexpression", {"INPUT": "yem_adm2", "EXPRESSION": "\"ADM2_EN\" = 'Taizz'"}, new_layer_name="taiz_districts")
        self.assertTrue(result.get("success"), result)
        self.assertEqual(result.get("feature_count"), 0, result)
        why = result.get("why_empty", "")
        self.assertIn("but it IS a value of field 'ADM1_EN' (3 features)", why, result)
        self.assertIn("wrong field", why)
        fixed = tools.run_allowlisted_processing_algorithm(
            "native:extractbyexpression", {"INPUT": "yem_adm2", "EXPRESSION": "\"ADM1_EN\" = 'Taizz'"}, new_layer_name="taiz_fixed")
        self.assertEqual(fixed.get("feature_count"), 3, fixed)

    def test_a_near_spelling_in_any_field_is_offered(self):
        from cartogen_ai.core.agent.tools import processing_allowlist_tools as tools
        self._two_level_layer()
        result = tools.run_allowlisted_processing_algorithm(
            "native:extractbyexpression", {"INPUT": "yem_adm2", "EXPRESSION": "\"ADM1_EN\" = 'Taiz'"}, new_layer_name="taiz_typo")
        self.assertEqual(result.get("feature_count"), 0, result)
        self.assertIn("Close spellings: 'Taizz' in field 'ADM1_EN'", result.get("why_empty", ""), result)

    def test_a_location_test_against_non_overlapping_layers_says_so(self):
        from cartogen_ai.core.agent.tools import processing_allowlist_tools as tools
        self._layer("facilities", "Point", [("POINT(50 50)", "x")])
        self._layer("districts", "Polygon", [("POLYGON((0 0,1 0,1 1,0 1,0 0))", "Taizz")])
        result = tools.run_allowlisted_processing_algorithm(
            "native:extractbylocation", {"INPUT": "facilities", "PREDICATE": [0], "INTERSECT": "districts"}, new_layer_name="inside")
        self.assertTrue(result.get("success"), result)
        self.assertEqual(result.get("feature_count"), 0, result)
        self.assertIn("extents do not overlap", result.get("why_empty", ""), result)


if __name__ == "__main__":
    unittest.main()
