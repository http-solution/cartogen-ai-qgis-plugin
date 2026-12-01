"""PLAN-023 R4 on real GeoTIFFs in real QGIS: extract_stream_network, calculate_hand, flood_footprint_bathtub and calculate_cut_fill, read back with GDAL and compared with
the known answers of tests/test_terrain_hydrology.py. Written without a QGIS install: CI's first run is its first execution."""
import os
import tempfile
import unittest

try:
    from osgeo import gdal
    from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsPointXY, QgsProject, QgsRasterLayer, QgsVectorLayer
    LIVE = True
except ImportError:
    LIVE = False

UTM36 = ('PROJCS["WGS 84 / UTM zone 36N",GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563]],PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]],'
         'PROJECTION["Transverse_Mercator"],PARAMETER["latitude_of_origin",0],PARAMETER["central_meridian",33],PARAMETER["scale_factor",0.9996],'
         'PARAMETER["false_easting",500000],PARAMETER["false_northing",0],UNIT["metre",1]]')
ORIGIN = (776000.0, 3538000.0)


@unittest.skipUnless(LIVE, "requires real QGIS")
class TestTerrainFloodToolsLive(unittest.TestCase):
    def setUp(self):
        from tests.test_network_units_live import _boot
        why = _boot()
        if why:
            self.skipTest(why)
        QgsProject.instance().clear()
        self.addCleanup(QgsProject.instance().clear)
        self.dir = tempfile.mkdtemp(prefix="cartogen_terrain_")

    def _dem(self, name, array, cell=30.0, unit=None):
        import numpy as np
        path = os.path.join(self.dir, f"{name}.tif")
        rows, cols = array.shape
        ds = gdal.GetDriverByName("GTiff").Create(path, cols, rows, 1, gdal.GDT_Float32)
        ds.SetGeoTransform((ORIGIN[0], cell, 0.0, ORIGIN[1], 0.0, -cell))
        ds.SetProjection(UTM36)
        band = ds.GetRasterBand(1)
        band.SetNoDataValue(-9999.0)                       # BEFORE the data: GDAL leaves an all-zero block unwritten when no NoData is set yet, and reads it back as NoData (-9999)
        band.WriteArray(np.asarray(array, dtype=np.float32))
        if unit:
            band.SetUnitType(unit)
        band.FlushCache()
        ds = None
        layer = QgsRasterLayer(path, name)
        self.assertTrue(layer.isValid())
        QgsProject.instance().addMapLayer(layer)
        return layer

    @staticmethod
    def _values(layer):
        ds = gdal.Open(layer.source())
        return ds.GetRasterBand(1).ReadAsArray()

    @staticmethod
    def _valley():
        import numpy as np
        z = np.zeros((21, 21))
        for r in range(21):
            for c in range(21):
                z[r, c] = abs(c - 10) * 1.0 + (20 - r) * 0.01
        return z

    def test_the_stream_network_is_the_valley_floor_with_order_one(self):
        from cartogen_ai.core.agent.tools.terrain_flood_tools import extract_stream_network
        self._dem("valley", self._valley())
        out = extract_stream_network("valley", threshold_cells=15)
        self.assertTrue(out.get("success"), out)
        self.assertEqual(out["max_strahler_order"], 1)
        layer = QgsProject.instance().mapLayersByName("Stream network")[0]
        self.assertIsInstance(layer, QgsVectorLayer)
        self.assertGreaterEqual(layer.featureCount(), 1)
        xs = {round((pt.x() - ORIGIN[0]) / 30.0 - 0.5) for f in layer.getFeatures() for pt in f.geometry().asPolyline()}
        self.assertEqual(xs, {10})                                    # every vertex is in the channel column

    def test_hand_is_the_distance_from_the_channel_in_metres(self):
        from cartogen_ai.core.agent.tools.terrain_flood_tools import calculate_hand
        self._dem("valley", self._valley())
        out = calculate_hand("valley", threshold_cells=15)
        self.assertTrue(out.get("success"), out)
        hand = self._values(QgsProject.instance().mapLayersByName("HAND")[0])
        for d in (1, 2, 3):
            self.assertAlmostEqual(float(hand[15, 10 + d]), d, delta=0.1)
        self.assertAlmostEqual(float(hand[15, 10]), 0.0, delta=1e-4)

    def test_hand_and_cut_fill_arrive_styled_and_under_the_vector_layers(self):
        """The plugin-only run of the Wadi Musa case study (2026-12-01): HAND arrived as QGIS's grey stretch above every vector layer and hid them. A result raster must arrive in the
        style registry's colours and below the vectors, like the other raster results (output_style.send_under_vectors)."""
        import numpy as np
        from qgis.core import QgsSingleBandPseudoColorRenderer
        from cartogen_ai.core.agent.tools.terrain_flood_tools import calculate_cut_fill, calculate_hand
        from cartogen_ai.core.representation import style_profiles
        self._dem("valley", self._valley())
        points = QgsVectorLayer("Point?crs=EPSG:32636", "A vector layer", "memory")
        QgsProject.instance().addMapLayer(points)
        self.assertTrue(calculate_hand("valley", threshold_cells=15).get("success"))
        hand = QgsProject.instance().mapLayersByName("HAND")[0]
        self.assertIsInstance(hand.renderer(), QgsSingleBandPseudoColorRenderer)
        order = [layer.name() for layer in QgsProject.instance().layerTreeRoot().layerOrder()]
        self.assertGreater(order.index("HAND"), order.index("A vector layer"), order)
        colours = [item.color.name() for item in hand.renderer().shader().rasterShaderFunction().colorRampItemList()]
        self.assertEqual(colours, [c.lower() for c in reversed(style_profiles.colours("Blues"))])
        before, after = np.zeros((10, 10)), np.zeros((10, 10))
        after[:5, :] = 3.0
        self._dem("before", before)
        self._dem("after", after)
        self.assertTrue(calculate_cut_fill("before", "after").get("success"))
        cut_fill = QgsProject.instance().mapLayersByName("Cut and fill")[0]
        self.assertIsInstance(cut_fill.renderer(), QgsSingleBandPseudoColorRenderer)
        colours = [item.color.name() for item in cut_fill.renderer().shader().rasterShaderFunction().colorRampItemList()]
        self.assertEqual(colours, [c.lower() for c in style_profiles.colours("PuOr")])

    def _lonlat(self, row, col):
        crs = QgsCoordinateReferenceSystem("EPSG:32636")
        p = QgsCoordinateTransform(crs, QgsCoordinateReferenceSystem("EPSG:4326"), QgsProject.instance()).transform(
            QgsPointXY(ORIGIN[0] + (col + 0.5) * 30.0, ORIGIN[1] - (row + 0.5) * 30.0))
        return p.y(), p.x()

    def _bowl(self):
        import numpy as np
        z = np.full((9, 9), 5.0)
        z[3:6, 3:6] = 2.0
        z[4, 4] = 0.0
        z[0, 0] = 1.0                                                # a pit that the water cannot reach
        return z

    def test_a_flood_at_three_metres_fills_the_bowl_with_the_known_depths_and_leaves_the_pit(self):
        from cartogen_ai.core.agent.tools.terrain_flood_tools import flood_footprint_bathtub
        self._dem("bowl", self._bowl())
        lat, lon = self._lonlat(4, 4)
        out = flood_footprint_bathtub("bowl", 3.0, source_lat=lat, source_lon=lon)
        self.assertTrue(out.get("success"), out)
        self.assertEqual(out["flooded_cells"], 9)
        self.assertAlmostEqual(out["flooded_area_km2"], 9 * 900 / 1e6, places=6)
        self.assertEqual((out["excluded_pools"]["cells"], out["excluded_pools"]["components"]), (1, 1))
        self.assertIn("not a forecast", out["scenario"])
        depth = self._values(QgsProject.instance().mapLayersByName("Flood depth (scenario level 3 m)")[0])
        self.assertAlmostEqual(float(depth[4, 4]), 3.0, places=4)
        self.assertAlmostEqual(float(depth[3, 3]), 1.0, places=4)
        self.assertEqual(float(depth[0, 0]), -9999.0)                # the pit is NoData, not zero depth
        polygons = QgsProject.instance().mapLayersByName("Flood depth classes (scenario level 3 m)")[0]
        classes = {f["depth_class"]: f["label"] for f in polygons.getFeatures()}
        self.assertIn(4, classes)                                    # the centre is 3 m deep: Very high
        legend = [c.label() for c in polygons.renderer().categories()]
        self.assertTrue(all("scenario" in label for label in legend), legend)

    def test_no_source_means_no_flood_and_the_reply_says_what_to_give(self):
        from cartogen_ai.core.agent.tools.terrain_flood_tools import flood_footprint_bathtub
        self._dem("bowl", self._bowl())
        out = flood_footprint_bathtub("bowl", 3.0)
        self.assertIn("source_lat", out["error"])
        self.assertFalse(QgsProject.instance().mapLayersByName("Flood depth (scenario level 3 m)"))

    def test_a_source_above_the_level_floods_nothing_and_adds_no_layer(self):
        from cartogen_ai.core.agent.tools.terrain_flood_tools import flood_footprint_bathtub
        self._dem("bowl", self._bowl())
        lat, lon = self._lonlat(8, 8)
        out = flood_footprint_bathtub("bowl", 3.0, source_lat=lat, source_lon=lon)
        self.assertEqual(out["flooded_cells"], 0)
        self.assertFalse(QgsProject.instance().mapLayersByName("Flood depth (scenario level 3 m)"))

    def test_a_dem_in_feet_is_refused_by_name(self):
        from cartogen_ai.core.agent.tools.terrain_flood_tools import calculate_hand
        self._dem("feet", self._valley(), unit="ft")
        self.assertIn("metres", calculate_hand("feet")["error"])

    def test_a_constant_two_metre_rise_is_180000_m3_of_fill(self):
        import numpy as np
        from cartogen_ai.core.agent.tools.terrain_flood_tools import calculate_cut_fill
        self._dem("before", np.zeros((10, 10)))
        self._dem("after", np.full((10, 10), 2.0))
        out = calculate_cut_fill("before", "after")
        self.assertTrue(out.get("success"), out)
        self.assertAlmostEqual(out["fill_m3"], 180000.0, places=1)
        self.assertEqual(out["cut_m3"], 0.0)
        diff = self._values(QgsProject.instance().mapLayersByName("Cut and fill")[0])
        self.assertAlmostEqual(float(diff[3, 3]), 2.0, places=4)

    def test_cut_and_fill_inside_a_boundary_only_counts_the_cells_inside(self):
        import numpy as np
        from qgis.core import QgsFeature, QgsGeometry
        from cartogen_ai.core.agent.tools.terrain_flood_tools import calculate_cut_fill
        self._dem("before", np.zeros((10, 10)))
        self._dem("after", np.full((10, 10), 1.0))
        area = QgsVectorLayer("Polygon?crs=EPSG:32636&field=n:string", "site", "memory")
        f = QgsFeature(area.fields())
        f.setGeometry(QgsGeometry.fromWkt(f"POLYGON(({ORIGIN[0]} {ORIGIN[1]}, {ORIGIN[0] + 150} {ORIGIN[1]}, {ORIGIN[0] + 150} {ORIGIN[1] - 150}, {ORIGIN[0]} {ORIGIN[1] - 150}, {ORIGIN[0]} {ORIGIN[1]}))"))
        f.setAttributes(["a"])
        area.dataProvider().addFeatures([f])
        QgsProject.instance().addMapLayer(area)
        out = calculate_cut_fill("before", "after", boundary_layer="site")
        self.assertTrue(out.get("success"), out)
        self.assertEqual(out["cells_used"], 25)                       # 5 x 5 cells of 30 m inside the 150 m square
        self.assertAlmostEqual(out["fill_m3"], 25 * 900.0, places=1)

    def test_a_wall_hides_the_cells_behind_it_in_the_viewshed(self):
        import numpy as np
        from cartogen_ai.core.agent.tools.terrain_flood_tools import viewshed_analysis
        z = np.zeros((21, 21))
        z[:, 10] = 50.0                                              # a 50 m wall across the whole DEM
        self._dem("flat", z)
        try:
            import processing  # noqa: F401
        except ImportError:
            self.skipTest("the Processing plugin is not loaded here")
        lat, lon = self._lonlat(10, 2)
        out = viewshed_analysis("flat", lat, lon, observer_height_m=1.7, max_distance_m=900)
        if "error" in out and "Processing" in out["error"]:
            self.skipTest(out["error"])
        self.assertTrue(out.get("success"), out)
        seen = self._values(QgsProject.instance().mapLayersByName("Viewshed")[0]) == 255
        self.assertTrue(seen[10, 6])                                 # before the wall: visible
        self.assertFalse(seen[10, 14])                               # behind the wall: hidden
        self.assertGreater(out["visible_cells"], 0)
        self.assertIn("observer lies outside", viewshed_analysis("flat", 0.0, 0.0)["error"])

    def test_subbasins_are_one_polygon_per_reach_and_do_not_overlap(self):
        from cartogen_ai.core.agent.tools.terrain_flood_tools import delineate_subbasins, extract_stream_network
        self._dem("valley", self._valley())
        reaches = extract_stream_network("valley", threshold_cells=15)["reaches"]
        out = delineate_subbasins("valley", threshold_cells=15)
        self.assertTrue(out.get("success"), out)
        self.assertEqual(out["sub_basins"], reaches)
        layer = QgsProject.instance().mapLayersByName("Sub-basins")[0]
        total = sum(f.geometry().area() for f in layer.getFeatures())
        self.assertAlmostEqual(total / 1e6, out["total_area_km2"], places=4)
        feats = list(layer.getFeatures())
        for i, a in enumerate(feats):
            for b in feats[i + 1:]:
                self.assertLess(a.geometry().intersection(b.geometry()).area(), 1.0)          # no sub-basin overlaps another
        self.assertIn("surveyed", out["limits"])

    def test_the_cut_and_fill_look_is_symmetric_about_zero_and_changes_no_value(self):
        import numpy as np
        from cartogen_ai.core.agent.tools.terrain_flood_tools import apply_engineering_look, calculate_cut_fill
        before = np.zeros((10, 10))
        after = before.copy()
        after[:5, :] = 3.0
        after[5:, :] = -1.0
        self._dem("before", before)
        self._dem("after", after)
        calculate_cut_fill("before", "after")
        out = apply_engineering_look("Cut and fill", "cut_fill")
        self.assertTrue(out.get("success"), out)
        self.assertEqual(out["ramp_limit_m"], 3.0)
        shader = QgsProject.instance().mapLayersByName("Cut and fill")[0].renderer().shader().rasterShaderFunction()
        values = [item.value for item in shader.colorRampItemList()]
        self.assertEqual(values, [-3.0, -1.5, 0.0, 1.5, 3.0])
        self.assertIn("not found", apply_engineering_look("nope", "hand")["error"])

    def test_contours_with_index_every_mark_every_fifth_line_and_draw_it_heavier(self):
        import numpy as np
        from cartogen_ai.core.agent.tools.corridor_tools import generate_contours
        z = np.add.outer(np.arange(40, dtype=float) * 3.0, np.zeros(40))               # a plane rising 3 m per row: lines at every 10 m
        self._dem("ramp", z)
        out = generate_contours("ramp", interval=10, index_every=5)
        self.assertTrue(out.get("success"), out)
        self.assertGreater(out["index_contours"]["index_lines"], 0)
        layer = QgsProject.instance().mapLayersByName(out["layer_name"])[0]
        flags = {round(f["ELEV"]): f["INDEX"] for f in layer.getFeatures()}
        for elevation, flag in flags.items():
            self.assertEqual(flag, 1 if elevation % 50 == 0 else 0, (elevation, flag))
        labels = [r.label() for r in layer.renderer().rootRule().children()]
        self.assertEqual(labels, ["Index contour", "Contour"])
        self.assertIn("index_every", generate_contours("ramp", index_every=1)["error"])

    def test_an_engineering_sheet_prints_the_title_block_and_names_a_missing_datum(self):
        import numpy as np
        from cartogen_ai.core.agent.tools import layout_style as ls
        from cartogen_ai.core.agent.tools.layout_tools import create_print_layout
        self._dem("valley", self._valley())
        done = create_print_layout("Sheet 1", template="engineering_sheet", title_block={"project": "Site A", "units": "metres", "revision": "A", "drawn_by": "AE", "sheet": "1 of 1"})
        self.assertTrue(done.get("success"), done)
        self.assertEqual(done["template"], "engineering_sheet")
        self.assertIn("datum", done["sitrep_warning"])
        layout = QgsProject.instance().layoutManager().layoutByName(done["layout_name"])
        body = layout.itemById("BODY_TEXT").text()
        self.assertIn("PROJECT: Site A", body)
        self.assertIn("DATUM: not stated", body)
        self.assertIn(ls.ENGINEERING_NOTE, body)
        needed = ls.body_label_needed_mm(layout.itemById("BODY_TEXT"), body)
        self.assertLessEqual(needed, layout.itemById("BODY_TEXT").rect().height() + 0.01)
        full = create_print_layout("Sheet 2", template="engineering_sheet", title_block={"project": "Site A", "datum": "EGM96", "units": "metres", "revision": "A", "drawn_by": "AE", "sheet": "1 of 1"})
        self.assertNotIn("sitrep_warning", full)
        del np

    def test_a_dem_larger_than_the_limit_is_refused_with_the_number_to_clip_to(self):
        import numpy as np
        from cartogen_ai.core.agent.tools.terrain_flood_tools import extract_stream_network
        self._dem("big", np.zeros((700, 700)))
        self.assertIn("Clip it", extract_stream_network("big")["error"])


if __name__ == "__main__":
    unittest.main()
