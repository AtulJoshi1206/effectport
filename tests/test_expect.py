import sqlite3
import smtplib
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from effectport import ANY, Mailbox, added, changed, expect, removed


class ExpectTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "app.db"
        self.sql("CREATE TABLE clients(id INTEGER PRIMARY KEY, name, email, deleted_at);"
                 "CREATE TABLE notes(id INTEGER PRIMARY KEY, client_id REFERENCES clients(id), text);"
                 "INSERT INTO clients VALUES(1,'Ada','a@x.example',NULL),(2,'Bo','b@x.example','2026-01-01')")

    def sql(self, script):
        with closing(sqlite3.connect(self.db)) as con:
            con.executescript(script)

    def check(self, script, *wanted, mail="unmonitored", **options):
        with expect(self.db, *wanted, mail=mail, wait=0, **options) as check:
            self.sql(script)
        return check

    def test_add_change_remove(self):
        for script, wanted in [("INSERT INTO clients(name) VALUES('Cy')", added("clients", name="Cy")),
                               ("UPDATE clients SET email='n@x.example' WHERE id=1", changed("clients", {"name": "Ada"}, email="n@x.example")),
                               ("DELETE FROM clients WHERE id=2", removed("clients", name="Bo"))]:
            with self.subTest(script=script):
                self.assertTrue(self.check(script, wanted).ok)

    def test_reasons_say_what_happened(self):
        add = added("clients", name="Cy")
        for script, wanted, words in [
                ("SELECT 1", add, "expected 1 change, but what happened was: nothing"),
                ("INSERT INTO clients(name) VALUES('Cy'),('Cy')", add, "added 1 in clients, added 1 in clients"),
                ("INSERT INTO clients(name) VALUES('Sy')", add, "name: expected 'Cy', found 'Sy'"),
                ("UPDATE clients SET email='n' WHERE id=2", changed("clients", {"name": "Ada"}, email="n"), "the wrong record: its name was 'Bo', not 'Ada'"),
                ("UPDATE clients SET email='n', name='X' WHERE id=1", changed("clients", {"id": 1}, email="n"), "name also changed"),
                ("INSERT INTO clients(id,name) VALUES(9,'Cy'); INSERT INTO notes(client_id,text) VALUES(1,'hi')",
                 (add, added("notes", text="hi")), "in notes does not belong")]:
            with self.subTest(script=script):
                self.setUp()
                check = self.check(script, *(wanted if isinstance(wanted, tuple) else (wanted,)))
                self.assertEqual(check.verdict, "mismatch")
                self.assertIn(words, str(check))

    def test_any_means_newly_filled(self):
        trash = "UPDATE clients SET deleted_at='2027-01-02' WHERE id={}"
        self.assertTrue(self.check(trash.format(1), changed("clients", {"name": "Ada"}, deleted_at=ANY)).ok)
        # Bo was in the trash already, so a new date there is not a deletion.
        check = self.check(trash.format(2), changed("clients", {"name": "Bo"}, deleted_at=ANY))
        self.assertEqual(check.verdict, "mismatch")
        self.assertIn("already set before", str(check))

    def test_mail(self):
        add, script = added("clients", name="Cy"), "INSERT INTO clients(name) VALUES('Cy')"
        check = self.check(script, add, mail=None)
        self.assertEqual((check.verdict, check.ok), ("unknown", False))
        self.assertIn("unmonitored", str(check))

        def send():
            with smtplib.SMTP(mail.host, mail.port, timeout=5) as server:
                server.sendmail("a@x.example", "b@x.example", "Subject: x\r\n\r\nx")
        with Mailbox() as mail:
            self.setUp()
            self.assertEqual(self.check(script, add, mail=mail).verdict, "unknown")
            mail.prove(send)
            self.setUp()
            self.assertTrue(self.check(script, add, mail=mail).ok)
            self.setUp()
            with expect(self.db, add, mail=mail, wait=0.2) as check:
                self.sql(script)
                send()
            self.assertIn("expected 0 emails, and 1 were sent", str(check))

    def test_an_error_inside_is_not_hidden(self):
        with self.assertRaises(ZeroDivisionError), expect(self.db, added("clients", name="Cy"), mail="unmonitored") as check:
            1 / 0
        self.assertIsNone(check.verdict)
        self.assertFalse(check.ok)



    def test_missing_and_sensitive_values(self):
        self.sql("ALTER TABLE clients ADD COLUMN api_key")
        result = self.check("UPDATE clients SET api_key='actual-demo' WHERE id=1",
                            changed("clients", {"id": 1}, api_key="expected-demo"))
        self.assertEqual(result.verdict, "mismatch")
        self.assertNotIn("-demo", str(result))
        missing = self.check("INSERT INTO clients(name) VALUES('X')", added("clients", absent=ANY))
        self.assertEqual(missing.verdict, "unknown")

    def test_demo(self):
        import subprocess
        import sys
        output = subprocess.check_output([sys.executable, "-m", "effectport", "demo"], text=True)
        self.assertEqual(output.count("EffectPort: MATCH"), 1)
        self.assertEqual(output.count("EffectPort: MISMATCH"), 4)
        self.assertIn("1 were sent", output)
        self.assertIn("what happened was: nothing", output)
