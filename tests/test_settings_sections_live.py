"""PLAN-039 slice 2, real QGIS (CI live job; written without a QGIS install, so CI's first run is its first execution): the regrouped Settings
window builds, the two collapsible groups open themselves when something inside is on, and every moved setting still saves and reloads."""
import unittest

try:
    from qgis.core import QgsSettings
    LIVE = True
except ImportError:
    LIVE = False


def _boot():
    """None when QGIS is up (the shape every `why = _boot(); if why: skipTest(why)` caller expects). This used to `return _boot_qgis()`, which is the QgsApplication object: truthy,
    so every test in the module skipped itself with the application's repr as the reason and none ever ran, in CI included (found 2026-12-02)."""
    from tests.test_chat_widget_live import _boot_qgis
    _boot_qgis()
    return


INFO_ONLY = "This computer"      # added by PLAN-053: a read-only description of the machine; the tests below were written before it and every one of them skipped itself until 2026-12-02


@unittest.skipUnless(LIVE, "requires real QGIS")
class TestSettingsSections(unittest.TestCase):
    PREFIX = "cartogen_ai/"

    def setUp(self):
        why = _boot()
        if why:
            self.skipTest(why)
        settings = QgsSettings()
        saved = {key: settings.value(key) for key in settings.allKeys() if key.startswith(self.PREFIX)}

        def restore():
            for key in [k for k in settings.allKeys() if k.startswith(self.PREFIX)]:
                settings.remove(key)
            for key, value in saved.items():
                settings.setValue(key, value)
        self.addCleanup(restore)
        for key in saved:
            settings.remove(key)

    def _dialog(self):
        from cartogen_ai.core.ui.settings_dialog import CartogenAiSettingsDialog
        return CartogenAiSettingsDialog()

    def test_defaults_collapsed_groups_are_hidden(self):
        dialog = self._dialog()
        titles = {title: body for title, _toggle, body in dialog._collapsibles}
        self.assertEqual(set(titles), {"Experimental options", "Diagnostic recording", INFO_ONLY})
        self.assertTrue(all(body.isHidden() for body in titles.values()))

    def test_a_group_opens_itself_when_a_setting_inside_is_on(self):
        from cartogen_ai.infrastructure.settings_keys import SETTINGS_API_TRACE_ENABLED, SETTINGS_PLAN_VALIDATION_GATE_ENABLED
        settings = QgsSettings()
        settings.setValue(SETTINGS_API_TRACE_ENABLED, True)
        settings.setValue(SETTINGS_PLAN_VALIDATION_GATE_ENABLED, True)
        dialog = self._dialog()
        for title, _toggle, body in dialog._collapsibles:
            if title != INFO_ONLY:                      # "This computer" is a read-only report with no switch inside: it stays closed
                self.assertFalse(body.isHidden(), title)
        self.assertTrue(next(b for t, _x, b in dialog._collapsibles if t == INFO_ONLY).isHidden())

    def test_the_arrow_toggle_shows_and_hides_the_group(self):
        dialog = self._dialog()
        _title, toggle, body = next(c for c in dialog._collapsibles if c[0] == "Diagnostic recording")
        toggle.setChecked(True)
        self.assertFalse(body.isHidden())
        toggle.setChecked(False)
        self.assertTrue(body.isHidden())

    def test_every_moved_setting_saves_and_reloads(self):
        from cartogen_ai.infrastructure.settings_keys import (
            SETTINGS_API_TRACE_ENABLED, SETTINGS_EGRESS_GATE_MODE, SETTINGS_EGRESS_GATE_STRICT, SETTINGS_EVIDENCE_ENABLED,
            SETTINGS_PLAN_VALIDATION_GATE_ENABLED, SETTINGS_PROJECT_INSPECTOR_ENABLED,
        )
        dialog = self._dialog()
        dialog.egress_gate_mode_combo.setCurrentIndex(dialog.egress_gate_mode_combo.findData("enforce"))
        dialog.egress_gate_strict_checkbox.setChecked(True)
        dialog.persist_history_checkbox.setChecked(False)
        dialog.persist_project_memory_checkbox.setChecked(True)
        dialog.evidence_checkbox.setChecked(True)
        dialog.api_trace_checkbox.setChecked(True)
        dialog.project_inspector_checkbox.setChecked(True)
        dialog.plan_validation_gate_checkbox.setChecked(True)
        dialog.max_tool_iterations_spin.setValue(7)
        dialog.local_data_ask_spin.setValue(12)
        dialog.layout_masthead_edit.setText("#123456")
        dialog.accept()

        settings = QgsSettings()
        self.assertEqual(settings.value(SETTINGS_EGRESS_GATE_MODE), "enforce")
        for key in (SETTINGS_EGRESS_GATE_STRICT, SETTINGS_EVIDENCE_ENABLED, SETTINGS_API_TRACE_ENABLED,
                    SETTINGS_PROJECT_INSPECTOR_ENABLED, SETTINGS_PLAN_VALIDATION_GATE_ENABLED):
            self.assertTrue(settings.value(key, False, type=bool), key)

        again = self._dialog()
        self.assertEqual(again.egress_gate_mode_combo.currentData(), "enforce")
        self.assertTrue(again.egress_gate_strict_checkbox.isChecked())
        self.assertFalse(again.persist_history_checkbox.isChecked())
        self.assertTrue(again.persist_project_memory_checkbox.isChecked())
        self.assertEqual(again.max_tool_iterations_spin.value(), 7)
        self.assertEqual(again.local_data_ask_spin.value(), 12)
        self.assertEqual(again.layout_masthead_edit.text(), "#123456")
        # the groups that hold the on switches are open, so nothing in effect is hidden
        for title, _toggle, body in again._collapsibles:
            if title != INFO_ONLY:
                self.assertFalse(body.isHidden(), title)

    def test_the_backup_server_switch_is_on_by_default_saves_off_and_reaches_the_tool(self):
        """DEF-7: the Overpass mirror fallback sends the queried area to two public servers; its only off switch was a raw QgsSettings value with no control. Now a checkbox."""
        from cartogen_ai.core.agent.tools.humanitarian_tools import _overpass_mirrors_enabled
        from cartogen_ai.infrastructure.settings_keys import SETTINGS_OVERPASS_MIRRORS
        dialog = self._dialog()
        self.assertTrue(dialog.overpass_mirrors_checkbox.isChecked())
        self.assertTrue(_overpass_mirrors_enabled())
        dialog.overpass_mirrors_checkbox.setChecked(False)
        dialog.accept()
        self.assertFalse(QgsSettings().value(SETTINGS_OVERPASS_MIRRORS, True, type=bool))
        self.assertFalse(_overpass_mirrors_enabled())
        self.assertFalse(self._dialog().overpass_mirrors_checkbox.isChecked())
        tip = dialog.overpass_mirrors_checkbox.toolTip()
        self.assertIn("overpass.kumi.systems", tip)
        self.assertIn("overpass.private.coffee", tip)


if __name__ == "__main__":
    unittest.main()
