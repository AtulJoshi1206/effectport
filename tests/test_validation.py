from contextlib import closing
import sqlite3
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

from effectport._json import loads
from effectport.changes import read
from effectport import compare


class Validation(unittest.TestCase):
    def test_json(self):
        for text in ('{"mail": 1, "mail": 0}', '{"nested":{"x":0,"x":1}}', '[NaN]', '[Infinity]'):
            with self.assertRaises(ValueError):
                loads(text)
        with self.assertRaises(ValueError):
            compare({"a":1}, [])

    def test_sqlite_identity(self):
        with TemporaryDirectory() as folder:
            db = Path(folder)/"test.db"
            with closing(sqlite3.connect(db)) as con:
                con.executescript("""
                    CREATE TABLE people(_rowid_, n, twice GENERATED ALWAYS AS (n*2), mail);
                    INSERT INTO people VALUES(0,2,'a'),(0,3,'b');
                """)
                self.assertEqual(read(db)["people"][(2,)]["mail"], "b")
                con.executescript("CREATE TABLE bad(k TEXT PRIMARY KEY); INSERT INTO bad VALUES(NULL),(NULL)")
                with self.assertRaises(ValueError):
                    read(db)
