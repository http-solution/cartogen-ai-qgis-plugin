"""Plugins > Cartogen AI > Open workflow file... in real QGIS (walk-through of docs/WORKFLOW_FILES.md, 2026-12-02). The real menu action is triggered; only the file picker and the
dialog's exec() are stood in for (a headless run cannot click). What it proves: the action exists under the plugin's menu, a valid file reaches the runner with the layer the person chose and
the Start-at step, a cancelled picker does nothing, and a refused file (or one over the size limit) builds the refusal dialog and never reaches the runner. Not shown: how it looks on a
real desktop, and a file moving between two machines."""
import json
import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from qgis.core import QgsFeature, QgsGeometry, QgsProject, QgsVectorLayer
    from qgis.PyQt.QtWidgets import QMainWindow
    LIVE = True
except ImportError:
    LIVE = False

GOOD = {"format": "cartogen-workflow", "version": 1, "name": "Zone buffer", "description": "Buffers zones.",
        "roles": {"zones": {"kind": "vector", "geometry": "polygon", "fields": [], "about": "zone polygons"}},
        "steps": [{"tool": "buffer_analysis", "arguments": {"layer_name": "@zones", "distance": 100, "output_name": "zone_buf"}}], "limitations": ["x"]}


def _write(obj, name="w.cgworkflow.json", raw=None):
    path = os.path.join(tempfile.mkdtemp(prefix="cgwf_"), name)
    with open(path, "wb") as fh:
        fh.write(raw if raw is not None else json.dumps(obj).encode("utf-8"))
    return path


@unittest.skipUnless(LIVE, "requires real QGIS")
class TestOpenWorkflowFileLive(unittest.TestCase):
    def setUp(self):
        from tests.test_network_units_live import _boot
        from tests.test_plugin_main_live import _FakeIface
        why = _boot()
        if why:
            self.skipTest(why)
        QgsProject.instance().clear()
        self.addCleanup(QgsProject.instance().clear)
        layer = QgsVectorLayer("Polygon?crs=EPSG:4326&field=name:string", "my_zones", "memory")
        feature = QgsFeature(layer.fields())
        feature.setGeometry(QgsGeometry.fromWkt("POLYGON((0 0,1 0,1 1,0 1,0 0))"))
        layer.dataProvider().addFeatures([feature])
        QgsProject.instance().addMapLayer(layer)
        self.window = QMainWindow()
        self.addCleanup(self.window.deleteLater)
        self.iface = _FakeIface(self.window)
        import plugin_main
        self.plugin = plugin_main.CartogenAi(self.iface)
        self.plugin.initGui()
        self.addCleanup(self.plugin.unload)
        self.plugin._ensure_dock = lambda: (True, False)
        self.plugin.dock_widget = mock.Mock()
        self.action = next(a for a in self.iface.menu_actions if a.text() == "Open workflow file...")

    def _open(self, path, pick=None):
        """Triggers the real menu action with the picker answering `path`; the dialog 'presses Run' after choosing `pick` for the role, or 'cancels' when pick is None."""
        from cartogen_ai.core.ui import workflow_import_dialog as wid
        seen = {}

        def fake_exec(dialog):
            seen["dialog"] = dialog
            if pick is None:
                return 0
            for combo in dialog._combos.values():
                combo.setCurrentIndex(combo.findData(pick))
            return 1
        with mock.patch("qgis.PyQt.QtWidgets.QFileDialog.getOpenFileName", return_value=(path, "")), mock.patch.object(wid.WorkflowImportDialog, "exec", fake_exec):
            self.action.trigger()
        return seen.get("dialog")

    def test_a_valid_file_reaches_the_runner_with_the_chosen_layer_and_start_step(self):
        dialog = self._open(_write(GOOD), pick="my_zones")
        self.assertIsNotNone(dialog)
        call = self.plugin.dock_widget.run_workflow.call_args
        self.assertIsNotNone(call, "Run did not reach the dock")
        document, mapping, start = call.args
        self.assertEqual(document["name"], "Zone buffer")
        self.assertEqual(mapping, {"zones": "my_zones"})
        self.assertEqual(start, 1)

    def test_a_cancelled_picker_or_dialog_runs_nothing(self):
        self.assertIsNone(self._open("", pick="my_zones"))
        self._open(_write(GOOD), pick=None)
        self.plugin.dock_widget.run_workflow.assert_not_called()

    def test_a_refused_file_builds_the_refusal_dialog_and_never_runs(self):
        bad = dict(GOOD, steps=[{"tool": "set_layer_sensitivity", "arguments": {}}])
        dialog = self._open(_write(bad), pick="my_zones")
        from qgis.PyQt.QtWidgets import QPlainTextEdit, QPushButton
        self.assertFalse([b for b in dialog.findChildren(QPushButton) if b.text() == "Run"])
        self.assertIn("is not on the list of tools a shared workflow may use", " ".join(b.toPlainText() for b in dialog.findChildren(QPlainTextEdit)))
        self.plugin.dock_widget.run_workflow.assert_not_called()

    def test_a_file_over_the_size_limit_is_refused_by_size(self):
        from qgis.PyQt.QtWidgets import QPlainTextEdit
        dialog = self._open(_write(None, raw=b" " * (256 * 1024 + 10)), pick="my_zones")
        self.assertIn("larger than 262,144 bytes", " ".join(b.toPlainText() for b in dialog.findChildren(QPlainTextEdit)))
        self.plugin.dock_widget.run_workflow.assert_not_called()


if __name__ == "__main__":
    unittest.main()
