import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from effectport.monitor import Monitor


class MonitorTests(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.db = Path(root.name)/"app.db"
        self.con = sqlite3.connect(self.db)
        self.addCleanup(self.con.close)
        self.con.executescript("CREATE TABLE clients(id INTEGER PRIMARY KEY, name, email);"
                               "INSERT INTO clients VALUES(1,'One','old');")
        self.goal = dict(action="add", table="clients", op="add", after={"name":"Two"},
                         mail="unmonitored", wait_seconds=0)
        self.watch = Monitor(self.db, self.goal)

    def test_no_op_and_replay(self):
        with self.assertRaises(ValueError):
            self.watch.begin_check("invented")
        ticket = self.watch.begin_check("add")
        with self.assertRaises(ValueError):
            self.watch.begin_check("add")
        with self.assertRaises(ValueError):
            self.watch.finish_check("fake")
        self.assertEqual(self.watch.finish_check(ticket)["verdict"], "mismatch")
        with self.assertRaises(ValueError):
            self.watch.finish_check(ticket)

    def test_extra_changes(self):
        ticket = self.watch.begin_check("add")
        self.con.executescript("INSERT INTO clients(name) VALUES('Two'); DELETE FROM clients WHERE id=1")
        self.assertEqual(self.watch.finish_check(ticket)["verdict"], "mismatch")

    def test_update_preservation(self):
        watch = Monitor(self.db, dict(self.goal, op="update", before={"id":1}, after={"email":"new"}))
        ticket = watch.begin_check("add")
        self.con.executescript("UPDATE clients SET email='new',name='wrong'")
        self.assertEqual(watch.finish_check(ticket)["verdict"], "mismatch")

    def test_failed_read_consumes_ticket(self):
        ticket = self.watch.begin_check("add")
        self.con.close()
        self.db.rename(self.db.with_suffix(".bak"))
        self.assertEqual(self.watch.finish_check(ticket)["verdict"], "unknown")
        with self.assertRaises(ValueError):
            self.watch.finish_check(ticket)

    def test_missing_column(self):
        goal = dict(self.goal, after={"absent":"required"})
        watch = Monitor(self.db, goal)
        ticket = watch.begin_check("add")
        self.con.executescript("INSERT INTO clients(name) VALUES('Two')")
        self.assertEqual(watch.finish_check(ticket)["verdict"], "unknown")


class RoutineTests(unittest.TestCase):
    """What a correct app also writes must not raise an alarm. What it hides must."""

    def setUp(self):
        from toy import create
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.db = Path(root.name) / "app.db"
        create(self.db, {})  # 300 clients and 600 invoices.
        self.ignore = ["search"] + ["search_" + part for part in ("content", "data", "idx", "docsize", "config")]

    def check(self, sql, **contract):
        watch = Monitor(self.db, {"action": "do", "ignore": self.ignore, "mail": "unmonitored",
                                  "wait_seconds": 0, **contract})
        ticket = watch.begin_check("do")
        con = sqlite3.connect(self.db)
        con.executescript(sql)
        con.close()
        return watch.finish_check(ticket)

    EDIT = dict(table="clients", op="update", before={"name": "Juniper Bakery North"}, after={"email": "n@x.example"})

    def test_last_changed_time(self):
        result = self.check("UPDATE clients SET email='n@x.example', updated_at=datetime('now') WHERE id=2", **self.EDIT)
        self.assertEqual(result["verdict"], "match")
        self.assertIn("clients.updated_at", result["ignored"])

    def test_other_records_that_were_only_touched(self):
        result = self.check("UPDATE clients SET email='n@x.example' WHERE id=2;"
                            "UPDATE clients SET updated_at=datetime('now') WHERE id=3", **self.EDIT)
        self.assertEqual(result["verdict"], "match")

    def test_time_that_goes_back_or_means_something(self):
        for extra, name in [("updated_at='2001-01-01 00:00:00'", "updated_at"), ("phone='5550147'", "phone")]:
            with self.subTest(extra=extra):
                result = self.check(f"UPDATE clients SET email='{name}@x.example', {extra} WHERE id=2",
                                    **{**self.EDIT, "after": {"email": f"{name}@x.example"}})
                self.assertEqual(result["unexpected"], ("changed." + name,))

    def test_hidden_deletion_is_not_a_routine_time(self):
        goal = dict(table="invoices", op="update", before={"number": "INV-0003"}, after={"status": "sent"})
        result = self.check("UPDATE invoices SET status='sent', deleted_at=datetime('now') WHERE id=3", **goal)
        self.assertEqual(result["unexpected"], ("changed.deleted_at",))

    DRAFT = dict(effects=[
        dict(table="invoices", op="add", after={"status": "draft", "total": 375}),
        dict(table="invoice_items", op="add", after={"description": "Paint", "quantity": 3})])
    BILL = "INSERT INTO invoices(id,number,status,client_id,total) VALUES(900,'INV-900','{}',2,375);"
    LINE = "INSERT INTO invoice_items(invoice_id,description,quantity) VALUES({},'Paint',3);"

    def test_invoice_with_its_line(self):
        for sql, verdict, where in [
                (self.BILL.format("draft") + self.LINE.format(900), "match", None),
                (self.LINE.format(900) + self.BILL.format("draft"), "match", None),
                (self.BILL.format("draft") + self.LINE.format(1), "mismatch", "2.invoice_items.linked"),
                (self.BILL.format("draft") + self.LINE.format("NULL"), "mismatch", "2.invoice_items.linked"),
                (self.BILL.format("sent") + self.LINE.format(900), "mismatch", "1.invoices.after.status"),
                (self.BILL.format("draft"), "mismatch", "changes"),
                (self.BILL.format("draft") + self.LINE.format(900) * 2, "mismatch", "changes")]:
            with self.subTest(sql=sql):
                self.setUp()
                result = self.check(sql, **self.DRAFT)
                self.assertEqual(result["verdict"], verdict, result)
                self.assertEqual(result["changed"], (where,) if where else ())

    def test_decimal_and_binary_columns(self):
        for stored, wanted, verdict in [("375.0", 375, "match"), ("375.5", "375.5", "match"), ("375.5", 375, "mismatch"),
                                        ("X'00'", 375, "mismatch")]:
            with self.subTest(stored=stored):
                con = sqlite3.connect(self.db)
                con.executescript("CREATE TABLE IF NOT EXISTS bills(id INTEGER PRIMARY KEY, total REAL)")
                con.close()
                result = self.check(f"INSERT INTO bills(total) VALUES({stored})",
                                    table="bills", op="add", after={"total": wanted})
                self.assertEqual(result["verdict"], verdict)

    def test_tables_that_declare_no_link_are_unknown(self):
        goal = dict(effects=[dict(table="clients", op="add", after={"name": "Two"}),
                             dict(table="outbox", op="add", after={"recipient": "x"})])
        result = self.check("INSERT INTO clients(name) VALUES('Two'); INSERT INTO outbox(recipient) VALUES('x')", **goal)
        self.assertEqual(result["verdict"], "unknown")

    def test_bad_contracts(self):
        one = self.DRAFT["effects"][0]
        for contract in [dict(effects=[]), dict(effects=[one] * 7), dict(effects=[one], table="clients"),
                         dict(effects=[dict(one, op="guess")]), dict(effects="invoices"), dict(effects=[None]),
                         dict(effects=[one], ignore=["invoices"])]:
            with self.subTest(contract=contract), self.assertRaises(ValueError):
                Monitor(self.db, {"action": "do", **contract})


class MailTests(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.db = Path(root.name) / "app.db"
        con = sqlite3.connect(self.db)
        con.executescript("CREATE TABLE clients(id INTEGER PRIMARY KEY, name)")
        con.close()
        self.goal = dict(action="add", table="clients", op="add", after={"name": "Two"}, wait_seconds=0)

    def insert(self):
        con = sqlite3.connect(self.db)
        con.executescript("INSERT INTO clients(name) VALUES('Two')")
        con.close()

    def check(self, server, act, **contract):
        watch = Monitor(self.db, {**self.goal, **contract}, server)
        ticket = watch.begin_check("add")
        act()
        return watch.finish_check(ticket)

    @staticmethod
    def send(mail):
        import smtplib
        with smtplib.SMTP(mail.host, mail.port, timeout=5) as client:
            client.sendmail("a@example.test", "b@example.test", "Subject: x\r\n\r\nx")

    def test_without_a_mail_server(self):
        self.assertEqual(self.check(None, self.insert)["unknown"], ("mail",))
        result = self.check(None, self.insert, mail="unmonitored")
        self.assertEqual((result["verdict"], result["ignored"]), ("match", ("mail",)))

    def test_silence_counts_only_after_a_message_has_arrived(self):
        from effectport.mailbox import Mailbox

        def both():
            self.insert()
            self.send(mail)
        with Mailbox() as mail:
            self.assertEqual(self.check(mail, self.insert)["unknown"], ("mail",))
            self.assertEqual(self.check(mail, both)["changed"], ("mail",))  # A message is evidence by itself.
            self.assertEqual(self.check(mail, self.insert)["verdict"], "match")
            self.assertEqual(self.check(mail, both)["changed"], ("mail",))
            self.assertEqual(self.check(mail, both, mail=1)["verdict"], "match")
            self.assertEqual(self.check(mail, self.insert, mail=1)["changed"], ("mail",))

    def test_late_save_and_late_message(self):
        from threading import Timer
        from effectport.mailbox import Mailbox

        def later(act):
            self.insert()
            timer = Timer(0.1, act)
            timer.start()
            self.addCleanup(timer.join)
        with Mailbox() as mail:
            self.send(mail)
            self.assertEqual(self.check(mail, lambda: later(self.insert), wait_seconds=0.5)["changed"], ("changes",))
            self.assertEqual(self.check(mail, lambda: later(lambda: self.send(mail)), wait_seconds=0.5)["changed"], ("mail",))

    def test_bad_settings(self):
        from effectport.mailbox import Mailbox
        for extra in [dict(mail=-1), dict(mail="none"), dict(mail=True), dict(wait_seconds=-1), dict(wait_seconds=61),
                      dict(wait_seconds=True), dict(wait_seconds="1")]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                Monitor(self.db, {**self.goal, **extra})
        with Mailbox() as mail, self.assertRaises(ValueError):
            Monitor(self.db, {**self.goal, "mail": "unmonitored"}, mail)


class ClockTests(unittest.TestCase):
    """Only a column that is purely an edit time may move without being reported."""

    def test_names(self):
        from effectport.times import clock
        old, new = "2026-01-01 00:00:00", "2026-01-02 00:00:00"
        for name in ("updated_at", "updatedAt", "last_updated", "modified", "modified_on", "date_modified",
                     "last_modified_date", "edited_at", "lastEditedAt", "changed_at", "update_time"):
            self.assertTrue(clock(old, new, name) and clock(None, new, name), name)
            self.assertFalse(clock(new, old, name), name)
        for name in ("last_reminder_sent_at", "credited_at", "exchanged_at", "last_paid_at", "last_login", "deleted_at",
                     "sent_at", "due_date", "status_changed_at", "price_updated_at", "last_name", "updated_by", "at"):
            self.assertFalse(clock(old, new, name) or clock(None, new, name), name)
