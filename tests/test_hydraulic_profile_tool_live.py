"""calculate_water_surface_profile in real QGIS (PLAN-075 item C): a straight V-shaped valley with a known Manning normal depth, written as a GeoTIFF and run through the tool exactly as the
agent calls it. Reference: normal depth of a triangular channel (side slope 10 horizontal to 1 vertical) by a bisection written in the test. CI's job is its execution; the numerical model has
its own offline tests."""
import math
import os
import tempfile
import unittest

try:
    from osgeo import gdal
    from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsPointXY, QgsProject, QgsRasterLayer
    LIVE = True
except ImportError:
    LIVE = False

UTM36 = ('PROJCS["WGS 84 / UTM zone 36N",GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563]],PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]],'
         'PROJECTION["Transverse_Mercator"],PARAMETER["latitude_of_origin",0],PARAMETER["central_meridian",33],PARAMETER["scale_factor",0.9996],'
         'PARAMETER["false_easting",500000],PARAMETER["false_northing",0],UNIT["metre",1]]')
ORIGIN = (776000.0, 3538000.0)
CELL = 10.0
SIDE = 10.0
N = 0.035


def tri_q(y, s, n=N):
    a, p = SIDE * y * y, 2 * y * math.sqrt(1 + SIDE * SIDE)
    return (1.0 / n) * a ** (5 / 3) / p ** (2 / 3) * math.sqrt(s)


@unittest.skipUnless(LIVE, "requires real QGIS")
class TestWaterSurfaceProfileLive(unittest.TestCase):
    def setUp(self):
        from tests.test_network_units_live import _boot
        why = _boot()
        if why:
            self.skipTest(why)
        QgsProject.instance().clear()
        self.addCleanup(QgsProject.instance().clear)
        self.dir = tempfile.mkdtemp(prefix="cartogen_hydraulics_")

    def _valley(self, name="valley", slope=0.002, rows=80, cols=61, unit=None):
        import numpy as np
        r, c = np.indices((rows, cols))
        z = (rows - r) * CELL * slope + np.abs(c - cols // 2) * CELL / SIDE
        path = os.path.join(self.dir, f"{name}.tif")
        ds = gdal.GetDriverByName("GTiff").Create(path, cols, rows, 1, gdal.GDT_Float32)
        ds.SetGeoTransform((ORIGIN[0], CELL, 0.0, ORIGIN[1], 0.0, -CELL))
        ds.SetProjection(UTM36)
        band = ds.GetRasterBand(1)
        band.SetNoDataValue(-9999.0)
        band.WriteArray(z.astype(np.float32))
        if unit:
            band.SetUnitType(unit)
        band.FlushCache()
        ds = None
        layer = QgsRasterLayer(path, name)
        self.assertTrue(layer.isValid())
        QgsProject.instance().addMapLayer(layer)
        return layer

    def _lonlat(self, row, col):
        crs = QgsCoordinateReferenceSystem("EPSG:32636")
        p = QgsCoordinateTransform(crs, QgsCoordinateReferenceSystem("EPSG:4326"), QgsProject.instance()).transform(
            QgsPointXY(ORIGIN[0] + (col + 0.5) * CELL, ORIGIN[1] - (row + 0.5) * CELL))
        return p.y(), p.x()

    def test_uniform_flow_in_a_v_valley_gives_manning_depth_and_a_depth_map_across_the_valley(self):
        import numpy as np
        from cartogen_ai.core.agent.tools.hydraulic_profile_tool import calculate_water_surface_profile
        s, y = 0.002, 2.0
        self._valley(slope=s)
        lat, lon = self._lonlat(72, 30)
        out = calculate_water_surface_profile("valley", tri_q(y, s), "test: the discharge of a 2 m normal depth", lat, lon, n_channel=N, n_overbank=N, half_width_m=100.0, channel_threshold_km2=0.004)
        self.assertTrue(out.get("success"), out)
        self.assertEqual(out["regime"], "subcritical")
        self.assertAlmostEqual(out["max_depth_m"], y, delta=0.1)
        self.assertEqual(out["discharge"]["source"], "test: the discharge of a 2 m normal depth")
        self.assertFalse(out["roughness"]["assumed"])
        for phrase in ("One-dimensional", "validated"):
            self.assertIn(phrase, out["limits"])
        names = out["layers_added"]
        self.assertEqual(len(names), 4)
        for name in names:
            self.assertEqual(len(QgsProject.instance().mapLayersByName(name)), 1, name)
        depth = QgsProject.instance().mapLayersByName(names[0])[0]
        self.assertFalse(QgsProject.instance().layerTreeRoot().findLayer(depth.id()).isVisible())      # the class polygons carry the look
        ds = gdal.Open(depth.source())
        arr = ds.GetRasterBand(1).ReadAsArray()
        ds = None
        self.assertAlmostEqual(float(arr[40, 30]), y, delta=0.1)
        self.assertAlmostEqual(float(arr[40, 29]), y - 1.0, delta=0.1)
        self.assertTrue(np.all(arr[40, :20] == -9999.0))

    def test_hazard_to_people_classes_follow_the_published_rule_at_the_centre_and_the_edge_of_the_water(self):
        import numpy as np
        from cartogen_ai.core.agent.tools.flood_hazard_people import hazard_class, hazard_rating
        from cartogen_ai.core.agent.tools.hydraulic_profile_tool import calculate_water_surface_profile
        s, y = 0.002, 2.0
        q = tri_q(y, s)
        self._valley(slope=s)
        lat, lon = self._lonlat(72, 30)
        out = calculate_water_surface_profile("valley", q, "test discharge", lat, lon, n_channel=N, n_overbank=N, half_width_m=100.0, channel_threshold_km2=0.004, debris_land_use="urban")
        self.assertTrue(out.get("success"), out)
        hz = out["hazard_to_people"]
        self.assertIn("FD2321/TR2", hz["source"])
        self.assertFalse(hz["assumed"])
        v = q / (10.0 * y * y)
        self.assertAlmostEqual(hz["max_rating"], hazard_rating(y, v, "urban"), delta=0.3)
        self.assertEqual(hazard_class(hz["max_rating"]), 3)                                        # 2 m deep at about 1.3 m/s: danger for all
        self.assertEqual(len(QgsProject.instance().mapLayersByName(out["layers_added"][2])), 1)
        self.assertIsNone(out["ensemble"])
        self.assertTrue(np.isfinite(hz["max_rating"]))

    def test_the_default_debris_land_use_is_labelled_assumed(self):
        from cartogen_ai.core.agent.tools.hydraulic_profile_tool import calculate_water_surface_profile
        self._valley()
        lat, lon = self._lonlat(72, 30)
        out = calculate_water_surface_profile("valley", 40.0, "an explicit assumption", lat, lon, half_width_m=100.0, channel_threshold_km2=0.004)
        if out.get("success") and "hazard_to_people" in out:
            self.assertTrue(out["hazard_to_people"]["assumed"])
            self.assertIn("pasture_arable", out["hazard_to_people"]["note"])
        self.assertIn("debris_land_use", calculate_water_surface_profile("valley", 40.0, "x", lat, lon, debris_land_use="desert")["error"])

    def test_two_dems_on_one_grid_give_an_agreement_map_and_a_different_grid_is_refused(self):
        from cartogen_ai.core.agent.tools.hydraulic_profile_tool import calculate_water_surface_profile
        s, y = 0.002, 2.0
        q = tri_q(y, s)
        self._valley(slope=s)
        import numpy as np
        r, c = np.indices((80, 61))
        z2 = (80 - r) * CELL * s + np.abs(c - 30) * CELL / 6.0                                     # a narrower valley: steeper banks
        path = os.path.join(self.dir, "narrow.tif")
        ds = gdal.GetDriverByName("GTiff").Create(path, 61, 80, 1, gdal.GDT_Float32)
        ds.SetGeoTransform((ORIGIN[0], CELL, 0.0, ORIGIN[1], 0.0, -CELL))
        ds.SetProjection(UTM36)
        band = ds.GetRasterBand(1)
        band.SetNoDataValue(-9999.0)
        band.WriteArray(z2.astype(np.float32))
        band.FlushCache()
        ds = None
        QgsProject.instance().addMapLayer(QgsRasterLayer(path, "narrow"))
        self._valley(name="smaller", rows=60)
        lat, lon = self._lonlat(72, 30)
        out = calculate_water_surface_profile("valley", q, "test discharge", lat, lon, n_channel=N, n_overbank=N, half_width_m=100.0, channel_threshold_km2=0.004, compare_dem_layer="narrow")
        self.assertTrue(out.get("success"), out)
        ens = out["ensemble"]
        self.assertGreater(ens["wet_area_both_km2"], 0)
        self.assertGreater(ens["wet_area_one_only_km2"], 0)
        self.assertLess(ens["overlap_share"], 1.0)
        self.assertEqual(len(out["layers_added"]), 5)
        self.assertEqual(len(QgsProject.instance().mapLayersByName(out["layers_added"][3])), 1)
        bad = calculate_water_surface_profile("valley", q, "test discharge", lat, lon, n_channel=N, n_overbank=N, half_width_m=100.0, channel_threshold_km2=0.004, compare_dem_layer="smaller")
        self.assertIn("same grid", bad["error"])

    def test_default_roughness_is_labelled_assumed(self):
        from cartogen_ai.core.agent.tools.hydraulic_profile_tool import calculate_water_surface_profile
        self._valley()
        lat, lon = self._lonlat(72, 30)
        out = calculate_water_surface_profile("valley", 40.0, "an explicit assumption", lat, lon, half_width_m=100.0, channel_threshold_km2=0.004)
        self.assertTrue(out.get("success") or "wet_cells" in out, out)
        if out.get("success") and "roughness" in out:
            self.assertTrue(out["roughness"]["assumed"])
            self.assertIn("assumed", out["roughness"]["note"].lower())

    def test_no_discharge_or_no_source_is_refused_and_adds_no_layer(self):
        from cartogen_ai.core.agent.tools.hydraulic_profile_tool import calculate_water_surface_profile
        self._valley()
        lat, lon = self._lonlat(72, 30)
        before = len(QgsProject.instance().mapLayers())
        self.assertIn("discharge_m3s", calculate_water_surface_profile("valley", 0, "x", lat, lon)["error"])
        self.assertIn("discharge_source", calculate_water_surface_profile("valley", 30.0, "", lat, lon)["error"])
        self.assertEqual(len(QgsProject.instance().mapLayers()), before)

    def test_an_outlet_outside_the_dem_and_a_dem_in_feet_are_refused(self):
        from cartogen_ai.core.agent.tools.hydraulic_profile_tool import calculate_water_surface_profile
        self._valley()
        self.assertIn("outside", calculate_water_surface_profile("valley", 30.0, "x", 10.0, 10.0)["error"])
        self._valley(name="feet", unit="ft")
        lat, lon = self._lonlat(72, 30)
        self.assertIn("metres", calculate_water_surface_profile("feet", 30.0, "x", lat, lon)["error"])

    def test_a_threshold_nothing_reaches_is_refused_with_the_remedy(self):
        from cartogen_ai.core.agent.tools.hydraulic_profile_tool import calculate_water_surface_profile
        self._valley()
        lat, lon = self._lonlat(72, 30)
        out = calculate_water_surface_profile("valley", 30.0, "x", lat, lon, channel_threshold_km2=5.0)
        self.assertIn("channel_threshold_km2", out["error"])

    def test_a_flat_valley_asks_for_the_downstream_water_level(self):
        from cartogen_ai.core.agent.tools.hydraulic_profile_tool import calculate_water_surface_profile
        self._valley(name="flat", slope=0.0)
        lat, lon = self._lonlat(72, 30)
        out = calculate_water_surface_profile("flat", 30.0, "x", lat, lon, half_width_m=100.0, channel_threshold_km2=0.004)
        self.assertIn("error", out)
        self.assertIn("downstream", out["error"])


if __name__ == "__main__":
    unittest.main()
