"""Live-QGIS check of the layer builds of the US hydrology data tools (gauges, USGS basin outline with a comparison, NHD lines), from hand-made network-phase results, no network. Needs real
qgis bindings; skips itself without them (the qgis-live-tests job runs it)."""
import unittest

from cartogen_ai.core.models.confidence import CONFIDENCE_PROPERTY_KEY

try:
    from qgis.core import QgsFeature, QgsGeometry, QgsProject, QgsVectorLayer
    LIVE = True
except ImportError:
    LIVE = False

SQUARE = {"type": "Polygon", "coordinates": [[[-75.90, 39.90], [-75.80, 39.90], [-75.80, 40.00], [-75.90, 40.00], [-75.90, 39.90]]]}


@unittest.skipUnless(LIVE, "requires real QGIS")
class TestUsHydrologyLayersLive(unittest.TestCase):
    def setUp(self):
        from tests.test_network_units_live import _boot
        why = _boot()
        if why:
            self.skipTest(why)
        QgsProject.instance().clear()
        self.addCleanup(QgsProject.instance().clear)

    def test_gauges_become_a_point_layer_with_metric_values_and_a_provisional_warning(self):
        from cartogen_ai.core.agent.tools import us_hydrology_data_tools as u
        res = u.add_gauges_layer_main_thread_phase({"success": True, "radius_km": 20.0, "truncated": False, "gauges": [
            {"site_no": "01480617", "name": "WB Brandywine at Modena", "lat": 39.96, "lon": -75.80, "drainage_km2": 142.4, "discharge_m3s": 1.73, "stage_m": 0.97, "reading_time": "2026-12-05T10:30"},
            {"site_no": "01480700", "name": "No reading", "lat": 39.97, "lon": -75.81, "drainage_km2": None, "discharge_m3s": None, "stage_m": None, "reading_time": None}]})
        self.assertTrue(res["success"], res)
        layer = QgsProject.instance().mapLayersByName("USGS stream gauges")[0]
        self.assertEqual((layer.featureCount(), layer.isSpatial()), (2, True))
        self.assertIn("PROVISIONAL", res["message"])
        self.assertIn("OBSERVED", layer.customProperty(CONFIDENCE_PROPERTY_KEY))

    def test_the_usgs_basin_is_added_with_an_area_and_compared_with_a_basin_in_the_project(self):
        from cartogen_ai.core.agent.tools import us_hydrology_data_tools as u
        mine = QgsVectorLayer("Polygon?crs=EPSG:4326&field=id:int", "Watershed basin", "memory")
        f = QgsFeature(mine.fields())
        f.setGeometry(QgsGeometry.fromWkt("POLYGON((-75.90 39.90, -75.85 39.90, -75.85 40.00, -75.90 40.00, -75.90 39.90))"))       # the western half of the USGS square
        f.setAttributes([1])
        mine.dataProvider().addFeatures([f])
        QgsProject.instance().addMapLayer(mine)
        res = u.add_basin_outline_layer_main_thread_phase({"success": True, "site_no": "01480617", "station": "Modena", "geometry": SQUARE, "published_area_km2": 85.0, "source": "USGS"},
                                                          None, "Watershed basin")
        self.assertTrue(res["success"], res)
        self.assertGreater(res["outline_area_km2"], 92)
        self.assertLess(res["outline_area_km2"], 98)           # 0.1 x 0.1 degrees at 40 N is 8.5 km x 11.1 km, about 95 km2 (checked by hand)
        cmp_ = res["comparison"]
        self.assertAlmostEqual(cmp_["area_difference_percent"], -50.0, delta=1.5)
        self.assertAlmostEqual(cmp_["overlap_of_union"], 0.5, delta=0.02)
        self.assertIn("model product", res["message"])

    def test_a_self_touching_basin_is_repaired_and_the_overlap_is_a_real_number(self):
        # live Pennsylvania 2026-12-05: a basin of merged raster cells made GEOS fail and the tool printed an overlap of 0 over a union of 1
        from cartogen_ai.core.agent.tools import us_hydrology_data_tools as u
        mine = QgsVectorLayer("Polygon?crs=EPSG:4326&field=id:int", "Bowtie basin", "memory")
        f = QgsFeature(mine.fields())
        f.setGeometry(QgsGeometry.fromWkt("POLYGON((-75.90 39.90, -75.80 40.00, -75.80 39.90, -75.90 40.00, -75.90 39.90))"))       # a bow-tie: invalid
        f.setAttributes([1])
        mine.dataProvider().addFeatures([f])
        QgsProject.instance().addMapLayer(mine)
        res = u.add_basin_outline_layer_main_thread_phase({"success": True, "site_no": "01480617", "station": "Modena", "geometry": SQUARE, "published_area_km2": 95.0, "source": "USGS"}, None, "Bowtie basin")
        cmp_ = res.get("comparison")
        self.assertIsNotNone(cmp_, res)
        self.assertGreater(cmp_["overlap_km2"], 10)
        self.assertLess(cmp_["overlap_of_union"], 0.9)

    def test_comparing_with_a_layer_that_is_not_there_says_so_and_keeps_the_basin(self):
        from cartogen_ai.core.agent.tools import us_hydrology_data_tools as u
        res = u.add_basin_outline_layer_main_thread_phase({"success": True, "site_no": "01480617", "station": "Modena", "geometry": SQUARE, "published_area_km2": 85.0, "source": "USGS"}, None, "Nope")
        self.assertIn("not found", res["comparison_error"])
        self.assertEqual(len(QgsProject.instance().mapLayersByName("USGS basin 01480617")), 1)

    def test_nhd_lines_become_a_line_layer_and_the_reply_names_the_stream_layer_to_pass_on(self):
        from cartogen_ai.core.agent.tools import us_hydrology_data_tools as u
        feats = [{"geometry": {"type": "LineString", "coordinates": [[-75.9, 39.9], [-75.8, 39.95]]}, "properties": {"gnis_name": "Brandywine Creek", "ftype": 460, "lengthkm": 3.2, "reachcode": "02040205000001"}},
                 {"geometry": {"type": "MultiLineString", "coordinates": [[[-75.7, 39.9], [-75.6, 39.9]], [[-75.5, 39.9], [-75.4, 39.9]]]}, "properties": {"gnis_name": None, "ftype": 558, "lengthkm": 1.0, "reachcode": "x"}},
                 {"geometry": None, "properties": {}}]
        res = u.add_flowlines_layer_main_thread_phase({"success": True, "features": feats, "radius_km": 10.0, "truncated": False})
        self.assertEqual(res["line_count"], 2)
        self.assertIn("stream_layer='NHD stream lines'", res["message"])
        self.assertEqual(QgsProject.instance().mapLayersByName("NHD stream lines")[0].geometryType(), 1)

    def test_running_again_replaces_the_layer_and_no_data_adds_nothing(self):
        from cartogen_ai.core.agent.tools import us_hydrology_data_tools as u
        data = {"success": True, "radius_km": 5.0, "truncated": False, "gauges": [{"site_no": "1", "name": "a", "lat": 1.0, "lon": 1.0, "drainage_km2": 1.0, "discharge_m3s": None, "stage_m": None, "reading_time": None}]}
        u.add_gauges_layer_main_thread_phase(data)
        u.add_gauges_layer_main_thread_phase(data)
        self.assertEqual(len(QgsProject.instance().mapLayersByName("USGS stream gauges")), 1)
        QgsProject.instance().clear()
        self.assertTrue(u.add_gauges_layer_main_thread_phase({"success": True, "no_data": True, "message": "none"})["no_data"])
        self.assertEqual(len(QgsProject.instance().mapLayers()), 0)


if __name__ == "__main__":
    unittest.main()
