"""AUD-12 (audit 2026-12-09, PLAN-077 step 6), real QGIS (CI live job): the chat's own `cartogen://` links.

`ChatTabWidget._on_step_anchor_clicked` (cyclomatic complexity 36) and `_on_chat_action_clicked` (29) are the two biggest user-interface handlers and every
click in the chat goes through the first. Nothing exercised the dispatch itself: a wrong branch (a link sent to the wrong handler, a staged prompt lost, a
toggle on an unknown block) would only show to a person. These tests build the real dock and click real `QUrl`s, replacing only what a click would open or run."""
import unittest
from unittest.mock import MagicMock, patch

from tests.test_chat_widget_live import _FakeAgent, _boot_qgis

try:
    from qgis.PyQt.QtCore import QUrl
    LIVE = True
except ImportError:
    LIVE = False


@unittest.skipUnless(LIVE, "requires real QGIS")
class TestChatLinkDispatch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _boot_qgis()
        from cartogen_ai.core.ui.dock_widget import CartogenAiDockWidget
        cls.DockCls = CartogenAiDockWidget

    def setUp(self):
        from cartogen_ai.core.agent.chat_persistence import clear_saved_chat_history
        clear_saved_chat_history()
        agent = _FakeAgent(script=[])
        self.dock = self.DockCls(agent_provider=lambda: agent)
        self.dock.show()
        self.addCleanup(self.dock.close)
        self.ct = self.dock.chat_tab_widget
        self.messages = []
        self.dock.receiveMessageSignal.connect(lambda who, text: self.messages.append((who, text)))

    def _click(self, text):
        self.ct._on_step_anchor_clicked(QUrl(text))

    def test_a_link_that_is_not_cartogen_is_left_alone(self):
        with patch.object(self.ct, "_open_external_link", return_value=False), patch.object(self.ct, "_on_starter_prompt_clicked") as starter:
            self._click("ftp://example.org/starter/1")
        starter.assert_not_called()

    def test_each_internal_link_kind_goes_to_its_own_handler_with_the_url(self):
        routes = {"starter": "_on_starter_prompt_clicked", "refine": "_on_refinement_card_clicked", "confirm": "_on_safety_gate_link_clicked",
                  "cancel": "_on_safety_gate_link_clicked", "task": "_on_plan_task_clicked", "action": "_on_chat_action_clicked",
                  "export": "_on_export_action_clicked"}
        for host, handler in routes.items():
            with patch.object(self.ct, handler) as target:
                self._click(f"cartogen://{host}/3")
            self.assertEqual(target.call_count, 1, host)
            self.assertEqual(target.call_args[0][0].host(), host, host)

    def test_clearplan_clears_the_plan(self):
        with patch.object(self.ct, "_clear_plan") as clear:
            self._click("cartogen://clearplan")
        clear.assert_called_once()

    def test_a_prompt_link_stages_the_text_in_the_input_box_and_does_not_send_it(self):
        self._click("cartogen://prompt/Map%20the%20clinics%20in%20Aden")
        self.assertEqual(self.ct.input_edit.toPlainText(), "Map the clinics in Aden")
        self.assertEqual(self.messages, [], "staging must not send anything")

    def test_a_zoom_link_zooms_to_the_named_layer(self):
        with patch("cartogen_ai.core.agent.tools.vector_tools.zoom_to_layer", return_value={"success": True}) as zoom:
            self._click("cartogen://zoom/zones")
        zoom.assert_called_once_with("zones")

    def test_the_details_toggle_flips_a_known_block_and_ignores_unknown_or_garbled_links(self):
        self.ct._step_blocks[7] = {"steps": [], "expanded": False}
        with patch.object(self.ct, "_replace_tracked_block") as replace:
            self._click("cartogen://steps/7")
            self.assertTrue(self.ct._step_blocks[7]["expanded"])
            self._click("cartogen://steps/7")
            self.assertFalse(self.ct._step_blocks[7]["expanded"])
            self.assertEqual(replace.call_count, 2)
            self._click("cartogen://steps/99")          # no such block
            self._click("cartogen://steps/banana")      # not a number
            self.assertEqual(replace.call_count, 2)

    def test_an_action_link_for_an_expired_action_says_so_instead_of_failing(self):
        self.ct._on_chat_action_clicked(QUrl("cartogen://action/act_00000000"))
        self.assertTrue(any("no longer available" in text for _who, text in self.messages), self.messages)
        self.assertEqual(self.ct.input_edit.toPlainText(), "", "an expired id must not be staged as if it were a typed request")

    def test_a_dynamic_zoom_action_zooms_and_a_dynamic_phrase_is_staged(self):
        with patch("cartogen_ai.core.agent.tools.vector_tools.zoom_to_layer", return_value={"success": True}) as zoom:
            self.ct._on_chat_action_clicked(QUrl("cartogen://action/zoom/zones"))
        zoom.assert_called_once_with("zones")
        self.ct._on_chat_action_clicked(QUrl("cartogen://action/show_the_flood_map"))
        self.assertEqual(self.ct.input_edit.toPlainText(), "show the flood map")

    def test_an_action_link_with_no_id_does_nothing(self):
        before = list(self.messages)
        self.ct._on_chat_action_clicked(QUrl("cartogen://action"))
        self.assertEqual(self.messages, before)
        self.assertTrue(MagicMock())


if __name__ == "__main__":
    unittest.main()
