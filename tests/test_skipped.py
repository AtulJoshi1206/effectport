import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
from effectport.record import Recorder, Recording
from effectport.monitor import Monitor
from effectport.replay import verify_insert


class SkippedTests(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name)/"test.db"
        self.con = sqlite3.connect(self.path)
        self.addCleanup(self.con.close)
        self.con.executescript("CREATE TABLE docs(id INTEGER PRIMARY KEY, name);"
                               "CREATE VIRTUAL TABLE outbox USING fts5(body);")
        self.goal = dict(action="save", op="add", table="docs", after={"name":"demo"},
                         mail="unmonitored", wait_seconds=0)

    def insert(self):
        self.con.executescript("INSERT INTO docs(name) VALUES('demo'); INSERT INTO outbox VALUES('queued')")

    def test_unobserved_outbox(self):
        watch = Monitor(self.path, self.goal)
        ticket = watch.begin_check("save")
        self.insert()
        result = watch.finish_check(ticket)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("outbox", result["skipped"])

    def test_saved_recording(self):
        rec = Recorder(Mock(), self.path, mail=lambda:0)
        rec.screen = Mock()
        rec.screen.text.return_value = ""
        rec.start()
        self.insert()
        file = self.path.with_suffix(".json")
        rec.stop(0).save(file)
        evidence = Recording.load(file)
        def report(ignore=()):
            return verify_insert(evidence, "docs", {"name":"demo"}, ignore=ignore)
        self.assertEqual(report().verdict, "unknown")
        self.assertIn("outbox", report().skipped)
        self.assertIn("outbox_content", report().skipped)
        self.assertEqual(report(["outbox"]).verdict, "unknown")
        self.assertEqual(report(report().skipped).verdict, "match")
        self.assertEqual(report(report().skipped).ignored, report().skipped)

    def test_dropped_virtual_table(self):
        watch = Monitor(self.path, self.goal)
        ticket = watch.begin_check("save")
        self.insert()
        self.con.execute("DROP TABLE outbox")
        self.assertEqual(watch.finish_check(ticket)["verdict"], "unknown")

    def test_reviewed_exclusions_and_cli(self):
        from effectport.changes import read
        from effectport.tools import check_insert
        names = list(read(self.path).derived)
        watch = Monitor(self.path, dict(self.goal, ignore=names))
        ticket = watch.begin_check("save")
        self.insert()
        result = watch.finish_check(ticket)
        self.assertEqual(result["verdict"], "match")
        self.assertEqual({*result["skipped"], "mail"}, set(result["ignored"]))
        with self.assertRaises(ValueError):
            Monitor(self.path, dict(self.goal, ignore=["docs"]))
        supplied = dict(mail=0, skipped=names, changes=[
            dict(table="docs", op="add", after={"name":"demo"})])
        self.assertEqual(check_insert(dict(table="docs",fields={"name":"demo"}),
                                      supplied)["verdict"], "unknown")
