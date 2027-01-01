"""Two minimal SQLite billing apps. All data stays in a temporary folder."""
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from effectport import Action, normalize, observe


def execute(db, sql):
    with closing(sqlite3.connect(db)) as con:
        con.executescript(sql)


class AppA:
    schema = "CREATE TABLE invoices(id INTEGER, status TEXT)"
    aliases = {"invoices": "invoice"}

    @staticmethod
    def save(db):
        execute(db, "INSERT INTO invoices VALUES (1, 'draft')")


class AppB:
    schema = """
        CREATE TABLE bills(reference TEXT, draft INTEGER);
        CREATE TABLE outgoing_mail(bill TEXT);
    """
    aliases = {"bills": "invoice"}

    @staticmethod
    def save(db):
        execute(db, """
            INSERT INTO bills VALUES ('INV-1', 1);
            INSERT INTO outgoing_mail VALUES ('INV-1');
        """)


def main():
    goal = Action("save", {"invoice.added": 1})
    print("Goal: Add one invoice with no other row changes.")
    with TemporaryDirectory() as folder:
        for app in (AppA, AppB):
            db = Path(folder) / app.__name__
            execute(db, app.schema)
            raw = observe(db, lambda: app.save(db))
            effects = normalize(raw, app.aliases)
            report = goal.check(effects)
            print(app.__name__, report.verdict.upper(), report.unexpected)
        print("Missing invoice evidence:", goal.check({}).verdict.upper())


if __name__ == "__main__":
    main()
