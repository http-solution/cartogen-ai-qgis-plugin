"""Offline guard for the live-test list: a live module must run in CI or be excluded with a reason (see tests/_live_modules.py)."""
import unittest

from tests import _live_modules as lm


class TestObjectReprSkips(unittest.TestCase):
    class _T:
        def __init__(self, name):
            self._n = name

        def id(self):
            return self._n

    def test_a_skip_whose_reason_is_an_object_repr_is_reported(self):
        skipped = [(self._T("a"), "<qgis._core.QgsApplication object at 0x7f1c>"), (self._T("b"), "requires real QGIS"), (self._T("c"), "needs PostGIS")]
        self.assertEqual(lm.object_repr_skips(skipped), [("a", "<qgis._core.QgsApplication object at 0x7f1c>")])

    def test_real_reasons_and_an_empty_list_report_nothing(self):
        self.assertEqual(lm.object_repr_skips([]), [])
        self.assertEqual(lm.object_repr_skips([(self._T("x"), "QGIS is not installed")]), [])

    def test_no_live_module_defines_boot_as_returning_the_application(self):
        """The cause itself: `def _boot(): ... return _boot_qgis()` hands every caller a truthy object where they expect None-or-a-reason."""
        import os
        import re
        here = os.path.dirname(os.path.abspath(__file__))
        bad = []
        for name in lm.discovered():
            with open(os.path.join(here, name + ".py"), encoding="utf-8") as fh:
                text = fh.read()
            returns_app = re.search(r"def _boot\(\):[^\n]*\n(?:\s+(?:from|import)[^\n]*\n)*\s+return _boot_qgis\(\)", text)
            uses_it_as_a_reason = re.search(r"why = _boot\(\)", text)         # a module that only calls _boot() and ignores the value is not affected
            if returns_app and uses_it_as_a_reason:
                bad.append(name)
            if re.search(r"why = _boot_qgis\(\)", text):             # the same fault written inline, without a wrapper
                bad.append(name)
        self.assertEqual(bad, [])


class TestLiveRegistration(unittest.TestCase):
    def test_every_live_module_runs_or_is_excluded(self):
        names = set(lm.live_module_names())
        for name in lm.discovered():
            self.assertTrue(name in names or name in lm.EXCLUDED, name)

    def test_exclusions_name_real_files_and_give_a_reason(self):
        on_disk = set(lm.discovered())
        for name, reason in lm.EXCLUDED.items():
            self.assertIn(name, on_disk, "stale exclusion: " + name)
            self.assertTrue(reason.strip(), "exclusion without a reason: " + name)

    def test_excluded_modules_do_not_run(self):
        self.assertFalse(set(lm.EXCLUDED) & set(lm.live_module_names()))

    def test_ordered_modules_keep_their_order(self):
        names = lm.live_module_names()
        listed = [n for n in names if n in lm.ORDER]
        self.assertEqual(listed, [n for n in lm.ORDER if n in listed])

    def test_a_new_live_module_is_picked_up_without_editing_a_list(self):
        self.assertIn("test_tool_dispatch_live", lm.live_module_names())

    def test_the_ordered_list_has_no_duplicates(self):
        self.assertEqual(len(lm.ORDER), len(set(lm.ORDER)))


if __name__ == "__main__":
    unittest.main()
