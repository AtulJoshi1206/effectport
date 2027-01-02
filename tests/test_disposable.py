import sqlite3
import unittest
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from urllib.request import urlopen

from effectport import CounterPlugin, added, disposable, expect


def run(db, sql):
    with closing(sqlite3.connect(db)) as con:
        con.executescript(sql)


class TestRuns(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "seed.db"
        run(self.db, "CREATE TABLE jobs(id INTEGER PRIMARY KEY, payload)")
        self.task = added("jobs", id=1)
        self.options = dict(wait=0, mail="unmonitored")
        self.write = "INSERT INTO jobs VALUES(1,NULL)"

    def test_wal_and_discard_even_on_error(self):
        with closing(sqlite3.connect(self.db)) as writer:
            writer.executescript("PRAGMA journal_mode=WAL;" + self.write)
            with self.assertRaisesRegex(RuntimeError, "stop"), disposable(self.db) as copy:
                run(copy, "DELETE FROM jobs WHERE id=1; INSERT INTO jobs VALUES(2,NULL)")
                with closing(sqlite3.connect(copy)) as con:
                    self.assertEqual(con.execute("SELECT id FROM jobs").fetchall(), [(2,)])
                raise RuntimeError("stop")
            self.assertFalse(copy.exists())
            self.assertEqual(writer.execute("SELECT id FROM jobs").fetchall(), [(1,)])

    def test_independent_writers(self):
        with disposable(self.db) as first, disposable(self.db) as second:
            with expect(first, self.task, **self.options) as check:
                run(second, self.write)
            self.assertEqual(check.verdict, "mismatch")

    def test_size(self):
        with self.assertRaises(ValueError), disposable(self.db, max_bytes=1):
            self.fail()
        with self.assertRaises(ValueError), expect(self.db, self.task, max_bytes=1):
            self.fail()
        with expect(self.db, self.task, max_bytes=65536, **self.options) as check:
            run(self.db, "INSERT INTO jobs VALUES(1,zeroblob(100000))")
        self.assertEqual(check.verdict, "unknown")

    def test_late_and_missing(self):
        done = Event()

        def save():
            run(self.db, self.write)
            done.set()

        with expect(self.db, self.task, completed=done, **self.options) as check:
            worker = Thread(target=save)
            worker.start()
        worker.join()
        self.assertTrue(check.ok)
        with self.assertRaises(ValueError), expect(self.db, self.task, completed=done):
            self.fail()
        run(self.db, "DELETE FROM jobs")
        with expect(self.db, self.task, completed=Event(), timeout=0, **self.options) as check:
            run(self.db, self.write)
        self.assertEqual(check.verdict, "unknown")

    def test_real_local_http(self):
        events = []

        class Sink(BaseHTTPRequestHandler):
            def do_POST(self):
                events.append(self.path)
                self.send_response(204)
                self.end_headers()

            def log_message(self, *args):
                pass

        with HTTPServer(("127.0.0.1", 0), Sink) as server:
            thread = Thread(target=server.handle_request, daemon=True)
            thread.start()
            counter = CounterPlugin("webhook", lambda: len(events))
            with expect(self.db, self.task, counters=[(counter, 0)], **self.options) as check:
                run(self.db, self.write)
                with urlopen(f"http://127.0.0.1:{server.server_port}/hook", data=b"", timeout=3):
                    pass
            thread.join(3)
            self.assertEqual(check.verdict, "mismatch")
            self.assertIn("counter.webhook", check.report.changed)

    def test_lost_counter(self):
        for end in [0, None, -1, False]:
            counts = iter([2, end])
            counter = CounterPlugin("api", lambda: next(counts))
            with disposable(self.db) as copy, expect(copy, self.task, counters=[(counter, 0)], **self.options) as check:
                run(copy, self.write)
            self.assertEqual(check.verdict, "unknown")
