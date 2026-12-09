"""AUD-02 (audit 2026-12-09): the OSM network phase runs on a worker thread, where QgsProject and QgsSettings must not be touched. The QGIS-derived values are read once on the main thread
(osm_fallback_context) and handed over as plain values; with a context the worker must not call any QGIS-reading helper. No QGIS needed: the helpers are replaced with ones that fail the test."""
import tempfile
import unittest
from unittest.mock import patch

from cartogen_ai.core.agent.tools import humanitarian_tools as ht


def _forbidden(name):
    def boom(*_a, **_k):
        raise AssertionError(f"{name} was called from the network phase")
    return boom


class TestNetworkPhaseUsesTheContext(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.context = {"cache_dir": self.tmp, "layer_names": ["Yemen YEM admin"], "mirrors": False}

    def test_a_failed_request_with_a_context_touches_no_qgis_reader(self):
        from cartogen_ai.core.agent import local_data_loader
        with patch.object(local_data_loader, "data_dir", _forbidden("data_dir")), \
             patch.object(local_data_loader, "load_index", return_value=None), \
             patch.object(ht, "_overpass_mirrors_enabled", _forbidden("_overpass_mirrors_enabled")), \
             patch.object(ht, "osm_fallback_context", _forbidden("osm_fallback_context")), \
             patch.object(ht, "urlopen_with_retry", side_effect=OSError("network down")):
            out = ht.ingest_osm_features_network_phase("amenity", "hospital", bbox=[15.0, 44.0, 15.1, 44.1], context=self.context)
        self.assertIn("error", out)

    def test_a_country_scale_request_tries_the_local_extract_from_the_context_folder(self):
        from cartogen_ai.core.agent import local_data_loader
        seen = []

        def spy(folder):
            seen.append(folder)
            return          # no cached region list: the real function would download Geofabrik's index
        with patch.object(local_data_loader, "data_dir", _forbidden("data_dir")), \
             patch.object(local_data_loader, "load_index", side_effect=spy), \
             patch.object(ht, "urlopen_with_retry", side_effect=OSError("network down")):
            ht.ingest_osm_features_network_phase("amenity", "hospital", bbox=[10.0, 40.0, 16.0, 46.0], context=self.context)
        self.assertIn(self.tmp, seen)

    def test_the_context_builder_returns_plain_values_outside_qgis(self):
        with patch.object(ht, "QGIS_AVAILABLE", False):
            ctx = ht.osm_fallback_context()
        self.assertEqual(ctx, {"cache_dir": None, "layer_names": [], "mirrors": True})

    def test_the_backup_server_setting_comes_from_the_context_not_the_settings_store(self):
        from cartogen_ai.core.agent import local_data_loader
        with patch.object(ht, "_overpass_mirrors_enabled", _forbidden("_overpass_mirrors_enabled")), \
             patch.object(local_data_loader, "load_index", return_value=None), \
             patch.object(ht, "urlopen_with_retry", side_effect=OSError("network down")) as fetch:
            ht.ingest_osm_features_network_phase("amenity", "hospital", bbox=[15.0, 44.0, 15.1, 44.1], context={"cache_dir": self.tmp, "layer_names": [], "mirrors": False})
        self.assertTrue(fetch.called)
        self.assertEqual(fetch.call_args.kwargs.get("max_retries"), ht._OVERPASS_RETRIES)          # mirrors off: the plain retry count


if __name__ == "__main__":
    unittest.main()
