from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from effectport import CounterPlugin, observe_counters, compare


class Counters(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name)/"db"
        with closing(sqlite3.connect(self.db)) as connection:
            connection.execute("CREATE TABLE docs(id)")

    def test_once(self):
        calls = []
        hooks = [CounterPlugin("queue", lambda: len(calls)),
                 CounterPlugin("sms", iter([3, 2]).__next__),
                 CounterPlugin("webhook", None)]
        observed = observe_counters(self.db, lambda: calls.append(1), plugins=hooks)
        self.assertEqual(calls, [1])
        report = compare({"docs.added":0}, observed)
        self.assertEqual(report.unexpected, ("queue.added",))
        self.assertEqual(report.unknown, ("sms.added","webhook.added"))

    def test_collision_rejected_before_action(self):
        for names in [["docs"], ["queue","queue"]]:
            with self.assertRaises(ValueError):
                observe_counters(self.db, lambda: self.fail("should not run"),
                                 plugins=[CounterPlugin(name, None) for name in names])

    def test_disconnected(self):
        def offline():
            raise ConnectionError
        for read in [offline, lambda: True, lambda: -1]:
            self.assertIsNone(CounterPlugin("counter", read).sample())
