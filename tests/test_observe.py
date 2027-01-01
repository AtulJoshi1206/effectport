import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from effectport import snapshot


class ObservationTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "invoice #1.db"
        self.run_sql('CREATE TABLE "a""b" (v); CREATE TABLE log (v);')

    def run_sql(self, sql):
        with closing(sqlite3.connect(self.db)) as con:
            con.executescript(sql)

    def test_quoted_names_and_duplicates(self):
        self.run_sql('INSERT INTO "a""b" VALUES (1),(1),(1.0)')
        state = snapshot(self.db, ignore={"log"})
        self.assertEqual(list(state), ['a"b'])
        self.assertEqual(sorted(state['a"b'].values()), [1, 2])

    def test_missing_file(self):
        missing = self.db.with_suffix(".missing")
        with self.assertRaises(FileNotFoundError):
            snapshot(missing)
        self.assertFalse(missing.exists())

    def test_updates_and_table_lifecycle(self):
        from effectport import observe
        self.run_sql("INSERT INTO log VALUES (1),(1)")
        result = observe(self.db, lambda: self.run_sql(
            'UPDATE log SET v=2 WHERE rowid=1; DROP TABLE "a""b"; CREATE TABLE mail(v)'
        ))
        self.assertEqual(result["log.added"], 1)
        self.assertEqual(result["log.removed"], 1)
        self.assertTrue(result['a"b.dropped'])
        self.assertTrue(result["mail.created"])

    def test_action_failure(self):
        from effectport import observe
        with self.assertRaises(ZeroDivisionError):
            observe(self.db, lambda: 1 / 0)

    def test_unlisted_outbox(self):
        from effectport import Action, normalize, observe
        self.run_sql("CREATE TABLE outgoing_mail(id)")
        effects = observe(self.db, lambda: self.run_sql(
            'INSERT INTO "a""b" VALUES (1); INSERT INTO outgoing_mail VALUES (1);'
            'INSERT INTO log VALUES (1)'
        ), ignore=iter(["log"]))
        report = Action("save", {"invoice.added": 1}).check(
            normalize(effects, {'a"b': "invoice"})
        )
        self.assertEqual(report.unexpected, ("outgoing_mail.added",))

    def test_collisions(self):
        from effectport import normalize
        with self.assertRaises(ValueError):
            normalize({"a.added": 1, "b.added": 0}, {"a": "b"})

    def test_mail_capture(self):
        from effectport import Action, observe_with_mail
        goal = Action("save", {"log.added": 1})
        for counts, verdict in [(None, "unknown"), ([1, 1], "match"),
                                ([2, 3], "mismatch"), ([3, 0], "unknown")]:
            reader = iter(counts).__next__ if counts else None
            result = observe_with_mail(
                self.db, lambda: self.run_sql("INSERT INTO log VALUES (1)"), count=reader
            )
            self.assertEqual(goal.check(result).verdict, verdict)

    def test_unreachable_sink(self):
        from effectport import observe_with_mail

        def offline():
            raise ConnectionError()

        self.assertIsNone(observe_with_mail(self.db, lambda: None, count=offline)["smtp.added"])

    def test_different_schemas_share_one_effect(self):
        from effectport import normalize, observe

        for table in ("bills", "invoices"):
            with self.subTest(table=table):
                self.run_sql(f"CREATE TABLE {table}(id)")
                raw = observe(self.db, lambda: self.run_sql(f"INSERT INTO {table} VALUES (1)"))
                result = normalize(raw, {table: "invoice"})
                self.assertEqual(result["invoice.added"], 1)

    def test_ignored_report_and_delayed_mail(self):
        from effectport import Action, normalize, observe_with_mail
        from threading import Timer
        mail = []
        timer = Timer(0.02, lambda: mail.append(1))
        self.addCleanup(timer.join)
        effects = observe_with_mail(self.db, timer.start, count=lambda: len(mail),
                                    ignore=["log"], wait_seconds=0.2)
        report = Action("save", {"smtp.added": 0}).check(normalize(effects, {}))
        self.assertEqual(report.ignored, ("log",))
        self.assertEqual(report.changed, ("smtp.added",))

    def test_fields(self):
        from effectport import read_fields, compare
        self.run_sql("CREATE TABLE docs(id, status, num, amount, currency);"
                     "INSERT INTO docs VALUES (1,'draft','A',100,'USD')")
        fields = {k: k for k in ("status", "num", "amount", "currency")}
        actual = read_fields(self.db, "docs", fields, key="id", identity=1)
        expected = dict(status="draft", num="A", amount=100, currency="USD")
        self.assertEqual(actual, expected)
        for key in fields:
            self.assertEqual(compare(expected, {**actual, key: "wrong"}).changed, (key,))
        missing = read_fields(self.db, "docs", fields, key="id", identity=2)
        self.assertEqual(compare(expected, missing).verdict, "unknown")
        self.run_sql("INSERT INTO docs SELECT * FROM docs")
        with self.assertRaises(ValueError):
            read_fields(self.db, "docs", fields, key="id", identity=1)

    def test_delayed_commit_without_mail_counter(self):
        from effectport import observe_with_mail
        from threading import Timer
        job = Timer(.02, self.run_sql, ["INSERT INTO log VALUES (1)"])
        changes = observe_with_mail(self.db, job.start, wait_seconds=.3)
        job.join()
        self.assertEqual(changes["log.added"], 1)
        self.assertIsNone(changes["smtp.added"])

    def test_guard_before_delete(self):
        from effectport import App
        self.run_sql("CREATE TABLE invoices(id,status,total,currency,number);"
                     "INSERT INTO invoices VALUES(1,'paid',100,'USD','x')")
        app = App(self.db, "node")
        with self.assertRaises(ValueError):
            app.check("delete draft", lambda: self.fail("must not execute"))
