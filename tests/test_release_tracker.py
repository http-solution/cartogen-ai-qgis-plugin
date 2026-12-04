"""The 1.20 release tracker: valid rows, the Markdown is what the CSV gives, the gate counts only MUST rows, and every row traces to evidence."""
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("release_tracker", ROOT / "tools" / "release_tracker.py")
rt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rt)


class TestTheCommittedTracker(unittest.TestCase):
    def setUp(self):
        self.rows = rt.read_rows()

    def test_every_row_is_valid(self):
        self.assertEqual(rt.problems(self.rows), [])

    def test_the_markdown_is_what_the_csv_gives(self):
        self.assertEqual(rt.MD_PATH.read_text(encoding="utf-8"), rt.render(self.rows), "run: python tools/release_tracker.py render")

    def test_every_open_row_of_the_master_list_is_carried_here_with_its_old_id(self):
        import csv
        with open(ROOT / "docs" / "MASTER_TASK_LIST_2026-10-27.csv", encoding="utf-8") as fh:
            master = list(csv.DictReader(fh))
        carried = {r["old_ids"] for r in self.rows if r["old_ids"]}
        missing = [m["id"] for m in master if not m["status"].startswith("Closed") and m["id"] not in carried]
        self.assertEqual(missing, [], "an open master-list row is not in the release tracker")

    def test_nothing_deferred_is_claimed_as_done_and_nothing_must_is_unbuilt(self):
        for r in self.rows:
            if r["gate"] == "DEFER":
                self.assertNotEqual(r["state"], "Done", r["id"])
            if r["gate"] == "MUST":
                self.assertNotEqual(r["state"], "Not built", r["id"])


class TestTheRules(unittest.TestCase):
    def row(self, **kw):
        base = {"id": "X-1", "workstream": "w", "item": "i", "kind": "Defect", "gate": "MUST", "state": "To do", "owner": "Claude", "next": "n", "evidence": "e", "old_ids": ""}
        base.update(kw)
        return base

    def test_the_gate_lists_only_must_rows_that_are_not_done(self):
        rows = [self.row(id="A", state="Done"), self.row(id="B"), self.row(id="C", gate="DEFER", state="Not built"), self.row(id="D", gate="INFO")]
        self.assertEqual([r["id"] for r in rt.gate_open(rows)], ["B"])

    def test_bad_words_missing_evidence_and_duplicate_ids_are_reported(self):
        found = rt.problems([self.row(gate="SOON"), self.row(state="Maybe"), self.row(evidence=""), self.row(id="X-1")])
        text = "\n".join(found)
        self.assertIn("gate 'SOON'", text)
        self.assertIn("state 'Maybe'", text)
        self.assertIn("evidence is empty", text)
        self.assertIn("used twice", text)

    def test_a_deferred_row_cannot_be_done_and_a_must_row_cannot_be_not_built(self):
        found = "\n".join(rt.problems([self.row(id="A", gate="DEFER", state="Done"), self.row(id="B", state="Not built")]))
        self.assertIn("A: a DEFER row cannot be Done", found)
        self.assertIn("B: a MUST row cannot be 'Not built'", found)


if __name__ == "__main__":
    unittest.main()
