import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = re.compile(r"https://(?:github\.com/AtulJoshi1206/effectport/(?:blob|tree)/main"
                  r"|raw\.githubusercontent\.com/AtulJoshi1206/effectport/main)/(.+)")


class ReadmeTests(unittest.TestCase):
    """PyPI shows this README on its own site, where relative links do not resolve."""

    def test_links(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        links = re.findall(r"\]\(([^)\s]+)\)", text)
        self.assertTrue(links)
        for link in links:
            with self.subTest(link=link):
                self.assertRegex(link, r"^(https://|#)")
                inside = REPO.fullmatch(link)
                if inside:
                    self.assertTrue((ROOT / inside.group(1)).exists())
