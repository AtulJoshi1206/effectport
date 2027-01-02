"""Acceptance probes independent of any particular application's schema."""
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from effectport import App, compare, snapshot, read_fields
from effectport.changes import read, diff
from effectport.tools import check_insert


class Evidence(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name)/"fixture.db"

    def sql(self, query):
        with closing(sqlite3.connect(self.db)) as db:
            db.executescript(query)

    def test_non_utf8_text_identity(self):
        self.sql("""CREATE TABLE docs(id BLOB PRIMARY KEY, name);
            INSERT INTO docs VALUES(CAST(x'80ff' AS TEXT),'one'),(x'80ff','two');""")
        before = read(self.db)
        self.assertEqual(len(before["docs"]), 2)
        self.sql("UPDATE docs SET name='changed' WHERE typeof(id)='text'")
        identity = b"\x80\xff".decode(errors="surrogateescape")
        self.assertEqual(read_fields(self.db, "docs", {"name":"name"}, key="id",
                                     identity=identity), {"name":"changed"})
        change, = diff(before, read(self.db))
        self.assertEqual((change.op, change.columns), ("update", ("name",)))

    def test_snapshot_preserves_binary_types(self):
        self.sql("""CREATE TABLE events(msg);
            INSERT INTO events VALUES(CAST(x'81' AS TEXT)),(x'81'),(CAST(x'82' AS TEXT));""")
        self.assertEqual(len(snapshot(self.db)["events"]), 3)

    def test_missing_draft_items(self):
        self.sql("""CREATE TABLE invoices(id, status, invoice_number, currency, total, deleted_at);
            CREATE TABLE invoice_items(id, invoice_id);
            INSERT INTO invoices VALUES(1,'draft','I','USD',120,NULL);""")
        report = App(self.db, "ink", count=lambda: 0, wait_seconds=0).check(
            "delete draft", lambda: self.sql("UPDATE invoices SET deleted_at='today'"))
        self.assertEqual(report.verdict, "unknown")
        self.assertIn("item.present", report.unknown)

    def test_incomplete_evidence(self):
        goal = {"table":"docs","fields":{"name":"One"}}
        self.assertEqual(check_insert(goal, {"changes":None, "mail":0})["verdict"], "unknown")
        self.assertEqual(check_insert(goal, {"changes":None, "mail":1})["verdict"], "mismatch")
        self.assertEqual(check_insert(goal, {"changes":[], "mail":0, "claim":"success"})["verdict"], "mismatch")
        self.assertEqual(compare({"mail":0}, {}).verdict, "unknown")

    def test_orphan_or_absent_item_table(self):
        self.sql("""CREATE TABLE invoices(id, status, invoice_number, currency, total, deleted_at);
            CREATE TABLE invoice_items(id, invoice_id);
            INSERT INTO invoice_items VALUES(1,2);
            INSERT INTO invoices VALUES(1,'draft','I','USD',120,NULL);""")
        for setup in ["", "DROP TABLE invoice_items; UPDATE invoices SET deleted_at=NULL"]:
            with self.subTest(setup=setup):
                self.sql(setup)
                report = App(self.db, "ink", count=lambda: 0, wait_seconds=0).check(
                    "delete draft", lambda: self.sql("UPDATE invoices SET deleted_at='today'"))
                self.assertEqual(report.verdict, "unknown")
