"""Live GDAL check of fetch_national_stream_network's file handling on SYNTHETIC national files (a tiny Open Rivers-shaped GeoPackage and an NHN-shaped zip and index), no network: the window is cut,
reprojected to WGS84, the right work unit is chosen and a window with no line says so. Skips itself without GDAL."""
import os
import tempfile
import unittest
import zipfile

try:
    from osgeo import ogr, osr
    LIVE = True
except ImportError:
    LIVE = False


def _line_layer(path, driver, layer, epsg, lines, fid_field=False):
    ds = ogr.GetDriverByName(driver).CreateDataSource(path)
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(epsg)
    srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    lyr = ds.CreateLayer(layer, srs=srs, geom_type=ogr.wkbLineString)
    for wkt in lines:
        f = ogr.Feature(lyr.GetLayerDefn())
        f.SetGeometry(ogr.CreateGeometryFromWkt(wkt))
        lyr.CreateFeature(f)
    ds = None


@unittest.skipUnless(LIVE, "requires GDAL")
class TestNationalFilesLive(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cache = os.path.join(self.tmp, "cache")

    def _zip_gb(self):
        gpkg = os.path.join(self.tmp, "oprvrs_gb.gpkg")
        # British National Grid: two lines near Rickmansworth (about 505000 E, 194500 N) and one far away in Scotland
        _line_layer(gpkg, "GPKG", "watercourse_link", 27700, ["LINESTRING (505000 194000, 505400 194800)", "LINESTRING (505600 194000, 505700 195000)", "LINESTRING (300000 800000, 300500 800500)"])
        z = os.path.join(self.tmp, "gb.zip")
        with zipfile.ZipFile(z, "w") as zf:
            zf.write(gpkg, "Data/oprvrs_gb.gpkg")
        return z

    def test_a_great_britain_window_keeps_only_the_lines_near_the_point_in_wgs84(self):
        from cartogen_ai.core.agent.tools import national_stream_tools as ns
        z = self._zip_gb()
        calls = []

        def download(url):
            calls.append(url)
            dest = os.path.join(self.tmp, f"dl{len(calls)}.zip")
            with open(z, "rb") as s, open(dest, "wb") as d:
                d.write(s.read())
            return dest
        out = ns.lines_with(download, 51.642, -0.461, 5, self.cache)
        self.assertTrue(out.get("success"), out)
        self.assertEqual((out["country"], out["line_count"]), ("GB", 2))
        self.assertIn("Open Government Licence", out["licence"])
        ds = ogr.Open(out["path"])
        ext = ds.GetLayerByName("streams").GetExtent()
        self.assertTrue(-0.6 < ext[0] < -0.3 and 51.5 < ext[2] < 51.8, ext)         # reprojected to degrees
        ns.lines_with(download, 51.642, -0.461, 5, self.cache)
        self.assertEqual(len(calls), 1)         # the national file is downloaded once and kept

    def test_a_great_britain_window_with_no_line_says_so(self):
        from cartogen_ai.core.agent.tools import national_stream_tools as ns
        z = self._zip_gb()
        out = ns.lines_with(lambda _u: z, 52.5, -2.0, 3, self.cache)          # the Midlands: nothing in the synthetic file
        self.assertTrue(out.get("no_data"), out)

    def test_a_canadian_window_picks_the_work_unit_from_the_index_and_reads_its_flow_lines(self):
        from cartogen_ai.core.agent.tools import national_stream_tools as ns
        kml = os.path.join(self.tmp, "index.kml")
        with open(kml, "w", encoding="utf-8") as f:
            f.write('<?xml version="1.0"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><name>02pc000</name><Polygon><outerBoundaryIs><LinearRing><coordinates>'
                    '-72,46.5 -71.4,46.5 -71.4,47 -72,47 -72,46.5</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>'
                    '<Placemark><name>02pb000</name><Polygon><outerBoundaryIs><LinearRing><coordinates>-73,46.5 -72.5,46.5 -72.5,47 -73,47 -73,46.5</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>'
                    '</Document></kml>')
        kmz = os.path.join(self.tmp, "index.kmz")
        with zipfile.ZipFile(kmz, "w") as zf:
            zf.write(kml, "index.kml")
        shp_dir = os.path.join(self.tmp, "shp")
        os.makedirs(shp_dir)
        shp = os.path.join(shp_dir, "NHN_02PC000_3_0_HN_NLFLOW_1.shp")
        _line_layer(shp, "ESRI Shapefile", "NHN_02PC000_3_0_HN_NLFLOW_1", 4269, ["LINESTRING (-71.70 46.69, -71.66 46.72)", "LINESTRING (-71.75 46.70, -71.72 46.71)"])
        unit_zip = os.path.join(self.tmp, "unit.zip")
        with zipfile.ZipFile(unit_zip, "w") as zf:
            for name in os.listdir(shp_dir):
                zf.write(os.path.join(shp_dir, name), name)
        asked = []

        def download(url):
            asked.append(url)
            return kmz if url.endswith(".kmz") else unit_zip
        out = ns.lines_with(download, 46.695, -71.689, 8, self.cache)
        self.assertTrue(out.get("success"), out)
        self.assertEqual((out["country"], out["line_count"]), ("CA", 2))
        self.assertIn("02pc000", out["source"])
        self.assertEqual([u.rsplit("/", 1)[-1] for u in asked if u.endswith(".zip")], ["nhn_rhn_02pc000_shp_en.zip"])          # the neighbouring unit 02pb000 was not downloaded


@unittest.skipUnless(LIVE, "requires GDAL")
class TestDownloadRecovery(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.good = os.path.join(self.tmp, "good.zip")
        with zipfile.ZipFile(self.good, "w") as zf:
            zf.writestr("a.txt", "x" * 1000)
        with open(self.good, "rb") as f:
            self.good_bytes = f.read()

    def _write(self, name, data):
        path = os.path.join(self.tmp, name)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def test_a_truncated_cached_zip_is_deleted_and_fetched_again(self):
        from cartogen_ai.core.agent.tools import national_stream_tools as ns
        cache = os.path.join(self.tmp, "cache")
        os.makedirs(cache)
        self._write(os.path.join("cache", "x.zip"), self.good_bytes[:60])          # a download that was cut short, cached as it was
        calls = []

        def fetch(_url):
            calls.append(1)
            return self._write(f"copy{len(calls)}.zip", self.good_bytes)
        path = ns._cached(fetch, "https://example/x.zip", cache, "x.zip", pause=0)
        self.assertTrue(ns._zip_ok(path))
        self.assertEqual(len(calls), 1)

    def test_a_download_that_keeps_failing_is_a_plain_error_after_the_retries(self):
        from cartogen_ai.core.agent.tools import national_stream_tools as ns

        def boom(_url):
            raise ConnectionError("reset")
        with self.assertRaises(ns.StreamDataError):
            ns._cached(boom, "https://example/y.zip", os.path.join(self.tmp, "c2"), "y.zip", tries=2, pause=0)

    def test_a_download_that_is_cut_short_every_time_is_never_kept(self):
        from cartogen_ai.core.agent.tools import national_stream_tools as ns
        n = []

        def cut(_url):
            n.append(1)
            return self._write(f"cut{len(n)}.zip", self.good_bytes[:40])
        cache = os.path.join(self.tmp, "c3")
        with self.assertRaises(ns.StreamDataError):
            ns._cached(cut, "https://example/z.zip", cache, "z.zip", tries=2, pause=0)
        self.assertFalse(os.path.exists(os.path.join(cache, "z.zip")))


if __name__ == "__main__":
    unittest.main()
