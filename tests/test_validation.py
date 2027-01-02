from contextlib import closing
import sqlite3
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

from effectport._json import loads
from effectport.changes import diff, read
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
                # Empty keys cannot tell records apart, so each row keeps its own number.
                con.executescript("CREATE TABLE loose(k TEXT PRIMARY KEY, v); INSERT INTO loose VALUES(NULL,'a'),(NULL,'b'),('x','c')")
                before = read(db)
                self.assertEqual({key: row["v"] for key, row in before["loose"].items()}, {(1,): "a", (2,): "b", (3,): "c"})
                con.executescript("UPDATE loose SET v='changed' WHERE rowid=2; DELETE FROM loose WHERE rowid=1")
                self.assertEqual([(c.op, c.key) for c in diff(before, read(db))], [("remove", (1,)), ("update", (2,))])
                con.executescript("CREATE TABLE pair(a, b, PRIMARY KEY(a, b)); INSERT INTO pair VALUES(1,NULL),(1,NULL)")
                self.assertEqual(len(read(db)["pair"]), 2)
                # With every name for the row number taken, nothing identifies a record.
                con.executescript("CREATE TABLE bad(k TEXT PRIMARY KEY, rowid, oid, _rowid_); INSERT INTO bad VALUES(NULL,1,1,1)")
                with self.assertRaises(ValueError):
                    read(db)
