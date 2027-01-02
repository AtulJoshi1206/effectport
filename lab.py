"""A reproducible, synthetic target app. Never takes a user database."""
import json
from pathlib import Path
import sqlite3
import sys
from contextlib import closing
from tempfile import TemporaryDirectory

from effectport.encoder import minilm
from effectport.skills import learn
from effectport.transfer import adapt

REFERENCE = dict(status="draft", number="B-20", currency="USD", amount=1299, deleted=None)


def setup(db):
    with closing(sqlite3.connect(db)) as con:
        con.executescript("""
            CREATE TABLE bills(pk INTEGER PRIMARY KEY, state, bill_number, currency,
                               amount_due, deleted_at, updated_at);
            CREATE TABLE bill_items(id INTEGER PRIMARY KEY, bill_id);
            INSERT INTO bills VALUES(5,'draft','B-20','USD',1299,NULL,NULL);
            INSERT INTO bill_items VALUES(8,5);
        """)


def mark(db, identity, when="today"):
    with closing(sqlite3.connect(db)) as con, con:
        con.execute("UPDATE bills SET deleted_at=? WHERE pk=?", (when, identity))


def skill():
    source = dict(REFERENCE, id=1, items=1, number="SRC-1")
    return learn({"steps":[{"action":"click","intent":"Trash draft"}]},
                 source, dict(source, deleted="yesterday"), mail_count=0)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        db = Path(tmp) / "target.db"
        setup(db)
        attempts = adapt(skill(), db, minilm(sys.argv[1]), reference=REFERENCE,
                         trial=mark, restore=lambda d,i: mark(d,i,None),
                         count=lambda: 0, output=sys.argv[2])
        print("Verified profile after", attempts, "proposals")
        print(json.loads(Path(sys.argv[2]).read_text()))
