"""LEAD-5: the benchmark table is derived from result files, follows docs/BENCHMARK.md, and the committed table is what the files give."""
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("benchmark_report", ROOT / "tools" / "benchmark_report.py")
br = importlib.util.module_from_spec(spec)
spec.loader.exec_module(br)

FILES = [ROOT / "docs" / "DEF17_tool_choice_claude_cli_2026-12-03.json", ROOT / "docs" / "HT3_two_turn_claude_cli_2026-12-03.json"]


def _file(results, provider="gemini", model="m"):
    fd, name = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"provider": provider, "model": model, "repeats": 2, "results": results}, f)
    return name


class TestBenchmarkReport(unittest.TestCase):
    def test_errors_are_excluded_from_the_score_and_counted(self):
        path = _file([{"row": "A5", "verdict": "pass"}, {"row": "A5", "verdict": "error"}, {"row": "A5", "verdict": "wrong"}])
        lines, counted, passes = br.first_move_table(br.load(path))
        self.assertEqual((counted, passes), (2, 1))
        self.assertIn("| A5 | 1 | 2 | 1 |", lines)

    def test_asked_ok_counts_as_a_pass_and_asked_does_not(self):
        path = _file([{"row": "S5", "verdict": "asked-ok"}, {"row": "A5", "verdict": "asked"}])
        _lines, counted, passes = br.first_move_table(br.load(path))
        self.assertEqual((counted, passes), (2, 1))

    def test_the_second_move_is_reported_separately_never_added(self):
        path = _file([{"row": "C1", "verdict": "wrong", "second_verdict": "pass"}, {"row": "C1", "verdict": "wrong", "second_verdict": "asked"}])
        text = br.render([path])
        self.assertIn("First move: 0 of 2", text)
        self.assertIn("1 of 2 then called a needed tool", text)

    def test_a_native_and_a_cli_path_are_labelled_and_not_pooled(self):
        text = br.render([_file([{"row": "A5", "verdict": "pass"}], provider="gemini"), _file([{"row": "A5", "verdict": "pass"}], provider="claude_cli")])
        self.assertIn("native tool calling", text)
        self.assertIn("CLI bridge", text)
        self.assertIn("not pooled", text)

    def test_a_file_that_is_not_a_result_file_is_refused(self):
        fd, name = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w") as f:
            f.write("[]")
        with self.assertRaises(ValueError):
            br.load(name)

    def test_the_committed_table_is_what_the_files_give(self):
        old = os.getcwd()
        os.chdir(ROOT)                                    # the table names its source files relative to the repo root
        self.addCleanup(os.chdir, old)
        committed = (ROOT / "docs" / "BENCHMARK_RESULTS.md").read_text(encoding="utf-8")
        self.assertEqual(committed, br.render([f"docs/{p.name}" for p in FILES]), "run: python tools/benchmark_report.py <the result files> > docs/BENCHMARK_RESULTS.md")


if __name__ == "__main__":
    unittest.main()
