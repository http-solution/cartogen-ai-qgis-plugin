"""The plugin-directory build offers only tested providers (settings_keys.ENABLED_PROVIDERS).
Pure-Python checks: no QGIS needed."""
import re
import unittest
from pathlib import Path

from cartogen_ai.infrastructure.settings_keys import (
    DEFAULT_PROVIDER, ENABLED_PROVIDERS, normalize_provider,
)

SRC = Path(__file__).resolve().parents[1] / "src" / "cartogen_ai"


class TestEnabledProviders(unittest.TestCase):
    def test_enabled_set_is_the_three_that_work(self):
        # "cartogen" (the hosted gateway) is not offered: no gateway is deployed, so it could never work (release 1.20 rule: nothing half done is shown)
        self.assertEqual(set(ENABLED_PROVIDERS), {"openrouter", "gemini", "ollama"})

    def test_the_hosted_provider_is_not_offered_anywhere_a_user_can_pick_a_provider(self):
        from cartogen_ai.core.ui.connections_catalog import PROVIDERS
        from cartogen_ai.core.ui.dock_constants import PROVIDER_CHOICES
        self.assertNotIn("cartogen", [p["value"] for p in PROVIDERS])
        self.assertNotIn("cartogen", [c[1] for c in PROVIDER_CHOICES])
        self.assertEqual(normalize_provider("cartogen"), DEFAULT_PROVIDER)           # a saved choice of the hosted entry falls back to the default

    def test_default_is_enabled(self):
        self.assertIn(DEFAULT_PROVIDER, ENABLED_PROVIDERS)

    def test_enabled_values_pass_through(self):
        for p in ENABLED_PROVIDERS:
            self.assertEqual(normalize_provider(p), p)

    def test_disabled_or_unknown_saved_value_falls_back(self):
        for stale in ("openai", "claude", "", None, "nonsense"):
            self.assertEqual(normalize_provider(stale), DEFAULT_PROVIDER)

    def test_dock_quick_switcher_lists_only_enabled(self):
        from cartogen_ai.core.ui.dock_constants import PROVIDER_CHOICES
        self.assertEqual({v for _, v in PROVIDER_CHOICES}, {"openrouter", "gemini", "ollama"})

    def test_connections_catalog_filters_providers(self):
        # the catalog is Qt-free but the check is a source check.
        text = (SRC / "core" / "ui" / "connections_catalog.py").read_text(encoding="utf-8")
        self.assertRegex(text, r'PROVIDERS = \[e for e in _ALL_PROVIDERS if e\["value"\] in ENABLED_PROVIDERS\]')

    def test_orchestrator_normalizes_saved_provider(self):
        text = (SRC / "core" / "agent" / "agent_orchestrator.py").read_text(encoding="utf-8")
        self.assertTrue(re.search(r"provider_name = normalize_provider\(", text))


if __name__ == "__main__":
    unittest.main()
