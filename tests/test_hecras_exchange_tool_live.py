"""export_hecras_geometry and compare_with_hecras_results in real QGIS (PLAN-075 item C5): a straight V-shaped valley, written as a GeoTIFF and run through the tools exactly as the agent calls them.

What this proves: the files are written where they are said to be, the import file holds the plugin's own sections at the right place on the ground, left to right, with stations counting up
stream, and the comparison reads a results file and reports the differences. What it does NOT prove, and no test here can: that HEC-RAS opens the file, or that HEC-RAS agrees with the solver. The
'HEC-RAS' table below is a stand-in built from the plugin's own results with a known offset, to exercise the arithmetic."""
import json
import os
import re
import tempfile
import unittest

try:
    from osgeo import gdal
    from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsPointXY, QgsProject, QgsRasterLayer
    LIVE = True
except ImportError:
    LIVE = False

from tests.test_hydraulic_profile_tool_live import CELL, N, ORIGIN, UTM36, tri_q


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


@unittest.skipUnless(LIVE, "requires real QGIS")
class TestHecRasExchangeLive(unittest.TestCase):
    def setUp(self):
        from tests.test_network_units_live import _boot
        why = _boot()
        if why:
            self.skipTest(why)
        QgsProject.instance().clear()
        self.addCleanup(QgsProject.instance().clear)
        self.dir = tempfile.mkdtemp(prefix="cartogen_hecras_")

    def _valley(self, name="valley", slope=0.002, rows=80, cols=61, geographic=False):
        import numpy as np
        r, c = np.indices((rows, cols))
        z = (rows - r) * CELL * slope + np.abs(c - cols // 2) * CELL / 10.0
        path = os.path.join(self.dir, f"{name}.tif")
        ds = gdal.GetDriverByName("GTiff").Create(path, cols, rows, 1, gdal.GDT_Float32)
        if geographic:
            to_ll = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:32636"), QgsCoordinateReferenceSystem("EPSG:4326"), QgsProject.instance())
            p0, p1 = to_ll.transform(QgsPointXY(*ORIGIN)), to_ll.transform(QgsPointXY(ORIGIN[0] + CELL, ORIGIN[1] - CELL))
            ds.SetGeoTransform((p0.x(), p1.x() - p0.x(), 0.0, p0.y(), 0.0, p1.y() - p0.y()))
            from osgeo import osr
            srs = osr.SpatialReference()
            srs.ImportFromEPSG(4326)
            srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
            ds.SetProjection(srs.ExportToWkt())
        else:
            ds.SetGeoTransform((ORIGIN[0], CELL, 0.0, ORIGIN[1], 0.0, -CELL))
            ds.SetProjection(UTM36)
        band = ds.GetRasterBand(1)
        band.SetNoDataValue(-9999.0)
        band.WriteArray(z.astype(np.float32))
        band.FlushCache()
        ds = None
        layer = QgsRasterLayer(path, name)
        self.assertTrue(layer.isValid())
        QgsProject.instance().addMapLayer(layer)
        return layer

    def _lonlat(self, row, col):
        p = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:32636"), QgsCoordinateReferenceSystem("EPSG:4326"), QgsProject.instance()).transform(
            QgsPointXY(ORIGIN[0] + (col + 0.5) * CELL, ORIGIN[1] - (row + 0.5) * CELL))
        return p.y(), p.x()

    def _export(self, **kw):
        from cartogen_ai.core.agent.tools.hecras_exchange_tool import export_hecras_geometry
        lat, lon = self._lonlat(72, 30)
        args = {"dem_layer": "valley", "discharge_m3s": tri_q(2.0, 0.002), "discharge_source": "test: the discharge of a 2 m normal depth", "outlet_lat": lat, "outlet_lon": lon,
                "output_folder": self.dir, "file_stem": "run", "river_name": "Wadi", "reach_name": "Main", "n_channel": N, "n_overbank": N, "half_width_m": 100.0, "channel_threshold_km2": 0.004, **kw}
        return export_hecras_geometry(**args)

    def test_the_import_file_holds_the_plugins_sections_on_the_ground_left_to_right_with_stations_rising_upstream(self):
        self._valley()
        out = self._export()
        self.assertTrue(out.get("success"), out)
        self.assertIn("NOT been confirmed", out["status"])
        text = _read(out["import_file"])
        self.assertIn("UNITS: METRIC", text)
        self.assertEqual(text.count("  CROSS-SECTION:"), out["sections"])
        stations = [float(v) for v in re.findall(r"STATION: ([0-9.]+)", text)]
        self.assertEqual(stations, sorted(stations, reverse=True))                 # upstream section first, highest station
        self.assertEqual(stations[-1], 0.0)
        block = text.split("CROSS-SECTION:")[2]
        cut = [tuple(float(v) for v in ln.split(",")) for ln in block.split("CUT LINE:")[1].split("SURFACE LINE:")[0].strip().splitlines()]
        surf = [tuple(float(v) for v in ln.split(",")) for ln in block.split("SURFACE LINE:")[1].split("END:")[0].strip().splitlines()]
        (xl, _yl), (xr, _yr) = cut
        # a valley running north-south with the outlet at the south: looking downstream (south) the left bank is EAST, so the cut line starts at the larger easting
        self.assertGreater(xl, xr)
        self.assertAlmostEqual(abs(xl - xr), 2 * 100.0, delta=2 * CELL)
        centre = surf[len(surf) // 2]
        self.assertAlmostEqual(centre[0], (xl + xr) / 2, delta=CELL)
        ds = gdal.Open(os.path.join(self.dir, "valley.tif"))
        gt = ds.GetGeoTransform()
        arr = ds.GetRasterBand(1).ReadAsArray()
        ds = None
        col, row = int((centre[0] - gt[0]) / gt[1]), int((centre[1] - gt[3]) / gt[5])
        self.assertAlmostEqual(centre[2], float(arr[row, col]), delta=0.02)       # the surface line carries the DEM's own elevation at its own position
        self.assertTrue(os.path.isfile(out["results_file"]))
        side = json.loads(_read(out["results_file"]))
        self.assertEqual(len(side["stations"]), out["sections"])
        self.assertEqual(side["discharge_source"], "test: the discharge of a 2 m normal depth")

    def test_a_dem_in_degrees_is_carried_to_the_utm_zone_of_the_outlet(self):
        self._valley(geographic=True)
        out = self._export()
        self.assertTrue(out.get("success"), out)
        self.assertEqual(out["coordinate_system"], "EPSG:32636")
        text = _read(out["import_file"])
        first = [float(v) for v in re.search(r"CUT LINE:\s*\n\s*([-0-9.]+), ([-0-9.]+)", text).groups()]
        self.assertGreater(first[0], 100000.0)                                     # planar easting in metres, not degrees

    def test_no_discharge_means_no_file(self):
        self._valley()
        out = self._export(discharge_m3s=0, discharge_source="")
        self.assertIn("error", out)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "run_RASImport.sdf")))

    def test_an_existing_file_is_not_replaced_without_confirmation(self):
        self._valley()
        _write(os.path.join(self.dir, "run_RASImport.sdf"), "someone else's file")
        out = self._export()
        self.assertEqual(out.get("status"), "PREVIEW_REQUIRED")
        self.assertEqual(_read(os.path.join(self.dir, "run_RASImport.sdf")), "someone else's file")

    def _stand_in_table(self, side, offset, q=None):
        """A stand-in for a HEC-RAS profile table: the plugin's own numbers plus a known offset. Not a HEC-RAS result."""
        lines = ["HEC-RAS Plan: stand-in", "Reach,River Sta,Profile,Q Total,Min Ch El,W.S. Elev,Crit W.S.,E.G. Elev,E.G. Slope,Vel Chnl,Flow Area,Top Width,Froude # Chl",
                 ",,,(m3/s),(m),(m),(m),(m),(m/m),(m/s),(m2),(m),"]
        lines.extend(f"Main,{r['station_km']:.6f},PF 1,{q if q is not None else side['discharge_m3s']:g},0,{r['wse'] + offset:.3f},0,0,0,{r['velocity']:.3f},0,0,{r['froude']:.3f}"
                     for r in side["stations"])
        path = os.path.join(self.dir, "stand_in.csv")
        _write(path, "\n".join(lines) + "\n")
        return path

    def test_the_comparison_reports_the_offset_and_judges_it_against_the_band(self):
        from cartogen_ai.core.agent.tools.hecras_exchange_tool import compare_with_hecras_results
        self._valley()
        out = self._export()
        side = json.loads(_read(out["results_file"]))
        near = compare_with_hecras_results(self._stand_in_table(side, 0.04), out["results_file"])
        self.assertTrue(near.get("success"), near)
        self.assertEqual(near["verdict"], "within band")
        self.assertAlmostEqual(near["statistics"]["max_abs_wse_m"], 0.04, places=3)
        self.assertAlmostEqual(near["statistics"]["bias_wse_m"], -0.04, places=3)        # plugin minus HEC-RAS: HEC-RAS is 4 cm higher
        self.assertIn("not validation", near["status"])
        far = compare_with_hecras_results(self._stand_in_table(side, 0.60), out["results_file"])
        self.assertEqual(far["verdict"], "outside band")
        self.assertFalse(far["band_changed_by_caller"])

    def test_a_different_discharge_or_a_foreign_file_is_refused(self):
        from cartogen_ai.core.agent.tools.hecras_exchange_tool import compare_with_hecras_results
        self._valley()
        out = self._export()
        side = json.loads(_read(out["results_file"]))
        wrong_q = compare_with_hecras_results(self._stand_in_table(side, 0.0, q=side["discharge_m3s"] * 2), out["results_file"])
        self.assertIn("not the same case", wrong_q["error"])
        bad = os.path.join(self.dir, "notes.txt")
        _write(bad, "hello")
        self.assertIn("error", compare_with_hecras_results(bad, out["results_file"]))
        self.assertIn("does not exist", compare_with_hecras_results(os.path.join(self.dir, "none.csv"), out["results_file"])["error"])
