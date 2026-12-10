"""Live check (real QGIS): removing a layer while a GUI-thread tool reads it ends the tool with LayerRemovedError and does not crash QGIS.

Why: the offline test of AUD-30 used a fake signal, so it could not see that disconnect() on the signal of a layer QGIS has just destroyed
is a segfault. The rc13 test audit (2026-12-10) found it with field_statistics on a 2,000,000-point layer: real QGIS 4.2.2 crashed in
_chunked._watched's finally block. This test removes the layer from a timer while field_statistics is running."""
import faulthandler
import sys
import unittest

# One CI run (2026-12-10, both images) segfaulted inside this test while five full local live runs and the next CI run passed. If it happens
# again, the Python stack of every thread goes to the job log instead of a bare "Segmentation fault".
faulthandler.enable(file=sys.stderr, all_threads=True)

try:
    from qgis.core import QgsFeature, QgsGeometry, QgsPointXY, QgsProject, QgsVectorLayer
    from qgis.PyQt.QtCore import QTimer
    QGIS_AVAILABLE = True
except ImportError:
    QGIS_AVAILABLE = False


@unittest.skipUnless(QGIS_AVAILABLE, "needs a real QGIS")
class TestRemovingALayerMidRead(unittest.TestCase):
    def setUp(self):
        self.project = QgsProject.instance()
        self.project.removeAllMapLayers()

    def tearDown(self):
        self.project.removeAllMapLayers()

    def _big_layer(self, n=300000):
        layer = QgsVectorLayer("Point?crs=EPSG:4326&field=value:double", "big_points_live", "memory")
        feats = []
        for i in range(n):
            f = QgsFeature(layer.fields())
            f.setAttributes([float(i % 1000)])
            f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY((i % 1000) * 0.001, (i // 1000) * 0.001)))
            feats.append(f)
        layer.dataProvider().addFeatures(feats)
        self.project.addMapLayer(layer)
        return layer

    def test_field_statistics_stops_with_the_layer_name_and_qgis_survives(self):
        from cartogen_ai.core import _chunked
        from cartogen_ai.core.agent.tools import vector_tools
        layer = self._big_layer()
        layer_id = layer.id()
        QTimer.singleShot(0, lambda: self.project.removeMapLayer(layer_id))   # delivered by the first slice pump
        with self.assertRaises(_chunked.LayerRemovedError) as ctx:
            vector_tools.field_statistics("big_points_live", "value")
        self.assertIn("big_points_live", str(ctx.exception))
        self.assertEqual(self.project.mapLayersByName("big_points_live"), [])


if __name__ == "__main__":
    unittest.main()
