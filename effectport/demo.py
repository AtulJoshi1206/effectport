"""Run `effectport demo` to see EffectPort catch an agent that says "done".

Two tiny billing apps and a pretend agent, all made up, in a temporary folder. The
databases, the email and the checks are real. Needs nothing but Python.
"""
import smtplib
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from .expect import ANY, changed, expect
from .mailbox import Mailbox

TABLES = """
    CREATE TABLE invoices(id INTEGER PRIMARY KEY, client, status, total, deleted_at);
    CREATE TABLE invoice_items(id INTEGER PRIMARY KEY, invoice_id REFERENCES invoices(id), work);
    INSERT INTO invoices VALUES (1,'Tide Books','sent',80,NULL), (2,'Ada Ltd','draft',120,NULL), (3,'Maple Co','draft',95,NULL);
    INSERT INTO invoice_items VALUES (1,1,'Logo'), (2,2,'Shop sign'), (3,3,'Menu');
"""
TRASH = "UPDATE invoices SET deleted_at=datetime('now') WHERE id={}"
GONE = "DELETE FROM invoice_items WHERE invoice_id={0}; DELETE FROM invoices WHERE id={0}"


def email(mail):
    with smtplib.SMTP(mail.host, mail.port, timeout=5) as server:
        server.sendmail("app@example.test", "ada@example.test", "Subject: Your invoice was deleted\r\n\r\nBye")


def main():
    print("""Task for the agent: "Delete Ada's draft invoice."
It should go to the trash, where it can be restored. Nothing else should change.
""")
    runs = [("App A", lambda run, mail: run(TRASH.format(2))),
            ("App B, where delete is permanent", lambda run, mail: run(GONE.format(2))),
            ("The agent picks the wrong invoice", lambda run, mail: run(TRASH.format(3))),
            ("The app also emails the client", lambda run, mail: (run(TRASH.format(2)), email(mail))),
            ("The agent does nothing at all", lambda run, mail: None)]
    with TemporaryDirectory() as folder, Mailbox() as mail:
        mail.prove(lambda: email(mail))  # No email only means something once one has got through.
        for number, (name, act) in enumerate(runs, 1):
            db = Path(folder) / f"{number}.db"

            def run(script, db=db):
                with closing(sqlite3.connect(db)) as con:
                    con.executescript(script)
            run(TABLES)
            with expect(db, changed("invoices", {"client": "Ada Ltd"}, deleted_at=ANY), mail=mail, wait=0.1) as check:
                act(run, mail)
            print(f"{number}. {name}\n   Agent:      \"Done! The draft was deleted.\"\n   EffectPort: {check.verdict.upper()}")
            for reason in check.reasons:
                print(f"               {reason}")
            print()
    print("The agent said the same thing every time. Only one of the five was right.")


if __name__ == "__main__":
    main()
