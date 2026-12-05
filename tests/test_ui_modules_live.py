"""Live-QGIS checks for four UI modules that no other test named (release tracker R-09, 2026-12-04): theme_palette, help_tab_widget, chat_view_presenter and chat_input_controller.
Real Qt widgets, no network, no agent. What is checked is what each module promises on its own: the palette reads the running application, the Help tab opens and carries the version, the
presenter trims the scrollback by whole items and keeps its tracked blocks in step, the attachment note names the right destination. Skips itself without QGIS bindings."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from qgis.core import QgsApplication, QgsSettings
    from qgis.PyQt.QtWidgets import QTextBrowser
    LIVE = True
except ImportError:
    LIVE = False

_APP = {"app": None}


def _boot():
    # One QgsApplication per process: the other live modules share the CI job's, so reuse it and only start one when this module runs alone.
    if _APP["app"] is None:
        _APP["app"] = QgsApplication.instance()
    if _APP["app"] is None:
        _APP["app"] = QgsApplication([b"uimodules"], False)
        QgsApplication.setPrefixPath("/usr", True)
        _APP["app"].initQgis()
    return _APP["app"]


class _FakeWidget:
    """Only the attributes ChatViewPresenter reads and writes."""
    def __init__(self):
        self.chat_browser = QTextBrowser()
        self._step_blocks, self._plan_block = {}, None
        self._current_turn_steps, self._executed_tools = [], []
        self._step_block_counter = 0
        self.scrolled = 0

    def _scroll_to_bottom(self):
        self.scrolled += 1


@unittest.skipUnless(LIVE, "needs real qgis bindings (runs in the qgis-live-tests job)")
class TestThemePalette(unittest.TestCase):
    def test_the_palette_has_every_key_as_a_hex_colour(self):
        _boot()
        from cartogen_ai.core.ui.theme_palette import extract_theme_palette
        palette = extract_theme_palette()
        self.assertEqual(set(palette), {"window", "alt_base", "base", "text", "highlight", "highlighted_text", "muted_text", "mid"})
        for key, value in palette.items():
            self.assertRegex(value, r"^#[0-9a-fA-F]{6}$", key)


@unittest.skipUnless(LIVE, "needs real qgis bindings (runs in the qgis-live-tests job)")
class TestHelpTab(unittest.TestCase):
    def test_the_help_tab_opens_with_text_in_it_and_the_version(self):
        _boot()
        from cartogen_ai.core.ui.help_tab_widget import HelpTabWidget
        tab = HelpTabWidget(version="9.9.9")
        browser = tab.findChild(QTextBrowser)
        self.assertIsNotNone(browser)
        text = browser.toPlainText()
        self.assertGreater(len(text), 500)
        self.assertIn("9.9.9", text)


@unittest.skipUnless(LIVE, "needs real qgis bindings (runs in the qgis-live-tests job)")
class TestChatViewPresenter(unittest.TestCase):
    def _presenter_with_messages(self, n):
        _boot()
        from cartogen_ai.core.ui.chat_view_presenter import ChatViewPresenter
        w = _FakeWidget()
        for i in range(n):
            w.chat_browser.append(f"<table><tr><td>message {i}</td></tr></table>")
        return w, ChatViewPresenter(w)

    def test_a_short_scrollback_is_left_alone(self):
        _w, p = self._presenter_with_messages(5)
        self.assertEqual(p.trim_scrollback(trim_above=10, keep=4), 0)

    def test_a_long_scrollback_is_cut_to_the_newest_items_and_tracked_blocks_move_with_it(self):
        w, p = self._presenter_with_messages(30)
        w._step_blocks = {1: {"steps": [], "expanded": False, "start": 0, "end": 5}, 2: {"steps": [], "expanded": False, "start": 9000, "end": 9100}}
        w._plan_block = {"start": 9200, "end": 9300}
        before = w.chat_browser.document().characterCount()
        dropped = p.trim_scrollback(trim_above=20, keep=10)
        self.assertGreater(dropped, 0)
        after = w.chat_browser.document().characterCount()
        removed = before - after
        self.assertGreater(removed, 0)
        text = w.chat_browser.toPlainText()
        self.assertIn("message 29", text)
        self.assertNotIn("message 0\n", text + "\n")
        self.assertNotIn(1, w._step_blocks)                                    # the block that was cut can no longer be clicked
        self.assertEqual(w._step_blocks[2]["start"], 9000 - removed)           # the survivor moved by what was removed
        self.assertEqual(w._plan_block["end"], 9300 - removed)

    def test_a_running_tool_only_updates_the_status_and_a_finished_one_is_collected_for_the_summary(self):
        w, p = self._presenter_with_messages(0)
        from qgis.PyQt.QtWidgets import QLabel
        w.status_label = QLabel()
        p.add_tool_step("get_layers", "running", None)
        self.assertEqual(w._current_turn_steps, [])
        self.assertNotEqual(w.status_label.text(), "")
        p.add_tool_step("get_layers", "done", None)
        p.add_tool_step("buffer", "failed", "bad layer")
        self.assertEqual([s["status"] for s in w._current_turn_steps], ["done", "failed"])
        self.assertEqual(w._executed_tools, ["get_layers"])                    # a failed tool did not produce the deliverable
        p.flush_tool_steps_summary()
        self.assertEqual(w._current_turn_steps, [])
        self.assertEqual(len(w._step_blocks), 1)
        p.flush_tool_steps_summary()                                           # nothing collected: nothing appended
        self.assertEqual(len(w._step_blocks), 1)


@unittest.skipUnless(LIVE, "needs real qgis bindings (runs in the qgis-live-tests job)")
class TestChatInputController(unittest.TestCase):
    def test_the_attachment_note_names_where_the_file_goes(self):
        _boot()
        from cartogen_ai.core.ui.chat_input_controller import ChatInputController
        s = QgsSettings()
        from cartogen_ai.infrastructure.settings_keys import SETTINGS_PROVIDER
        old = s.value(SETTINGS_PROVIDER, None)
        try:
            s.setValue(SETTINGS_PROVIDER, "ollama")
            self.assertIn("stays local", ChatInputController.attachment_disclosure_note())
            s.setValue(SETTINGS_PROVIDER, "gemini")
            note = ChatInputController.attachment_disclosure_note()
            self.assertIn("will be sent to", note)
            self.assertNotIn("stays local", note)
        finally:
            if old is None:
                s.remove(SETTINGS_PROVIDER)
            else:
                s.setValue(SETTINGS_PROVIDER, old)


if __name__ == "__main__":
    unittest.main()
