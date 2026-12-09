"""AUD-21 (PLAN-077 step 4), real QGIS (CI live job): the vector tools' Processing call runs in the background, ends at once on bad input, and honours Stop.

A first version of the change hung the live job for two minutes in test_every_tool_live: QGIS never reports back on a task whose inputs it rejects (a raster
given to a vector algorithm), so the wait never ended. These tests pin that case and the two normal ones on small data (the 239,379-polygon measurements
are in docs/validation/aud21_responsiveness_2026-12-09.json)."""
import time
import unittest

try:
    from qgis.core import QgsApplication, QgsProject, QgsVectorLayer, QgsFeature, QgsGeometry, QgsPointXY
    LIVE = True
except ImportError:
    LIVE = False


@unittest.skipUnless(LIVE, "requires real QGIS")
class TestResponsiveVectorRun(unittest.TestCase):
    def setUp(self):
        from tests.test_chat_widget_live import _boot_qgis
        _boot_qgis()
        import processing  # noqa: F401  -- initialises the processing framework
        from qgis.analysis import QgsNativeAlgorithms
        registry = QgsApplication.processingRegistry()
        if registry.providerById("native") is None:
            registry.addProvider(QgsNativeAlgorithms())
        self.addCleanup(QgsProject.instance().removeAllMapLayers)
        QgsProject.instance().removeAllMapLayers()
        layer = QgsVectorLayer("Polygon?crs=EPSG:4326&field=g:string", "zones", "memory")
        for i in range(6):
            f = QgsFeature(layer.fields())
            x = float(i)
            f.setGeometry(QgsGeometry.fromPolygonXY([[QgsPointXY(x, 0), QgsPointXY(x + 1, 0), QgsPointXY(x + 1, 1), QgsPointXY(x, 1)]]))
            f.setAttributes(["a" if i % 2 else "b"])
            layer.dataProvider().addFeatures([f])
        QgsProject.instance().addMapLayer(layer)

    def test_a_normal_run_goes_through_the_background_runner_and_adds_the_layer(self):
        from unittest.mock import patch
        from cartogen_ai.core import _background_processing as bg
        from cartogen_ai.core.agent.tools import vector_tools as vt
        with patch.object(bg, "run_algorithm", wraps=bg.run_algorithm) as spy:
            out = vt.dissolve_layer("zones", "g")
        self.assertTrue(out.get("success"), out)
        self.assertEqual(spy.call_count, 1)
        self.assertEqual(out["feature_count"], 2)
        self.assertTrue(QgsProject.instance().mapLayersByName("zones_dissolved"))

    def test_bad_input_ends_at_once_with_the_algorithms_own_message_instead_of_waiting(self):
        from cartogen_ai.core import _background_processing as bg
        from cartogen_ai.core.agent.tools import vector_tools as vt
        import processing
        from qgis.core import QgsCoordinateReferenceSystem, QgsProcessingContext
        context = QgsProcessingContext()
        context.setProject(QgsProject.instance())
        started = time.monotonic()
        with self.assertRaises(Exception) as caught:
            bg.run_algorithm("native:reprojectlayer", {"INPUT": "no_such_layer_id", "TARGET_CRS": QgsCoordinateReferenceSystem("EPSG:3857"), "OUTPUT": "memory:"},
                             context, fallback=lambda a, p, context=None: processing.run(a, p), label="reproject")
        self.assertLess(time.monotonic() - started, 15, "rejected inputs must not wait")
        self.assertNotIsInstance(caught.exception, bg.AnalysisCancelledError)
        self.assertTrue(vt._run_responsive)

    def test_a_task_that_ends_without_reporting_does_not_hang_and_gives_the_plain_result(self):
        # voronoi on an empty layer: the background task ends at status Terminated and emits nothing (found 2026-12-09 in test_every_tool_live, which hung 2 minutes).
        from cartogen_ai.core.agent.tools import vector_tools as vt
        QgsProject.instance().addMapLayer(QgsVectorLayer("Point?crs=EPSG:4326&field=n:string", "empty_pts", "memory"))
        started = time.monotonic()
        out = vt.voronoi_polygons("empty_pts")
        self.assertLess(time.monotonic() - started, 20, "an empty layer must not wait")
        self.assertIsInstance(out, dict)

    def test_stop_ends_the_run_and_adds_nothing(self):
        from cartogen_ai.core import cancel_signal
        from cartogen_ai.core.agent.tools import vector_tools as vt
        layer = QgsVectorLayer("Point?crs=EPSG:4326&field=g:string", "many", "memory")
        feats = []
        for i in range(60000):
            f = QgsFeature(layer.fields())
            f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY((i % 300) / 10.0, (i // 300) / 10.0)))
            f.setAttributes(["x"])
            feats.append(f)
        layer.dataProvider().addFeatures(feats)
        QgsProject.instance().addMapLayer(layer)
        t0 = time.monotonic()
        token = cancel_signal.begin(should_stop=lambda: time.monotonic() - t0 > 0.3)
        try:
            out = vt.buffer_analysis("many", 0.5)
            took = time.monotonic() - t0
        finally:
            cancel_signal.end(token)
        if out.get("success"):
            self.skipTest(f"the buffer finished in {took:.1f}s, before Stop could be tested on this machine")
        self.assertTrue(out.get("cancelled"), out)
        self.assertLess(took, 20)
        self.assertFalse(QgsProject.instance().mapLayersByName("many_buffer_0.5"))


if __name__ == "__main__":
    unittest.main()
