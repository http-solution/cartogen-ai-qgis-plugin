"""Live-QGIS check of the layer build of load_copernicus_ems_activation: a product zip written with GDAL (a shapefile of an observed extent, one of a modelled extent and a depth GeoTIFF) is
unpacked and added as layers, each tagged observed or modelled. No network. Needs real qgis bindings; skips itself without them (the qgis-live-tests job runs it)."""
import os
import tempfile
import unittest
import zipfile

from cartogen_ai.core.models.confidence import CONFIDENCE_PROPERTY_KEY

try:
    from qgis.core import QgsProject
    LIVE = True
except ImportError:
    LIVE = False

STEM = "EMSR936_AOI01_DEL_PRODUCT_"


def _write_product_zip(folder):
    import numpy as np
    from osgeo import gdal, ogr, osr
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(4326)
    shp_dir = tempfile.mkdtemp(dir=folder)
    for kind in ("observedEventA", "modelledEventA"):
        ds = ogr.GetDriverByName("ESRI Shapefile").CreateDataSource(shp_dir)
        lyr = ds.CreateLayer(f"{STEM}{kind}_v1", srs=srs, geom_type=ogr.wkbPolygon)
        f = ogr.Feature(lyr.GetLayerDefn())
        f.SetGeometry(ogr.CreateGeometryFromWkt("POLYGON((-79.6 -2.1, -79.5 -2.1, -79.5 -2.0, -79.6 -2.0, -79.6 -2.1))"))
        lyr.CreateFeature(f)
        ds = None
    tif = os.path.join(shp_dir, f"{STEM}floodDepthA_v1.tif")
    r = gdal.GetDriverByName("GTiff").Create(tif, 10, 10, 1, gdal.GDT_Float32)
    r.SetGeoTransform((-79.6, 0.01, 0, -2.0, 0, -0.01))
    r.SetProjection(srs.ExportToWkt())
    r.GetRasterBand(1).WriteArray(np.full((10, 10), 1.5, dtype=np.float32))
    r = None
    zp = os.path.join(folder, "product.zip")
    with zipfile.ZipFile(zp, "w") as z:
        for name in os.listdir(shp_dir):
            z.write(os.path.join(shp_dir, name), name)
    return zp


def _result(zip_path):
    return {"success": True, "code": "EMSR936", "name": "Flood in Ecuador", "category": "Flood", "event_time": "2026-11-12T23:00:00", "countries": ["Ecuador"], "reason": "Heavy rain.", "report_link": None,
            "aois": [{"name": "Milagro", "number": 1, "extent": "POLYGON ((-79.6 -2.1, -79.5 -2.1, -79.5 -2.0, -79.6 -2.0, -79.6 -2.1))"}], "products_available": 1,
            "products": [{"type": "DEL", "aoi": "Milagro", "version": 1, "delivered": "2026-11-17T18:53:03", "zip_path": zip_path, "images": [{"sensor": "Sentinel-1", "type": "radar", "acquired": "2026-11-17T11:00:00"}],
                          "stats": {"Flooded area": {"None": {"unit": "ha", "total": 3437.4, "affected": None}}}}]}


@unittest.skipUnless(LIVE, "requires real QGIS")
class TestEmsLayersLive(unittest.TestCase):
    def setUp(self):
        from tests.test_network_units_live import _boot
        why = _boot()
        if why:
            self.skipTest(why)
        QgsProject.instance().clear()
        self.addCleanup(QgsProject.instance().clear)
        self.folder = tempfile.mkdtemp()

    def test_an_activation_becomes_an_area_layer_vector_and_raster_layers_each_tagged_observed_or_modelled(self):
        from cartogen_ai.core.agent.tools import copernicus_ems_tools as ems
        res = ems.add_ems_layers_main_thread_phase(_result(_write_product_zip(self.folder)))
        self.assertTrue(res["success"], res)
        names = res["layers_added"]
        self.assertEqual(len(names), 4, names)
        self.assertIn("EMSR936 area of interest", names)
        self.assertTrue(any(n.endswith("(depth raster)") for n in names))
        confidence = {n: QgsProject.instance().mapLayersByName(n)[0].customProperty(CONFIDENCE_PROPERTY_KEY) for n in names}
        modelled = [n for n in names if "modelledEventA" in n]
        observed = [n for n in names if "observedEventA" in n]
        self.assertIn("MODELED", confidence[modelled[0]])
        self.assertIn("OBSERVED", confidence[observed[0]])
        self.assertIn("Sentinel-1", str(res["products"][0]["images"]))
        self.assertEqual(res["products"][0]["statistics"]["Flooded area"]["None"], "3437.4 ha")
        self.assertIn("Copernicus Emergency Management Service (EMSR936)", res["attribution"])
        self.assertIn("what analysts could see", res["caveats"])

    def test_running_again_replaces_the_layers_of_that_activation_and_nothing_else(self):
        from qgis.core import QgsVectorLayer

        from cartogen_ai.core.agent.tools import copernicus_ems_tools as ems
        other = QgsVectorLayer("Point?crs=EPSG:4326", "mine", "memory")
        QgsProject.instance().addMapLayer(other)
        ems.add_ems_layers_main_thread_phase(_result(_write_product_zip(self.folder)))
        ems.add_ems_layers_main_thread_phase(_result(_write_product_zip(tempfile.mkdtemp())))
        self.assertEqual(len(QgsProject.instance().mapLayers()), 5)          # 4 EMS layers once, plus the person's own
        self.assertIn(other.id(), QgsProject.instance().mapLayers())

    def test_a_product_that_failed_to_download_or_is_not_a_zip_is_reported_and_the_rest_still_load(self):
        from cartogen_ai.core.agent.tools import copernicus_ems_tools as ems
        res = _result(None)
        res["products"][0]["download_error"] = "OSError: reset"
        bad = ems.add_ems_layers_main_thread_phase(res)
        self.assertEqual(bad["layers_added"], ["EMSR936 area of interest"])
        self.assertIn("OSError", bad["products"][0]["error"])
        notzip = os.path.join(self.folder, "x.zip")
        with open(notzip, "w") as f:
            f.write("not a zip")
        res2 = ems.add_ems_layers_main_thread_phase(_result(notzip))
        self.assertIn("not a readable product zip", res2["products"][0]["error"])

    def test_restricted_and_no_data_pass_through_without_layers(self):
        from cartogen_ai.core.agent.tools import copernicus_ems_tools as ems
        self.assertTrue(ems.add_ems_layers_main_thread_phase({"success": True, "restricted": True, "message": "x"})["restricted"])
        self.assertTrue(ems.add_ems_layers_main_thread_phase({"success": True, "no_data": True, "message": "x"})["no_data"])
        self.assertEqual(len(QgsProject.instance().mapLayers()), 0)


if __name__ == "__main__":
    unittest.main()
