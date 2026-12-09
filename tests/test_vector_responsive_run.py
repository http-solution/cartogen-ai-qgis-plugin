"""AUD-21 (audit 2026-12-09, PLAN-077 step 4): the vector tools' shared Processing call keeps QGIS responsive and honours Stop.

Measured on 239,379 real polygons: spatial_join 69.5 s, dissolve_layer 38.9 s, buffer_analysis 35.6 s and simplify_geometry 10.2 s ran as a plain
synchronous processing.run on the GUI thread. Offline (no QGIS) these tests pin the routing rule; the real responsiveness and Stop checks are in
tests/test_vector_responsive_run_live.py. A mock cannot prove the GUI stays alive: it proves only which path is taken and how Stop is reported."""
import unittest
from unittest.mock import MagicMock, patch

from cartogen_ai.core import _background_processing as bg
from cartogen_ai.core.agent.tools import vector_tools as vt


class TestRouting(unittest.TestCase):
    def test_a_native_algorithm_on_the_gui_thread_goes_through_the_background_runner(self):
        fake_run = MagicMock(return_value={"OUTPUT": "layer"})
        fake_context = MagicMock()
        with patch.object(bg, "can_run_in_background", return_value=True), patch.object(bg, "run_algorithm", fake_run), \
                patch.dict("sys.modules", {"qgis.core": MagicMock(QgsProcessingContext=MagicMock(return_value=fake_context))}), \
                patch.object(vt, "QgsProject", MagicMock(), create=True):
            out = vt._run_responsive("native:dissolve", {"INPUT": "x"})
        self.assertEqual(out, {"OUTPUT": "layer"})
        args, kwargs = fake_run.call_args
        self.assertEqual(args[0], "native:dissolve")
        self.assertEqual(kwargs["label"], "dissolve")

    def test_a_python_implemented_algorithm_stays_synchronous(self):
        plain = MagicMock(return_value={"OUTPUT": "layer"})
        with patch.object(vt, "processing", MagicMock(run=plain)), patch.object(bg, "can_run_in_background", return_value=True), \
                patch.object(bg, "run_algorithm") as background:
            vt._run_responsive("gdal:slope", {})
        plain.assert_called_once()
        background.assert_not_called()

    def test_off_the_gui_thread_it_is_exactly_processing_run(self):
        plain = MagicMock(return_value={"OUTPUT": "layer"})
        with patch.object(vt, "processing", MagicMock(run=plain)), patch.object(bg, "can_run_in_background", return_value=False), \
                patch.object(bg, "run_algorithm") as background:
            out = vt._run_responsive("native:buffer", {"A": 1})
        self.assertEqual(out, {"OUTPUT": "layer"})
        plain.assert_called_once_with("native:buffer", {"A": 1})
        background.assert_not_called()


class TestStop(unittest.TestCase):
    def test_stop_in_the_shared_runner_returns_a_cancelled_result_and_adds_nothing(self):
        add = MagicMock()
        with patch.object(vt, "_run_responsive", side_effect=bg.AnalysisCancelledError("Stopped by the user.")), \
                patch.object(vt, "QgsProject", MagicMock(instance=lambda: MagicMock(addMapLayer=add)), create=True):
            out = vt._run_and_add("native:dissolve", {}, "x_dissolved")
        self.assertTrue(out.get("cancelled"))
        self.assertIn("Nothing was added", out["error"])
        add.assert_not_called()

    def test_the_vector_tools_no_longer_call_processing_run_directly_for_the_heavy_paths(self):
        import inspect
        for fn in (vt._run_and_add, vt.buffer_analysis):
            source = inspect.getsource(getattr(fn, "__wrapped__", fn))
            self.assertNotIn("processing.run(", source, fn.__name__)
            self.assertIn("_run_responsive(", source, fn.__name__)


if __name__ == "__main__":
    unittest.main()
