"""fetch_dem and fetch_worldcover download elevation and land-cover windows over the network, so they must run their download off the GUI thread (audit 2026-12-09, AUD-01). Pure: reads the
orchestrator's tool sets, no QGIS."""
import unittest

from cartogen_ai.core.agent import agent_orchestrator as ao


class TestDownloadToolsAreTwoPhase(unittest.TestCase):
    def test_tools_that_download_raster_windows_are_two_phase(self):
        for name in ("fetch_dem", "fetch_worldcover", "fetch_national_stream_network", "check_watershed_second_surface"):
            self.assertIn(name, ao.TWO_PHASE_TOOLS, f"{name} would run its download on the GUI thread")


if __name__ == "__main__":
    unittest.main()
