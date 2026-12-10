"""Regression tests for the code audit of 2026-12-10 (docs/AUDIT_2026-12-10.md), PLAN-079.

AUD-25 (BUG-2026-12-10-3): two hand-written schemas advertised `confirmed`, so the dispatcher kept a model-sent confirmed=True.
AUD-27 (BUG-2026-12-10-5): the script validator accepted QGIS's own network, file-writing, settings and credential classes.
AUD-28 (BUG-2026-12-10-6): find_broken_layers returned raw layer sources (passwords, protected-layer paths) to the model and MCP clients.
Each test below fails on main at 1781c43."""
import unittest
from unittest.mock import patch

import cartogen_ai.core.agent.tools  # noqa: F401 -- registers every tool
from cartogen_ai.core.agent.tools import data_source_tools as dst
from cartogen_ai.core.agent.tools import system_tools as st
from cartogen_ai.core.agent.tools import transaction_tools as tt
from cartogen_ai.core.agent.tools.registry import TOOLS_SCHEMA, UNADVERTISED_ARGUMENTS


class TestNoSchemaAdvertisesConfirmed(unittest.TestCase):
    def test_no_tool_schema_offers_an_unadvertised_argument(self):
        offenders = []
        for item in TOOLS_SCHEMA:
            fn = item.get("function", {})
            props = (fn.get("parameters") or {}).get("properties", {})
            offenders += [(fn.get("name"), p) for p in props if p in UNADVERTISED_ARGUMENTS]
        self.assertEqual(offenders, [], "a schema that lists `confirmed` lets the model approve its own call")


class _Log:
    def __init__(self):
        self.undone = []

    def last_undoable(self):
        return {"name": "buffer_analysis", "index": 0, "undo": {"kind": "remove_layers", "layer_ids": ["L1"]}}

    def mark_undone(self, index):
        self.undone.append(index)


class _Project:
    def __init__(self):
        self.removed = []

    def mapLayer(self, layer_id):
        return object()

    def removeMapLayer(self, layer_id):
        self.removed.append(layer_id)


class TestModelCannotSelfApproveUndo(unittest.TestCase):
    def _run(self, arguments, user_confirmed):
        from cartogen_ai.core.agent.agent_orchestrator import CartogenAi
        log, project = _Log(), _Project()
        saved = tt._BOUND["log"]
        agent = CartogenAi()                         # binds its own transaction log, so the stand-in goes in after it
        try:
            tt._BOUND["log"] = log
            with patch.object(tt, "QGIS_AVAILABLE", True), \
                 patch.object(tt, "QgsProject", type("QP", (), {"instance": staticmethod(lambda: project)}), create=True):
                result = agent._real_execute_tool("undo_last_operation", arguments, user_confirmed=user_confirmed)
        finally:
            tt._BOUND["log"] = saved
        return result, log, project

    def test_a_model_sent_confirmed_still_gets_the_card(self):
        result, log, project = self._run({"confirmed": True}, user_confirmed=False)
        self.assertEqual(result.get("status"), "PREVIEW_REQUIRED")
        self.assertEqual((log.undone, project.removed), ([], []))

    def test_the_persons_confirm_still_runs_the_undo(self):
        result, log, project = self._run({}, user_confirmed=True)
        self.assertTrue(result.get("success"))
        self.assertEqual((log.undone, project.removed), ([0], ["L1"]))


class TestScriptValidatorBlocksQgisCapabilityClasses(unittest.TestCase):
    NAMES = ("QgsBlockingNetworkRequest", "QgsNetworkAccessManager", "QgsFileDownloader", "QgsVectorFileWriter", "QgsRasterFileWriter",
             "QgsZipUtils", "QgsFileUtils", "QgsSettings", "QgsAuthManager", "QgsPythonRunner", "QgsNetworkContentFetcher")

    def test_each_name_is_refused_as_an_import(self):
        for name in self.NAMES:
            with self.subTest(name=name):
                self.assertTrue(st._validate_script_safety(f"from qgis.core import {name}\ndef run():\n    return 1\n"))

    def test_each_name_is_refused_as_an_attribute(self):
        for name in self.NAMES:
            with self.subTest(name=name):
                self.assertTrue(st._validate_script_safety(f"import qgis.core as c\ndef run():\n    return c.{name}\n"))

    def test_an_ordinary_layer_script_still_passes(self):
        script = ("def run():\n    layer = QgsProject.instance().mapLayersByName('roads')[0]\n"
                  "    return sum(1 for f in layer.getFeatures() if f.geometry().length() > 10)\n")
        self.assertIsNone(st._validate_script_safety(script))


class TestRedactSource(unittest.TestCase):
    def test_a_quoted_database_password_with_a_space_is_masked_whole(self):
        out = dst.redact_source("dbname='gis' host=db user='u' password='S3cret Pass!' sslmode=disable table=\"p\".\"x\"")
        self.assertNotIn("S3cret", out)
        self.assertNotIn("Pass!", out)
        self.assertIn("host=db", out)
        self.assertIn('table="p"."x"', out)

    def test_a_wms_password_is_masked_and_the_url_kept(self):
        out = dst.redact_source("contextualWMSLegend=0&password=hunter2&url=https://x.org/wms&username=bob")
        self.assertNotIn("hunter2", out)
        self.assertIn("url=https://x.org/wms", out)

    def test_url_userinfo_and_keys_are_masked(self):
        out = dst.redact_source("https://bob:pw123@x.org/wfs?typename=a&apikey=zzz9")
        self.assertNotIn("pw123", out)
        self.assertNotIn("zzz9", out)

    def test_a_file_path_is_unchanged(self):
        self.assertEqual(dst.redact_source("/data/a.gpkg|layername=roads"), "/data/a.gpkg|layername=roads")


class _Layer:
    def __init__(self, name, source, valid=False):
        self._name, self._source, self._valid = name, source, valid

    def name(self):
        return self._name

    def source(self):
        return self._source

    def isValid(self):
        return self._valid


class TestFindBrokenLayersSendsNoSecretOrProtectedPath(unittest.TestCase):
    def _run(self, layers, levels=None, sources=None, lookup_error=False):
        levels, sources = levels or {}, sources or {}
        project = type("P", (), {"mapLayers": lambda self: {lyr.name(): lyr for lyr in layers}})()

        def fake_lookups(_all):
            if lookup_error:
                raise RuntimeError("no project")
            return levels.get, (lambda n: sources.get(n, []))
        with patch.object(dst, "QGIS_AVAILABLE", True), \
             patch.object(dst, "QgsProject", type("QP", (), {"instance": staticmethod(lambda: project)}), create=True), \
             patch("cartogen_ai.core.agent.protection.lookups", fake_lookups):
            return dst.find_broken_layers()

    def test_a_database_password_is_masked(self):
        res = self._run([_Layer("pg", "dbname='gis' host=db password='topsecret' table=\"a\"")])
        self.assertNotIn("topsecret", str(res))
        self.assertEqual(res["broken_count"], 1)

    def test_a_restricted_layer_is_named_without_its_path(self):
        res = self._run([_Layer("camps", "C:/IDP/camps_private.gpkg")], levels={"camps": "RESTRICTED"})
        self.assertNotIn("camps_private", str(res))
        self.assertEqual(res["layers"][0]["protected"], "RESTRICTED")

    def test_a_layer_derived_from_a_sensitive_one_is_withheld(self):
        res = self._run([_Layer("buffer", "C:/work/buf.gpkg")], levels={"src": "SENSITIVE"}, sources={"buffer": ["src"]})
        self.assertNotIn("buf.gpkg", str(res))

    def test_a_failing_lookup_withholds_rather_than_sends(self):
        res = self._run([_Layer("x", "C:/secret/x.shp")], lookup_error=True)
        self.assertNotIn("secret", str(res))

    def test_an_open_broken_file_layer_still_shows_its_path(self):
        res = self._run([_Layer("roads", "/data/roads.gpkg|layername=roads"), _Layer("ok", "/data/ok.gpkg", valid=True)])
        self.assertEqual(res["layers"], [{"layer_name": "roads", "source": "/data/roads.gpkg|layername=roads", "file": "/data/roads.gpkg"}])


if __name__ == "__main__":
    unittest.main()
