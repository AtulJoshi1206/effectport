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
