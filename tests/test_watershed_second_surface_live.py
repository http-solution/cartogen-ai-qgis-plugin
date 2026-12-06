"""Live-QGIS/GDAL check of the second-surface file writer on synthetic terrarium tiles (no network), and of the main-thread phase's refusals. Skips itself without real qgis bindings."""
import os
import tempfile
import unittest

try:
    import numpy as np
    from osgeo import gdal
    from qgis.core import QgsFeature, QgsGeometry, QgsProject, QgsVectorLayer
    LIVE = True
except ImportError:
    LIVE = False


def _terrarium_png(elevation_m):
    """A 256 x 256 PNG whose terrarium-encoded elevation is the constant `elevation_m`."""
    value = elevation_m + 32768.0
    r, g, b = int(value // 256), int(value % 256), round((value - int(value)) * 256) % 256
    mem = gdal.GetDriverByName("MEM").Create("", 256, 256, 3, gdal.GDT_Byte)
    for band, v in zip((1, 2, 3), (r, g, b), strict=True):
        mem.GetRasterBand(band).WriteArray(np.full((256, 256), v, dtype=np.uint8))
    path = "/vsimem/synthetic_tile.png"
    gdal.GetDriverByName("PNG").CreateCopy(path, mem)
    f = gdal.VSIFOpenL(path, "rb")
    gdal.VSIFSeekL(f, 0, 2)
    size = gdal.VSIFTellL(f)
    gdal.VSIFSeekL(f, 0, 0)
    data = gdal.VSIFReadL(1, size, f)
    gdal.VSIFCloseL(f)
    gdal.Unlink(path)
    return data


@unittest.skipUnless(LIVE, "requires real QGIS and GDAL")
class TestSecondSurfaceLive(unittest.TestCase):
    def setUp(self):
        from tests.test_network_units_live import _boot
        why = _boot()
        if why:
            self.skipTest(why)
        QgsProject.instance().clear()
        self.addCleanup(QgsProject.instance().clear)

    def test_synthetic_tiles_become_a_geotiff_with_the_encoded_elevation(self):
        from cartogen_ai.core.agent.tools import watershed_second_surface as ss
        png = _terrarium_png(123.5)
        path = os.path.join(tempfile.mkdtemp(), "ss.tif")
        ss.write_terrarium_geotiff(45.0, -70.0, 6.0, path, fetch=lambda _url: png)
        ds = gdal.Open(path)
        arr = ds.GetRasterBand(1).ReadAsArray()
        self.assertEqual(ds.GetProjection().count("4326") > 0 or "WGS 84" in ds.GetProjection(), True)
        self.assertAlmostEqual(abs(ds.GetGeoTransform()[1]) * 3600.0, 1.0, places=3)          # 1 arc-second
        self.assertAlmostEqual(float(np.nanmean(arr)), 123.5, delta=0.1)
        self.assertGreater(arr.shape[0], 300)

    def test_a_missing_or_old_basin_layer_is_a_plain_message(self):
        from cartogen_ai.core.agent.tools import watershed_second_surface as ss
        self.assertIn("was not found", ss.check_watershed_second_surface("No such basin")["error"])
        layer = QgsVectorLayer("Polygon?crs=EPSG:4326&field=area_km2:double", "Old basin", "memory")
        feat = QgsFeature(layer.fields())
        feat.setGeometry(QgsGeometry.fromWkt("POLYGON((0 0,1 0,1 1,0 0))"))
        feat.setAttributes([10.0])
        layer.dataProvider().addFeatures([feat])
        QgsProject.instance().addMapLayer(layer)
        self.assertIn("run delineate_watershed again", ss.check_watershed_second_surface("Old basin")["error"])


if __name__ == "__main__":
    unittest.main()
