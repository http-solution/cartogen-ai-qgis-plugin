"""DEF-18 in real QGIS: population_access_gap on a small street grid. Measured on 2026-12-02 and kept as guards:
  * identical calls give identical figures (the figure that "moved" between the owner's two runs was not randomness);
  * giving a speed field changes the reachable figure materially (the first run carried none);
  * default_speed changes nothing on a road layer that has a class field (assumed class speeds win), so a model trying to move the figure with it saw no effect;
  * the reply now says which of these applies (speed_basis, speed_notes)."""
import os
import tempfile
import unittest

try:
    import numpy as np
    from osgeo import gdal, osr
    from qgis.core import QgsFeature, QgsGeometry, QgsProject, QgsRasterLayer, QgsVectorLayer
    LIVE = True
except ImportError:
    LIVE = False

X0, Y0, CRS = 500000.0, 3500000.0, "EPSG:32636"


@unittest.skipUnless(LIVE, "requires real QGIS with GDAL and numpy")
class TestAccessGapSpeeds(unittest.TestCase):
    def setUp(self):
        from tests.test_network_units_live import _boot
        why = _boot()
        if why:
            self.skipTest(why)
        QgsProject.instance().clear()
        self.addCleanup(QgsProject.instance().clear)
        project = QgsProject.instance()
        roads = QgsVectorLayer(f"LineString?crs={CRS}&field=highway:string&field=kmh:double", "roads", "memory")
        feats = []
        for i in range(13):
            for horizontal in (True, False):
                a, b = ((X0, Y0 + i * 500), (X0 + 6000, Y0 + i * 500)) if horizontal else ((X0 + i * 500, Y0), (X0 + i * 500, Y0 + 6000))
                f = QgsFeature(roads.fields())
                f.setGeometry(QgsGeometry.fromWkt(f"LINESTRING({a[0]} {a[1]},{b[0]} {b[1]})"))
                fast = i % 4 == 0
                f.setAttributes(["primary" if fast else "residential", 80.0 if fast else 20.0])
                feats.append(f)
        roads.dataProvider().addFeatures(feats)
        project.addMapLayer(roads)
        fac = QgsVectorLayer(f"Point?crs={CRS}&field=name:string", "facilities", "memory")
        for k, (x, y) in enumerate(((1000, 1000), (5000, 4500))):
            f = QgsFeature(fac.fields())
            f.setGeometry(QgsGeometry.fromWkt(f"POINT({X0 + x} {Y0 + y})"))
            f.setAttributes([f"h{k}"])
            fac.dataProvider().addFeature(f)
        project.addMapLayer(fac)
        area = QgsVectorLayer(f"Polygon?crs={CRS}&field=n:string", "area", "memory")
        f = QgsFeature(area.fields())
        f.setGeometry(QgsGeometry.fromWkt(f"POLYGON(({X0} {Y0},{X0 + 6000} {Y0},{X0 + 6000} {Y0 + 6000},{X0} {Y0 + 6000},{X0} {Y0}))"))
        f.setAttributes(["a"])
        area.dataProvider().addFeature(f)
        project.addMapLayer(area)
        path = os.path.join(tempfile.mkdtemp(), "pop.tif")
        ds = gdal.GetDriverByName("GTiff").Create(path, 60, 60, 1, gdal.GDT_Float32)
        ds.SetGeoTransform((X0, 100.0, 0, Y0 + 6000, 0, -100.0))
        srs = osr.SpatialReference()
        srs.ImportFromEPSG(32636)
        ds.SetProjection(srs.ExportToWkt())
        band = ds.GetRasterBand(1)
        band.SetNoDataValue(-9999)
        band.WriteArray((np.random.default_rng(7).random((60, 60)) * 10).astype("float32"))
        band.FlushCache()
        ds = None
        project.addMapLayer(QgsRasterLayer(path, "pop"))

    @staticmethod
    def _gap(**kw):
        from cartogen_ai.core.agent.tools.logistics_tools import population_access_gap
        args = {"facility_layer": "facilities", "road_network_layer": "roads", "population_raster_layer": "pop", "area_layer": "area", "travel_cost": 0.05, "strategy": "fastest"}
        args.update(kw)
        result = population_access_gap(**args)
        assert result.get("success"), result
        return result

    def test_identical_calls_give_identical_figures(self):
        figures = {round(self._gap()["reachable_population"], 6) for _ in range(3)}
        self.assertEqual(len(figures), 1)

    def test_a_speed_field_changes_the_figure_and_default_speed_does_not_on_a_classified_layer(self):
        plain = self._gap()
        faster = self._gap(default_speed=30)
        with_field = self._gap(speed_field="kmh")
        self.assertAlmostEqual(plain["reachable_population"], faster["reachable_population"], places=6)
        self.assertLess(with_field["reachable_population"], plain["reachable_population"] * 0.9)

    def test_the_reply_says_what_the_figure_rests_on(self):
        plain = self._gap()
        self.assertIn("ASSUMED speeds by road class", plain["speed_basis"])
        self.assertIn("default_speed applies only to roads of unknown class", plain["speed_basis"])
        self.assertTrue(any("ASSUMED speeds by road class" in n for n in plain["speed_notes"]))
        self.assertIn("'kmh' field", self._gap(speed_field="kmh")["speed_basis"])
        self.assertIn("DISTANCE", self._gap(strategy="shortest", travel_cost=2500)["speed_basis"])


if __name__ == "__main__":
    unittest.main()
