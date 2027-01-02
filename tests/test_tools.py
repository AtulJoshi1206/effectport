import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock
from effectport import browser, desktop


class Interfaces(unittest.TestCase):
    def test_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            a, b = Path(folder)/"a", Path(folder)/"b"
            a.write_text('{"item": 1}')
            for value, code in [(1,0),(0,1),(None,3)]:
                b.write_text(json.dumps({"item":value}))
                proc = subprocess.run([sys.executable, "-m", "effectport.tools", a, b],
                                      capture_output=True, text=True)
                self.assertEqual(proc.returncode, code, proc.stderr)
                self.assertIn("verdict", json.loads(proc.stdout))
            b.write_text("bad json")
            proc = subprocess.run([sys.executable, "-m", "effectport.tools", a, b],
                                  capture_output=True)
            self.assertEqual(proc.returncode, 2)

    def test_desktop(self):
        session = Mock()
        item = Mock(text="draft")
        item.is_displayed.return_value = True
        session.find_elements.side_effect = [[item], [], [item,item]]
        for expected in ["draft", None, None]:
            result = desktop(session, {"status": ("accessibility id","status")})
            self.assertEqual(result["status"], expected)

    def test_browser(self):
        page = Mock()
        target = page.locator.return_value
        target.count.side_effect = [1, 0, 2]
        target.inner_text.return_value = "Draft"
        for expected in ["Draft", None, None]:
            self.assertEqual(browser(page, {"status":"#s"})["status"], expected)

    def test_embedding_cache(self):
        from effectport.models import embedding_ranker
        model = Mock(side_effect=lambda s: (1,0) if s=="status" else (0,1))
        rank = embedding_ranker(model)
        for _ in range(4):
            self.assertEqual(rank("status", ["cost","status"]), ["status","cost"])
        self.assertEqual(model.call_count, 2)
        with self.assertRaises(ValueError):
            embedding_ranker(lambda s:[0])("name",["a"])

    def test_provider_rankers(self):
        from effectport.models import openai_ranker, gemini_ranker
        from types import SimpleNamespace as Response

        for build in (openai_ranker, gemini_ranker):
            client = Mock()
            def response(*, model, **kwargs):
                self.assertEqual(model, "example")
                text = kwargs["input" if build is openai_ranker else "contents"]
                vector = [1, 0] if text == "total cents" else [0, 1]
                return Response(data=[Response(embedding=vector)],
                                embeddings=[Response(values=vector)])
            client.embeddings.create.side_effect = response
            client.models.embed_content.side_effect = response
            rank = build(client, model="example")
            for _ in range(2):
                self.assertEqual(rank("total_cents", ["name", "total_cents"])[0], "total_cents")
            self.assertEqual(len(client.mock_calls), 2)

    def test_checked_insert_evidence(self):
        from effectport.tools import check_insert
        contract = {"table":"contacts", "fields":{"name":"Ada"}}
        change = {"op":"add", "table":"contacts", "after":{"name":"Ada"}}
        for mail, verdict in [(None, "unknown"), (1, "mismatch"), (0, "match")]:
            result = check_insert(contract, {"changes":[change], "mail":mail})
            self.assertEqual(result["verdict"], verdict)
        for bad in [{"changes":[{}]}, {"changes":[change], "mail":False}, {}]:
            with self.assertRaises(ValueError):
                check_insert(contract, bad)
