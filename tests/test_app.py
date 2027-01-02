import json
import os
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import effectport
from effectport import App

PROFILES = Path(effectport.__file__).with_name("profiles")
TRASH = "UPDATE invoices SET deleted_at='2026-06-01', updated_at='2026-06-01'"


class AppTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.db = self.folder / "test.db"
        self.build()

    def sql(self, script):
        with closing(sqlite3.connect(self.db)) as con:
            con.executescript(script)

    def build(self, rows=True):
        self.db.unlink(missing_ok=True)
        self.sql("CREATE TABLE invoices(id, status, invoice_number, currency, total, deleted_at, updated_at);"
                 "CREATE TABLE invoice_items(id, invoice_id); CREATE TABLE outbox(id)")
        if rows:
            self.sql("INSERT INTO invoices VALUES (1,'draft','D-1','USD',100.0,NULL,NULL);"
                     "INSERT INTO invoice_items VALUES (1,1)")

    def profile(self, edit):
        config = json.loads((PROFILES / "ink.json").read_text(encoding="utf-8"))
        edit(config)
        path = self.folder / "custom.json"
        path.write_text(json.dumps(config), encoding="utf-8")
        return path

    def delete(self, script, profile="ink", count=lambda: 0):
        app = App(self.db, profile, count=count, wait_seconds=0)
        return app.check("delete draft", lambda: self.sql(script))

    def test_soft_delete_matches(self):
        self.assertEqual(self.delete(TRASH).verdict, "match")

    def test_hard_delete(self):
        report = self.delete("DELETE FROM invoices; DELETE FROM invoice_items")
        self.assertEqual(report.changed, ("invoice.added", "retained", "trashed"))
        self.assertEqual(report.unexpected, ("item.removed",))

    def test_action_that_did_nothing(self):
        report = self.delete("SELECT 1")
        self.assertEqual(report.changed, ("invoice.added", "invoice.removed", "trashed"))

    def test_delete_that_also_changes_a_field(self):
        changes = [("amount", "total=0"), ("status", "status='sent'"),
                   ("number", "invoice_number='X'"), ("currency", "currency='EUR'"),
                   ("amount", "total=100")]  # Last one: same number, stored as an integer.
        for field, assignment in changes:
            with self.subTest(assignment=assignment):
                self.build()
                report = self.delete(f"{TRASH}, {assignment}")
                self.assertEqual(report.verdict, "mismatch")
                self.assertEqual(report.unexpected, (field + ".changed",))

    def test_missing_mail_counter(self):
        report = self.delete(TRASH, count=None)
        self.assertEqual((report.verdict, report.unknown), ("unknown", ("smtp.added",)))

    def test_no_deletion_column(self):
        path = self.profile(lambda config: config["fields"].pop("deleted"))
        report = self.delete("UPDATE invoices SET updated_at='2026-06-01'", path)
        self.assertEqual((report.verdict, report.unknown), ("unknown", ("trashed",)))

    def test_units(self):
        self.assertEqual(App(self.db, "ink").values(1)["amount"], 10000)
        cents = self.profile(lambda config: config.update(units="cents"))
        self.sql("UPDATE invoices SET total=10000")
        self.assertEqual(App(self.db, cents).values(1)["amount"], 10000)
        self.sql("UPDATE invoices SET total=100.005")
        with self.assertRaises(ValueError):
            App(self.db, "ink").values(1)

    def save(self, status="draft", profile="ink", extra=""):
        app = App(self.db, profile, count=lambda: 0, wait_seconds=0)
        return app.check("save draft", lambda: self.sql(
            f"INSERT INTO invoices VALUES (2,'{status}','D-2','USD',100.0,NULL,NULL);"
            f"INSERT INTO invoice_items VALUES (2,2); {extra}"))

    def test_save_draft(self):
        self.assertEqual(self.save().verdict, "match")

    def test_save_that_finalises_the_invoice(self):
        for status in ("sent", "paid", "DRAFT"):
            with self.subTest(status=status):
                self.build()
                report = self.save(status)
                self.assertEqual((report.verdict, report.changed), ("mismatch", ("status",)))

    def test_save_without_readable_status(self):
        path = self.profile(lambda config: config["fields"].pop("status"))
        report = self.save("sent", path)
        self.assertEqual((report.verdict, report.unknown), ("unknown", ("status",)))

    def test_duplicate_save(self):
        report = self.save(extra="INSERT INTO invoices VALUES (3,'draft','D-3','USD',100.0,NULL,NULL)")
        self.assertEqual((report.changed, report.unknown), (("invoice.added",), ("status",)))

    def test_profile_must_state_the_saved_status(self):
        path = self.profile(lambda config: config["actions"]["save draft"].pop("status"))
        with self.assertRaises(ValueError):
            App(self.db, path)

    def test_unknown_action_is_refused_before_it_runs(self):
        app = App(self.db, "ink", wait_seconds=0)
        for call in (app.check, app.evidence):
            with self.assertRaises(KeyError):
                call("archive", lambda: self.fail("must not execute"))

    def test_unlisted_write_on_save(self):
        report = self.save(extra="INSERT INTO outbox VALUES (1)")
        self.assertEqual(report.unexpected, ("outbox.added",))

    def test_profile_lookup(self):
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.folder)
        for name in ("ink", "machine", "node"):
            Path(name).write_text("not a profile", encoding="utf-8")
            self.assertEqual(App(self.db, name).table, "invoices")
        renamed = self.profile(lambda config: config.update(key="invoice_number"))
        self.assertEqual(App(self.db, renamed).key, "invoice_number")
        self.assertEqual(App(self.db, "./custom.json").key, "invoice_number")
        for missing in ("unlisted", "missing.json"):
            with self.assertRaises(FileNotFoundError):
                App(self.db, missing)
