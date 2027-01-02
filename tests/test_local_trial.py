from pathlib import Path
import json
import unittest

import runpy

ROOT = Path(__file__).resolve().parents[1]
summarize = runpy.run_path(str(ROOT / "integration/local_report.py"))["summarize"]


class LocalReportTests(unittest.TestCase):
    def setUp(self):
        path = ROOT / "integration/results/local-initial.jsonl"
        self.rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def test_published_totals(self):
        result = summarize(self.rows)
        self.assertEqual([(row["matches"], row["wrong_writes"], row["tokens"]) for row in result.values()],
                         [(40, 10, 0), (48, 12, 191616), (60, 0, 190080)])

    def test_missing_duplicate_false_success(self):
        for bad in (self.rows[:-1], self.rows[1:] + self.rows[-1:],
                    [dict(self.rows[0], writes=[], verdict="match", wrong_write=False)] + self.rows[1:]):
            with self.assertRaises(ValueError):
                summarize(bad)
