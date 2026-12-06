"""Live-QGIS check of the class counting of fetch_worldcover on a synthetic classified raster written with GDAL (no network): shares over the whole window and inside a polygon layer. Needs real qgis
bindings; skips itself without them (the qgis-live-tests job runs it)."""
import os
import tempfile
import unittest

try:
    from qgis.core import QgsFeature, QgsGeometry, QgsProject, QgsVectorLayer
    LIVE = True
except ImportError:
    LIVE = False


def _write_classified(path):
    """100 x 100 cells of 0.001 degrees: the left 60 columns are class 10 (tree cover), the right 40 class 40 (cropland)."""
    import numpy as np
    from osgeo import gdal, osr
    arr = np.full((100, 100), 40, dtype=np.uint8)
    arr[:, :60] = 10
    ds = gdal.GetDriverByName("GTiff").Create(path, 100, 100, 1, gdal.GDT_Byte)
    ds.SetGeoTransform((-75.85, 0.001, 0, 40.00, 0, -0.001))
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(4326)
    ds.SetProjection(srs.ExportToWkt())
    ds.GetRasterBand(1).WriteArray(arr)
    ds = None


@unittest.skipUnless(LIVE, "requires real QGIS")
class TestWorldCoverCountingLive(unittest.TestCase):
    def setUp(self):
        from tests.test_network_units_live import _boot
        why = _boot()
        if why:
            self.skipTest(why)
        QgsProject.instance().clear()
        self.addCleanup(QgsProject.instance().clear)
        self.path = os.path.join(tempfile.mkdtemp(), "wc.tif")
        _write_classified(self.path)

    def _polygon(self, name, wkt):
        layer = QgsVectorLayer("Polygon?crs=EPSG:4326&field=id:int", name, "memory")
        f = QgsFeature(layer.fields())
        f.setGeometry(QgsGeometry.fromWkt(wkt))
        f.setAttributes([1])
        layer.dataProvider().addFeatures([f])
        QgsProject.instance().addMapLayer(layer)

    def test_class_shares_are_counted_inside_a_polygon_layer_and_over_the_whole_window(self):
        from cartogen_ai.core.agent.tools import land_soil_data_tools as ls
        whole, cell_km2, note, covered = ls._count_classes(self.path, None)
        self.assertEqual((whole, note, covered), ({10: 6000, 40: 4000}, None, None))
        shares = ls.class_shares(whole, cell_km2)
        self.assertEqual((shares[0]["name"], shares[0]["percent"]), ("Tree cover", 60.0))
        self.assertAlmostEqual(cell_km2, 0.001 * 111.32 * 0.001 * 111.32 * 0.7660, delta=0.00002)       # cos(40 deg) of a 0.001 degree cell
        # a basin over columns 40 to 79 (-75.81 to -75.77): 20 columns of class 10 and 20 of class 40, every row
        self._polygon("Basin", "POLYGON((-75.81 39.90, -75.77 39.90, -75.77 40.00, -75.81 40.00, -75.81 39.90))")
        inside, _, note, covered = ls._count_classes(self.path, "Basin")
        self.assertEqual(inside, {10: 2000, 40: 2000})
        self.assertAlmostEqual(covered, 100.0, delta=2.0)               # the polygon lies wholly inside the raster
        self.assertIn("inside the polygons of 'Basin'", note)

    def test_a_polygon_with_very_many_vertices_counts_the_same_as_a_plain_one(self):
        # audit 2026-12-05: the count ran on the GUI thread and grew with the vertex count; vertices closer than half a cell are dropped first
        import math
        from cartogen_ai.core.agent.tools import land_soil_data_tools as ls
        pts = [f"{-75.79 + 0.015 * math.cos(2 * math.pi * k / 60000):.7f} {39.95 + 0.04 * math.sin(2 * math.pi * k / 60000):.7f}" for k in range(60000)]
        self._polygon("Round", "POLYGON((" + ", ".join(pts + pts[:1]) + "))")
        counts, _cell, _note, covered = ls._count_classes(self.path, "Round")
        expected_cells = math.pi * 0.015 * 0.04 / (0.001 * 0.001)            # ellipse area in cells
        self.assertAlmostEqual(sum(counts.values()), expected_cells, delta=0.03 * expected_cells)
        self.assertAlmostEqual(covered, 100.0, delta=4.0)

    def test_a_polygon_larger_than_the_raster_reports_how_little_of_it_was_counted(self):
        # live Pennsylvania 2026-12-05: a 143 km2 basin counted through a 12 km window gave classes adding up to 104 km2 and said nothing
        from cartogen_ai.core.agent.tools import land_soil_data_tools as ls
        self._polygon("Big", "POLYGON((-75.85 39.90, -75.65 39.90, -75.65 40.00, -75.85 40.00, -75.85 39.90))")       # twice as wide as the raster
        _counts, _cell, _note, covered = ls._count_classes(self.path, "Big")
        self.assertAlmostEqual(covered, 50.0, delta=3.0)

    def test_the_window_for_a_mask_is_the_polygons_own_extent_with_a_margin(self):
        from cartogen_ai.core.agent.tools import land_soil_data_tools as ls
        self._polygon("Basin", "POLYGON((-75.81 39.90, -75.77 39.90, -75.77 40.00, -75.81 40.00, -75.81 39.90))")
        box, err = ls._mask_box("Basin")
        self.assertIsNone(err)
        self.assertLess(box[0], -75.81)
        self.assertGreater(box[2], -75.77)
        self.assertIn("not found", ls._mask_box("Nope")[1])

    def test_a_missing_or_empty_mask_layer_is_a_plain_message_not_a_wrong_count(self):
        from cartogen_ai.core.agent.tools import land_soil_data_tools as ls
        counts, _, message, _covered = ls._count_classes(self.path, "Nope")
        self.assertIsNone(counts)
        self.assertIn("was not found", message)
        QgsProject.instance().addMapLayer(QgsVectorLayer("Polygon?crs=EPSG:4326&field=id:int", "Empty", "memory"))
        counts, _, message, _covered = ls._count_classes(self.path, "Empty")
        self.assertIsNone(counts)
        self.assertIn("no polygon", message)


if __name__ == "__main__":
    unittest.main()
