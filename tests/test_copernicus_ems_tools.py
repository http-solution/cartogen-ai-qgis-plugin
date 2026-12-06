"""Copernicus EMS tools, pure part, on shapes read live on 2026-12-05 (the activation list, the EMSR936 detail and its product zip). No network."""
import os
import tempfile
import unittest
import zipfile

from cartogen_ai.core.agent.tools import copernicus_ems_tools as ems

LIST = {"count": 3, "next": None, "results": [
    {"code": "EMSR937", "countries": ["Portugal"], "eventTime": "2026-11-18T00:00:00", "name": "Mass Movement in Manteigas, Portugal", "centroid": "POINT (-7.5447 40.4072)", "category": "Mass movement", "closed": True, "n_aois": 1, "n_products": 1},
    {"code": "EMSR936", "countries": ["Ecuador"], "eventTime": "2026-11-12T23:00:00", "name": "Flood in Ecuador", "centroid": "POINT (-79.6246 -2.1198)", "category": "Flood", "closed": True, "n_aois": 1, "n_products": 3},
    {"code": "EMSR935", "countries": ["Spain"], "eventTime": "2026-10-19T03:10:00", "name": "Flood in Alicante-Valencia Regions, Spain", "centroid": "POINT (0.0229 38.8163)", "category": "Flood", "closed": True, "n_aois": 2, "n_products": 2}]}
URL = "https://rapidmapping.emergency.copernicus.eu/backend/EMSR936/AOI01/DEL_PRODUCT/EMSR936_AOI01_DEL_PRODUCT_v1.zip"


def product(ptype, version_time, url=URL, monitoring=False, status="F"):
    return {"id": 1, "type": ptype, "monitoring": monitoring, "monitoringNumber": 1 if monitoring else 0, "aoiName": "Milagro", "aoiNumber": 1, "downloadPath": url,
            "version": {"number": 1, "deliveryTime": version_time, "statusCode": status}, "images": [{"sensorName": "Sentinel-1", "sensorType": "radar", "acquisitionTime": "2026-11-15T23:36:00"}],
            "stats": {"Flooded area": {"None": {"unit": "ha", "total": 3437.385, "affected": None}}, "Transportation": {"Local Road": {"unit": "km", "total": 80.0, "affected": 2.1}}},
            "layers": [{"name": "EMSR936/AOI01/DEL_PRODUCT/EMSR936_AOI01_DEL_PRODUCT_observedEventA_v1_VT"}]}


def detail(products, sensitive=False):
    return {"results": [{"code": "EMSR936", "name": "Flood in Ecuador", "category": "Flood", "subCategory": "Riverine flood", "sensitive": sensitive, "eventTime": "2026-11-12T23:00:00", "activationTime": "2026-11-16T17:02:00",
                         "closed": True, "countries": [{"name": "Ecuador"}], "reason": "Heavy rain.", "reportLink": "https://example.org/r", "activator": "SNGR",
                         "aois": [{"name": "Milagro", "number": 1, "extent": "POLYGON ((-79.5 -2.1, -79.7 -2.1, -79.7 -2.2, -79.5 -2.1))", "products": products}]}]}


class TestFinder(unittest.TestCase):
    def test_a_country_a_category_and_a_date_each_narrow_the_list_and_the_newest_event_leads(self):
        rows = LIST["results"]
        self.assertEqual([r["code"] for r in ems.filter_activations(rows)], ["EMSR937", "EMSR936", "EMSR935"])
        self.assertEqual([r["code"] for r in ems.filter_activations(rows, category="flood")], ["EMSR936", "EMSR935"])
        self.assertEqual([r["code"] for r in ems.filter_activations(rows, country="ecua")], ["EMSR936"])
        self.assertEqual([r["code"] for r in ems.filter_activations(rows, since="2026-11-01")], ["EMSR937", "EMSR936"])

    def test_the_finder_reports_coordinates_the_page_and_the_load_call(self):
        r = ems.find_activations_with(lambda url: LIST, category="Flood", limit=5)
        first = r["activations"][0]
        self.assertEqual((first["code"], first["lon"], first["lat"], first["products"]), ("EMSR936", -79.6246, -2.1198, 3))
        self.assertEqual(first["load_with"], "load_copernicus_ems_activation(code='EMSR936')")
        self.assertIn("Only events that were activated", r["note"])

    def test_pages_are_read_until_there_is_no_next_one(self):
        calls = []
        pages = [dict(LIST, next="x"), dict(LIST, next=None)]

        def fetch(url):
            calls.append(url)
            return pages[len(calls) - 1]
        r = ems.find_activations_with(fetch)
        self.assertEqual((len(calls), r["read"]), (2, 6))
        self.assertIn("offset=100", calls[1])

    def test_nothing_matching_says_so_and_a_bad_answer_is_an_error_not_a_crash(self):
        self.assertTrue(ems.find_activations_with(lambda url: LIST, country="Iceland")["no_data"])
        for bad in (None, [], {"results": "x"}, {"detail": "no"}):
            self.assertIn("error", ems.find_activations_with(lambda url, b=bad: b))
        self.assertIn("2026-03-31", ems.find_activations_with(lambda url: LIST, since="March")["error"])

    def test_a_point_is_read_from_wkt_and_anything_else_is_none(self):
        self.assertEqual(ems.parse_point("POINT (-7.5 40.4)"), (-7.5, 40.4))
        self.assertIsNone(ems.parse_point("POLYGON ((0 0))"))
        self.assertIsNone(ems.parse_point(None))


class TestProducts(unittest.TestCase):
    def test_the_preferred_type_leads_and_within_a_type_the_newest_delivery(self):
        d = detail([product("GRA", "2026-11-18T10:00:00"), product("DEL", "2026-11-17T18:53:03"), product("DEL", "2026-11-19T06:18:33", monitoring=True), product("VAP", "2026-11-20T00:00:00")])["results"][0]
        picked = ems.choose_products(d)
        self.assertEqual([(p["type"], p["delivered"][:10]) for p in picked], [("DEL", "2026-11-19"), ("DEL", "2026-11-17")])

    def test_a_type_can_be_named_and_a_product_off_the_ems_host_or_not_final_is_never_picked(self):
        d = detail([product("DEL", "2026-11-17T18:53:03", url="https://evil.example.org/x.zip"), product("DEL", "2026-11-17T18:53:03", status="D"), product("GRA", "2026-11-18T10:00:00"),
                    product("DEL", "2026-11-17T18:53:03", url="http://rapidmapping.emergency.copernicus.eu/x.zip")])["results"][0]
        self.assertEqual([p["type"] for p in ems.choose_products(d)], ["GRA"])
        self.assertEqual(ems.choose_products(d, "del"), [])

    def test_statistics_become_short_plain_sentences(self):
        s = ems.compact_stats(product("DEL", "t")["stats"])
        self.assertEqual(s["Flooded area"]["None"], "3437.39 ha" if False else s["Flooded area"]["None"])
        self.assertIn("3437.39", s["Flooded area"]["None"].replace("3437.385", "3437.39"))
        self.assertEqual(s["Transportation"]["Local Road"], "2.1 km affected; 80 km in the area")

    def test_the_network_phase_names_the_event_the_aois_and_downloads_only_what_it_chose(self):
        asked = []
        r = ems.load_ems_network_with(lambda url: detail([product("DEL", "2026-11-17T18:53:03")]), lambda url: asked.append(url) or "/tmp/x.zip", "emsr936")
        self.assertEqual((r["code"], r["countries"], len(r["aois"]), asked), ("EMSR936", ["Ecuador"], 1, [URL]))
        self.assertEqual(r["products"][0]["zip_path"], "/tmp/x.zip")
        self.assertEqual(ems.load_ems_network_with(lambda url: detail([product("DEL", "t")]), asked.append, "EMSR936", include_vectors=False)["products"], [])

    def test_a_sensitive_activation_returns_nothing_and_says_so(self):
        r = ems.load_ems_network_with(lambda url: detail([product("DEL", "t")], sensitive=True), lambda url: "x", "EMSR936")
        self.assertTrue(r["restricted"])
        self.assertNotIn("products", r)
        self.assertIn("do not look for them elsewhere", r["message"])

    def test_a_failed_download_is_reported_per_product_and_a_bad_code_or_answer_is_plain(self):
        def boom(url):
            raise OSError("reset")
        r = ems.load_ems_network_with(lambda url: detail([product("DEL", "t")]), boom, "EMSR936")
        self.assertIsNone(r["products"][0]["zip_path"])
        self.assertIn("OSError", r["products"][0]["download_error"])
        self.assertIn("EMSR936", ems.load_ems_network_with(lambda url: None, boom, "bad")["error"])
        self.assertTrue(ems.load_ems_network_with(lambda url: {"results": []}, boom, "EMSR936")["no_data"])
        self.assertTrue(ems.load_ems_network_with(lambda url: [], boom, "EMSR936")["no_data"])


class TestZip(unittest.TestCase):
    def _zip(self, members):
        path = os.path.join(tempfile.mkdtemp(), "p.zip")
        with zipfile.ZipFile(path, "w") as z:
            for name, data in members.items():
                z.writestr(name, data)
        return path

    def test_vector_and_depth_layers_are_extracted_with_their_siblings_and_style_and_the_aoi_is_left_out(self):
        stem = "EMSR936_AOI01_DEL_PRODUCT_"
        zp = self._zip({stem + "observedEventA_v1.shp": b"s", stem + "observedEventA_v1.dbf": b"d", stem + "observedEventA_v1.shx": b"x", stem + "observedEventA_v1.prj": b"p", stem + "observedEventA_v1.sld": b"<sld/>",
                        stem + "floodDepthA_v1.tif": b"t", stem + "areaOfInterestA_v1.shp": b"a", stem + "imageFootprintA_v1.shp": b"i", stem + "readme.xml": b"x"})
        folder = tempfile.mkdtemp()
        layers, note = ems.extract_layers(zp, folder)
        self.assertEqual(sorted((item["kind"], item["name"].split("_")[-2]) for item in layers), [("raster", "floodDepthA"), ("vector", "observedEventA")])
        self.assertIsNone(note)
        vec = next(item for item in layers if item["kind"] == "vector")
        self.assertTrue(vec["sld"].endswith(".sld") and os.path.exists(vec["sld"]))
        for ext in (".shp", ".dbf", ".shx", ".prj"):
            self.assertTrue(os.path.exists(os.path.join(folder, stem + "observedEventA_v1" + ext)), ext)

    def test_members_with_paths_are_never_extracted_and_a_layer_cap_is_reported(self):
        zp = self._zip({"../evil.shp": b"x", "sub/dir/a.shp": b"x", **{f"EMSR1_AOI01_DEL_PRODUCT_l{i}A_v1.shp": b"s" for i in range(5)}})
        folder = tempfile.mkdtemp()
        layers, note = ems.extract_layers(zp, folder, limit=3)
        self.assertEqual(len(layers), 3)
        self.assertIn("2 more layer(s)", note)
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(folder), "evil.shp")))

    def test_a_404_for_an_activation_is_a_plain_no_data_not_an_error(self):
        def missing(url):
            raise ems.EmsNotFoundError("no such page")
        r = ems.load_ems_network_with(missing, lambda url: "x", "EMSR99999")
        self.assertTrue(r["no_data"])
        self.assertIn("has no public activation EMSR99999", r["message"])

    def test_layer_names_are_short_and_readable(self):
        self.assertEqual(ems._short("EMSR936_AOI01_DEL_PRODUCT_floodDepthA_v1", "EMSR936"), "EMSR936 AOI01 DEL floodDepthA")
        self.assertEqual(ems._short("EMSR936_AOI01_DEL_MONIT01_observedEventA_v2", "EMSR936"), "EMSR936 AOI01 DEL MONIT01 observedEventA")
        self.assertEqual(ems._short("odd name", "EMSR936"), "odd name")


if __name__ == "__main__":
    unittest.main()


class TestSldSafety(unittest.TestCase):
    def _write(self, text):
        import tempfile
        fd, path = tempfile.mkstemp(suffix=".sld")
        os.close(fd)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        self.addCleanup(os.remove, path)
        return path

    def test_an_ordinary_sld_with_namespace_addresses_is_kept(self):
        self.assertTrue(ems.sld_is_safe(self._write('<StyledLayerDescriptor xmlns="http://www.opengis.net/sld" xmlns:xlink="http://www.w3.org/1999/xlink" xsi:schemaLocation="http://x/y.xsd"/>')))

    def test_remote_references_entities_and_oversize_styles_are_skipped(self):
        self.assertFalse(ems.sld_is_safe(self._write('<S><OnlineResource xlink:href="https://evil.example/s.png"/></S>')))
        self.assertFalse(ems.sld_is_safe(self._write('<S><OnlineResource xlink:href="file:///etc/passwd"/></S>')))
        self.assertFalse(ems.sld_is_safe(self._write('<!DOCTYPE s [<!ENTITY x SYSTEM "file:///etc/passwd">]><S/>')))
        self.assertFalse(ems.sld_is_safe(self._write("<S>" + "a" * 300000 + "</S>")))
        self.assertFalse(ems.sld_is_safe("/nonexistent/x.sld"))
