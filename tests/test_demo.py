from pathlib import Path
import subprocess
import sys
import unittest


class DemoTests(unittest.TestCase):
    def test_documented_output(self):
        root = Path(__file__).resolve().parents[1]
        output = subprocess.check_output([sys.executable, str(root / "demo.py")], text=True)
        self.assertIn(output, (root / "README.md").read_text(encoding="utf-8"))
        for verdict in ("MATCH", "MISMATCH", "UNKNOWN"):
            self.assertIn(verdict, output.split())
