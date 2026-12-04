"""load_hdx_resource: choosing the file, the HDX-host rule, the refusals, and the whole network phase over real HTTP against a local stand-in for HDX."""
import json
import threading
import unittest
from typing import ClassVar
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

from cartogen_ai.core.agent import source_record
from cartogen_ai.core.agent.tools import hdx_resource_tool as hr

HOSTED = "https://data.humdata.org/dataset/x/resource/r1/download/a.geojson"


def res(rid, name, fmt, url=HOSTED, size=1000):
    return {"id": rid, "name": name, "format": fmt, "url": url, "size": size, "last_modified": "2026-01-01"}


class TestChoosing(unittest.TestCase):
    def test_the_best_openable_format_is_chosen_when_none_is_named(self):
        rows = [res("a", "table.csv", "CSV"), res("b", "layer.geojson", "GeoJSON"), res("c", "doc.pdf", "PDF"), res("d", "layer.gpkg", "Geopackage")]
        chosen, others, problem = hr.choose_resource(rows)
        self.assertIsNone(problem)
        self.assertEqual(chosen["id"], "b")
        self.assertEqual([o["id"] for o in others], ["d", "a"])          # the PDF is not offered at all

    def test_a_resource_is_found_by_id_or_by_part_of_its_name(self):
        rows = [res("a", "Admin 1 boundaries.geojson", "GeoJSON"), res("b", "Admin 2 boundaries.geojson", "GeoJSON")]
        self.assertEqual(hr.choose_resource(rows, "b")[0]["id"], "b")
        self.assertEqual(hr.choose_resource(rows, "admin 2")[0]["id"], "b")

    def test_an_ambiguous_or_unknown_name_is_refused_and_the_choices_are_listed(self):
        rows = [res("a", "Admin 1.geojson", "GeoJSON"), res("b", "Admin 2.geojson", "GeoJSON")]
        self.assertIn("matches 2 resources", hr.choose_resource(rows, "admin")[2])
        self.assertIn("Choose one of", hr.choose_resource(rows, "nothing")[2])

    def test_a_dataset_with_nothing_openable_says_what_it_does_have(self):
        chosen, _o, problem = hr.choose_resource([res("a", "report.pdf", "PDF"), res("b", "x.docx", "DOCX")])
        self.assertIsNone(chosen)
        self.assertIn("pdf", problem)

    def test_the_format_falls_back_to_the_file_extension(self):
        self.assertEqual(hr.resource_format({"format": "", "url": "https://data.humdata.org/a/b.GEOJSON"}), "geojson")

    def test_only_a_file_hosted_by_hdx_counts_as_hosted(self):
        self.assertTrue(hr.hdx_hosted({"url": HOSTED}))
        self.assertFalse(hr.hdx_hosted({"url": "https://example.org/data.geojson"}))
        self.assertFalse(hr.hdx_hosted({"url": "http://data.humdata.org/a.geojson"}))                 # not https
        self.assertFalse(hr.hdx_hosted({"url": "https://data.humdata.org.evil.example/a.geojson"}))   # a look-alike host
        self.assertFalse(hr.hdx_hosted({"url": "https://evil.example/https://data.humdata.org/a"}))

    def test_the_reply_never_carries_a_file_url(self):
        self.assertNotIn("url", hr._public(hr.loadable_resources([res("a", "a.geojson", "GeoJSON")])[0]))

    def test_dataset_facts_carry_the_licence_reading_and_cap_the_caveats(self):
        facts = hr.dataset_facts({"title": "T", "name": "t", "license_title": "Creative Commons Attribution International", "caveats": "x" * 900, "archived": True,
                                  "organization": {"title": "OCHA"}})
        self.assertEqual(facts["organization"], "OCHA")
        self.assertTrue(facts["licence_reading"])
        self.assertLessEqual(len(facts["caveats"]), 604)
        self.assertTrue(facts["archived"])
        self.assertEqual(facts["page_url"], "https://data.humdata.org/dataset/t")


class _Hdx(BaseHTTPRequestHandler):
    package: ClassVar[dict] = {}

    def do_GET(self):
        body = json.dumps(self.package).encode()
        self.send_response(200 if self.package else 404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class TestNetworkPhase(unittest.TestCase):
    def _run(self, package, **kwargs):
        _Hdx.package = package
        server = HTTPServer(("127.0.0.1", 0), _Hdx)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        base = f"http://127.0.0.1:{server.server_port}/package_show?id="
        with patch.object(hr, "HDX_API", base):
            return hr.load_hdx_resource_network_phase("some-dataset", **kwargs)

    def _pkg(self, resources, **extra):
        return {"success": True, "result": {"name": "some-dataset", "title": "Some", "license_title": "Creative Commons Attribution International", "resources": resources, **extra}}

    def test_a_link_to_another_site_is_refused_and_not_fetched(self):
        out = self._run(self._pkg([res("a", "ext.geojson", "GeoJSON", url="https://example.org/ext.geojson")]))
        self.assertIn("link to another website", out["error"])
        self.assertEqual(out["dataset"]["title"], "Some")

    def test_a_dataset_available_only_on_request_is_refused(self):
        out = self._run(self._pkg([res("a", "a.geojson", "GeoJSON")], is_requestdata_type=True))
        self.assertIn("by request only", out["error"])

    def test_an_unknown_dataset_says_how_to_find_the_name(self):
        out = self._run({})
        self.assertIn("search_hdx_datasets", out["error"])

    def test_a_dataset_with_no_openable_file_returns_the_dataset_facts_and_an_error(self):
        out = self._run(self._pkg([res("a", "r.pdf", "PDF")]))
        self.assertIn("no file this tool can open", out["error"])

    def test_a_hosted_file_is_downloaded_and_the_reply_has_no_file_url(self):
        with patch.object(hr, "_prefetch_url_to_temp", return_value=("/tmp/x.geojson", True)) as dl, \
                patch.object(hr.ht, "check_download_size", return_value=None), patch.object(hr.ht, "_is_safe_url", return_value=None):
            out = self._run(self._pkg([res("a", "a.geojson", "GeoJSON"), res("b", "b.csv", "CSV")]))
        self.assertTrue(out["success"], out)
        dl.assert_called_once_with(HOSTED)
        self.assertEqual(out["resource"]["id"], "a")
        self.assertEqual([o["id"] for o in out["other_resources"]], ["b"])
        self.assertNotIn("url", out["resource"])

    def test_a_file_that_hdx_lists_as_large_returns_the_apply_card_without_a_head_request(self):
        with patch.object(hr, "_prefetch_url_to_temp") as dl, patch.object(hr.ht, "_ask_threshold_bytes", return_value=50_000_000), \
                patch.object(hr.ht, "check_download_size") as probe, patch.object(hr.ht, "_is_safe_url", return_value=None):
            out = self._run(self._pkg([res("a", "a.geojson", "GeoJSON", size=200_000_000)]))
        self.assertEqual(out["status"], "PREVIEW_REQUIRED")
        self.assertEqual(out["size_mb"], 200.0)
        dl.assert_not_called()
        probe.assert_not_called()                                   # HDX refuses HEAD; its own listed size is what decides

    def test_a_small_listed_size_downloads_and_an_unlisted_size_falls_back_to_the_probe(self):
        with patch.object(hr, "_prefetch_url_to_temp", return_value=("/tmp/x", True)), patch.object(hr.ht, "_ask_threshold_bytes", return_value=50_000_000), \
                patch.object(hr.ht, "_is_safe_url", return_value=None), patch.object(hr.ht, "check_download_size", return_value=None) as probe:
            small = self._run(self._pkg([res("a", "a.geojson", "GeoJSON", size=1000)]))
            unknown = self._run(self._pkg([res("a", "a.geojson", "GeoJSON", size=None)]))
        self.assertTrue(small["success"] and unknown["success"])
        probe.assert_called_once()                                  # only the unknown-size file used the Content-Length probe

    def test_a_bad_dataset_name_is_refused_before_any_request(self):
        for bad in ("", "Some Title With Spaces", "https://data.humdata.org/dataset/x", "../etc"):
            self.assertIn("HDX dataset name", hr.load_hdx_resource_network_phase(bad)["error"])


class TestMainPhaseAndRecord(unittest.TestCase):
    def test_the_dataset_licence_and_publisher_replace_the_generic_source_text(self):
        result = {"success": True, "source_record_override": {"name": "HDX dataset: Some (OCHA)", "url": "https://data.humdata.org/dataset/some", "licence": "CC BY-IGO", "attribution": "OCHA"}}
        record = source_record.build("load_hdx_resource", {"dataset": "some"}, result)
        self.assertEqual((record["name"], record["licence"], record["attribution"]), ("HDX dataset: Some (OCHA)", "CC BY-IGO", "OCHA"))
        self.assertIs(record["licence_checked"], False)

    def test_without_an_override_the_generic_text_says_the_licence_differs_per_dataset(self):
        record = source_record.build("load_hdx_resource", {}, {"success": True})
        self.assertIn("differs per dataset", record["licence"])

    def test_the_main_phase_adds_the_source_facts_to_the_loader_result(self):
        fetch = {"success": True, "local_path": "/tmp/a.geojson", "source_url": HOSTED, "resource": {"id": "a", "name": "a.geojson", "format": "GEOJSON"},
                 "other_resources": [], "dataset": hr.dataset_facts({"title": "Some", "name": "some", "license_title": "Creative Commons Attribution International", "archived": True})}
        with patch.object(hr, "add_layer_from_path", return_value={"success": True, "layer_name": "a"}) as loader:
            out = hr.add_hdx_resource_layer_main_thread_phase(fetch, None)
        self.assertEqual(loader.call_args.args[:3], ("/tmp/a.geojson", "a", HOSTED))
        self.assertTrue(out["licence_note"])
        self.assertIn("archived", out["archived_note"])
        self.assertEqual(out["source_record_override"]["licence"], "Creative Commons Attribution International")

    def test_an_error_or_an_apply_card_passes_through_unchanged(self):
        for value in ({"error": "x"}, {"status": "PREVIEW_REQUIRED"}):
            self.assertEqual(hr.add_hdx_resource_layer_main_thread_phase(value, None), value)


class TestRegistration(unittest.TestCase):
    def test_the_tool_is_registered_and_the_model_cannot_send_confirmed(self):
        from cartogen_ai.core.agent.prompts import TOOLS_SCHEMA
        spec = next(t for t in TOOLS_SCHEMA if t["function"]["name"] == "load_hdx_resource")
        self.assertEqual(set(spec["function"]["parameters"]["properties"]), {"dataset", "resource", "layer_name"})

    def test_it_is_a_two_phase_tool_so_the_download_stays_off_the_gui_thread(self):
        from cartogen_ai.core.agent.agent_orchestrator import TWO_PHASE_TOOLS
        self.assertIn("load_hdx_resource", TWO_PHASE_TOOLS)


if __name__ == "__main__":
    unittest.main()
