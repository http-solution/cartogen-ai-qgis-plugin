"""rc9 Windows run, row E3 (2026-11-29): a chart and an elevation profile added without a position to a standard layout left the profile no free spot, so it sat at 10, 10 over the header and
the map. When the first page has no free spot the item now goes on a new page of the same layout; a call that fails its checks adds no page."""
import os
import tempfile
import unittest

try:
    from qgis.core import QgsFeature, QgsGeometry, QgsProject, QgsRasterLayer, QgsVectorLayer
    LIVE = True
except ImportError:
    LIVE = False


@unittest.skipUnless(LIVE, "requires real QGIS")
class TestNewPageWhenNoFreeSpot(unittest.TestCase):
    def setUp(self):
        from tests.test_chat_widget_live import _boot_qgis
        _boot_qgis()
        QgsProject.instance().clear()
        self.addCleanup(QgsProject.instance().clear)
        try:
            from osgeo import gdal, osr
            import numpy as np
        except ImportError:
            self.skipTest("gdal or numpy missing")
        path = os.path.join(tempfile.mkdtemp(prefix="cartogen_np_"), "dem.tif")
        ds = gdal.GetDriverByName("GTiff").Create(path, 20, 20, 1, gdal.GDT_Float32)
        ds.SetGeoTransform((44.0, 0.01, 0.0, 15.2, 0.0, -0.01))
        srs = osr.SpatialReference()
        srs.ImportFromEPSG(4326)
        ds.SetProjection(srs.ExportToWkt())
        ds.GetRasterBand(1).WriteArray(np.arange(400, dtype=np.float32).reshape(20, 20))
        ds.FlushCache()
        ds = None
        dem = QgsRasterLayer(path, "dem")
        QgsProject.instance().addMapLayer(dem)
        roads = QgsVectorLayer("LineString?crs=EPSG:4326&field=name:string", "roads", "memory")
        f = QgsFeature(roads.fields())
        f.setGeometry(QgsGeometry.fromWkt("LINESTRING(44.01 15.1, 44.19 15.02)"))
        f.setAttributes(["r"])
        roads.dataProvider().addFeatures([f])
        QgsProject.instance().addMapLayer(roads)
        pop = QgsVectorLayer("Point?crs=EPSG:4326&field=name:string&field=pop:integer", "pop", "memory")
        feats = []
        for i, (n, p) in enumerate([("a", 5), ("b", 9)]):
            g = QgsFeature(pop.fields())
            g.setGeometry(QgsGeometry.fromWkt(f"POINT({44.05 + i * 0.05} 15.05)"))
            g.setAttributes([n, p])
            feats.append(g)
        pop.dataProvider().addFeatures(feats)
        QgsProject.instance().addMapLayer(pop)
        from cartogen_ai.core.agent.tools.elevation_tools import set_layer_elevation
        set_layer_elevation("dem", enabled=True)

    def _layout(self):
        from cartogen_ai.core.agent.tools.layout_tools import create_print_layout
        result = create_print_layout("Placement Test")
        self.assertTrue(result.get("success"), result)
        return result["layout_name"], QgsProject.instance().layoutManager().layoutByName(result["layout_name"])

    def test_a_profile_with_no_free_spot_goes_on_a_new_page_not_over_the_map(self):
        from cartogen_ai.core.agent.tools.layout_chart_profile_tools import add_layout_chart, add_layout_elevation_profile
        name, layout = self._layout()
        self.assertTrue(add_layout_chart(name, "pop", "name", "pop").get("success"))
        self.assertEqual(layout.pageCollection().pageCount(), 1)
        profile = add_layout_elevation_profile(name, ["dem"], along_layer="roads")
        self.assertTrue(profile.get("success"), profile)
        self.assertEqual(layout.pageCollection().pageCount(), 2)
        self.assertGreaterEqual(profile["y_mm"], layout.pageCollection().page(1).pos().y())
        self.assertIn("new page", profile.get("placement_note", ""))

    def test_a_call_that_fails_its_checks_adds_no_page(self):
        from cartogen_ai.core.agent.tools.layout_chart_profile_tools import add_layout_elevation_profile
        name, layout = self._layout()
        self.assertIn("error", add_layout_elevation_profile(name, ["nope"], along_layer="roads"))
        self.assertEqual(layout.pageCollection().pageCount(), 1)


if __name__ == "__main__":
    unittest.main()
