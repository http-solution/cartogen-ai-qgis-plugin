"""AUD-04 (audit 2026-12-09): the data-source catalogue is what the "what leaves your machine" account is built from, so every tool that goes to the network must be in it, or be named here with the reason it is
not. A new network tool with neither fails this test. The exception list can only shrink: an entry whose tool is catalogued, or is no longer a network tool, fails too. No QGIS needed."""
import unittest

from cartogen_ai.core.agent import data_sources as ds
from cartogen_ai.core.agent.agent_orchestrator import NETWORK_ONLY_TOOLS, TWO_PHASE_TOOLS

# tool -> why it has no catalogue entry
NOT_CATALOGUED = {
    "add_layer_from_path": "loads a file or URL the person (or model) names, so there is no fixed host; the SSRF-guarded downloader checks every address and hop (SECURITY.md section 3)",
    "aggregate_data": "local computation, listed as a network-set tool only to keep it off the GUI thread",
    "extract_pdf_tables": "local computation on a file the person gave, kept off the GUI thread",
    "extract_word_tables": "local computation on a file the person gave, kept off the GUI thread",
    "generate_chart": "local rendering, kept off the GUI thread",
    "generate_situation_dashboard": "a composite: its three fetches go to NASA FIRMS, EONET and GDACS, which are catalogued under their own entries (firms, eonet, gdacs)",
}


class TestEveryNetworkToolIsAccountedFor(unittest.TestCase):
    def setUp(self):
        self.network = set(NETWORK_ONLY_TOOLS) | set(TWO_PHASE_TOOLS)
        self.catalogued = {t for s in ds.load() for t in s["tools"]}

    def test_each_network_tool_is_catalogued_or_excused_with_a_reason(self):
        missing = sorted(self.network - self.catalogued - set(NOT_CATALOGUED))
        self.assertEqual(missing, [], "these tools go to the network and have no entry in data_sources.json (add one with an honest egress class) and no reason in NOT_CATALOGUED")

    def test_the_exception_list_holds_no_stale_entry(self):
        self.assertEqual(sorted(set(NOT_CATALOGUED) - self.network), [], "no longer a network tool")
        self.assertEqual(sorted(set(NOT_CATALOGUED) & self.catalogued), [], "now catalogued: remove it from NOT_CATALOGUED")
        self.assertTrue(all(len(reason) > 20 for reason in NOT_CATALOGUED.values()))


if __name__ == "__main__":
    unittest.main()
