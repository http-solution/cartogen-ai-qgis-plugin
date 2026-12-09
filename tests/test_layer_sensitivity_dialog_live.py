"""AUD-23 (audit 2026-12-09, PLAN-077 step 2), real QGIS (CI live job): the dialog a person uses to tag a layer's sensitivity.

`core/ui/layer_sensitivity_dialog.py` was executed by no test, offline or live, although it is the control that decides whether a layer may leave the machine
(a wrong tag written, a tag not saved, or a Qt 6 enum error on one path would have reached a person first). The tag logic behind it is tested elsewhere; these
tests build the real dialog over real project layers and check what is stored. The confirmation box is replaced (a modal box would hang a headless job)."""
import unittest
from unittest.mock import patch

try:
    from qgis.core import QgsProject, QgsVectorLayer
    LIVE = True
except ImportError:
    LIVE = False

LEVELS = ["PUBLIC", "INTERNAL", "RESTRICTED", "SENSITIVE", "HIGHLY_SENSITIVE"]


def _boot():
    from tests.test_chat_widget_live import _boot_qgis
    _boot_qgis()


@unittest.skipUnless(LIVE, "requires real QGIS")
class TestLayerSensitivityDialog(unittest.TestCase):
    def setUp(self):
        _boot()
        self.project = QgsProject.instance()
        self.addCleanup(self.project.removeAllMapLayers)
        self.project.removeAllMapLayers()

    def _layer(self, name):
        layer = QgsVectorLayer("Point?crs=EPSG:4326", name, "memory")
        self.assertTrue(layer.isValid())
        self.project.addMapLayer(layer)
        return layer

    def _dialog(self, select=None):
        from cartogen_ai.core.ui.layer_sensitivity_dialog import LayerSensitivityDialog
        dialog = LayerSensitivityDialog()
        self.addCleanup(dialog.deleteLater)
        if select is not None:
            dialog.layer_combo.setCurrentIndex(dialog.layer_combo.findText(select))
        return dialog

    def _tag(self, name):
        from cartogen_ai.core.agent.tools.sensitivity_tools import get_layer_sensitivity
        return get_layer_sensitivity(name)

    def test_opens_over_the_project_layers_and_says_a_new_layer_is_untagged(self):
        self._layer("zones")
        self._layer("clinics")
        dialog = self._dialog()
        self.assertEqual([dialog.layer_combo.itemText(i) for i in range(dialog.layer_combo.count())], ["clinics", "zones"])
        self.assertTrue(dialog.apply_btn.isEnabled())
        self.assertEqual([dialog.level_combo.itemText(i) for i in range(dialog.level_combo.count())], LEVELS)
        self.assertIsNone(self._tag("zones").get("level"))

    def test_every_level_is_written_to_the_chosen_layer_only_and_the_reason_is_kept(self):
        self._layer("zones")
        self._layer("clinics")
        for level in LEVELS:
            dialog = self._dialog("zones")
            dialog.level_combo.setCurrentIndex(dialog.level_combo.findText(level))
            dialog.reason_edit.setText(f"reason for {level}")
            with patch("cartogen_ai.core.ui.layer_sensitivity_dialog.QMessageBox.question", return_value=_yes()):
                dialog._apply_clicked()
            tag = self._tag("zones")
            self.assertEqual((tag.get("level"), tag.get("reason")), (level, f"reason for {level}"), level)
            self.assertIsNone(self._tag("clinics").get("level"), "the other layer must stay untagged")
            self.assertEqual(dialog.reason_edit.text(), "", "the reason box is cleared after a successful apply")

    def test_lowering_a_protected_layer_asks_first_and_No_changes_nothing_Yes_applies(self):
        self._layer("zones")
        first = self._dialog("zones")
        first.level_combo.setCurrentIndex(first.level_combo.findText("SENSITIVE"))
        with patch("cartogen_ai.core.ui.layer_sensitivity_dialog.QMessageBox.question", return_value=_yes()):
            first._apply_clicked()
        self.assertEqual(self._tag("zones")["level"], "SENSITIVE")

        second = self._dialog("zones")
        second.level_combo.setCurrentIndex(second.level_combo.findText("PUBLIC"))
        with patch("cartogen_ai.core.ui.layer_sensitivity_dialog.QMessageBox.question", return_value=_no()) as ask:
            second._apply_clicked()
        self.assertEqual(ask.call_count, 1, "lowering a protected layer must ask")
        self.assertEqual(self._tag("zones")["level"], "SENSITIVE", "answering No must not change the tag")

        self.assertEqual(second.level_combo.currentText(), "SENSITIVE", "after No the selector goes back to the layer's real tag")
        second.level_combo.setCurrentIndex(second.level_combo.findText("PUBLIC"))
        with patch("cartogen_ai.core.ui.layer_sensitivity_dialog.QMessageBox.question", return_value=_yes()):
            second._apply_clicked()
        self.assertEqual(self._tag("zones")["level"], "PUBLIC")

    def test_raising_a_tag_does_not_ask(self):
        self._layer("zones")
        dialog = self._dialog("zones")
        dialog.level_combo.setCurrentIndex(dialog.level_combo.findText("RESTRICTED"))
        with patch("cartogen_ai.core.ui.layer_sensitivity_dialog.QMessageBox.question") as ask:
            dialog._apply_clicked()
        ask.assert_not_called()
        self.assertEqual(self._tag("zones")["level"], "RESTRICTED")

    def test_two_layers_with_the_same_name_are_refused_and_neither_is_tagged(self):
        a, b = self._layer("zones"), self._layer("zones")
        dialog = self._dialog()
        dialog.level_combo.setCurrentIndex(dialog.level_combo.findText("SENSITIVE"))
        dialog._apply_clicked()
        for layer in (a, b):
            self.assertIsNone(self._tag_by_layer(layer).get("level"))

    def _tag_by_layer(self, layer):
        from cartogen_ai.core.models.sensitivity import get_layer_sensitivity
        return get_layer_sensitivity(layer)

    def test_with_no_layers_apply_is_disabled_and_applying_writes_nothing(self):
        dialog = self._dialog()
        self.assertFalse(dialog.apply_btn.isEnabled())
        self.assertIn("no layers", dialog.current_level_label.text().lower())
        dialog._apply_clicked()


def _yes():
    from qgis.PyQt.QtWidgets import QMessageBox
    return QMessageBox.StandardButton.Yes


def _no():
    from qgis.PyQt.QtWidgets import QMessageBox
    return QMessageBox.StandardButton.No


if __name__ == "__main__":
    unittest.main()
