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
        self.goal = dict(action="add", table="clients", op="add", after={"name":"Two"})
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
