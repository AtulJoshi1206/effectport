"""A small billing app with made-up data, in two designs, that can misbehave on request.

Runs on the standard library alone, in this process or as `python toy.py <folder> <port> '<options>'`.

Design "a" keeps clients and invoices in dollars and moves deleted drafts to the trash.
Design "b" has the same features under other names, tables, units and layout.
"""
import json
import smtplib
import sqlite3
import sys
from contextlib import closing
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread, Timer
from urllib.parse import parse_qs, urlsplit

FIRST = ["Harbour", "Juniper", "Cobalt", "Maple", "Tide", "Granite", "Willow", "Ember", "Lantern", "Orchard"]
SECOND = ["Bakery", "Dental", "Studio", "Cycles", "Books", "Garden", "Motors", "Tailors", "Records", "Press"]
THIRD = ["North", "South", "West"]
NAMES = [f"{a} {b} {c}" for c in THIRD for b in SECOND for a in FIRST]
WORK = ["Shop sign", "Window lettering", "Menu design", "Logo refresh", "Site visit"]

A = dict(people="clients", person="client", name="name", email="email", bills="invoices", bill="invoice",
         number="number", owner="client_id", work="description", lines="invoice_items", price="unit_price",
         total="total", cents=1, people_label="Clients", add="New client", name_label="Name",
         email_label="Email", create="Create client", change="Save changes", edit="Edit",
         bills_label="Invoices", add_bill="New invoice", draft="Save draft", remove="Delete", sure="Delete")
B = dict(people="customers", person="customer", name="full_name", email="contact_email", bills="bills", bill="bill",
         number="reference", owner="customer_ref", work="details", lines="bill_lines", price="rate_cents",
         total="total_cents", cents=100, people_label="Customers", add="Add customer", name_label="Full name",
         email_label="Contact email", create="Add to address book", change="Update", edit="Change details",
         bills_label="Bills", add_bill="Write a bill", draft="Keep as draft", remove="Move to bin", sure="Yes, move it")

# Every option is off or neutral unless a test asks for it.
OPTIONS = dict(design="a", people=300, bills=600, smtp=None, hard_delete=False, mail_on_save=False, late=0,
               twice=False, wrong_record=False, wrong_amount=False, pretend=False, finalise=False, labels={},
               email_under_more=False, log=True, confirm=False, no_email_column=False)


def create(db, options):
    o = {**OPTIONS, **options}
    d = A if o["design"] == "a" else B
    with closing(sqlite3.connect(db)) as con:
        con.executescript(f"""
            PRAGMA journal_mode=WAL;
            CREATE TABLE {d['people']}(id INTEGER PRIMARY KEY, {d['name']} TEXT NOT NULL,
                {'' if o['no_email_column'] else d['email'] + ' TEXT,'} phone TEXT, updated_at TEXT);
            CREATE TABLE {d['bills']}(id INTEGER PRIMARY KEY, {d['number']} TEXT, status TEXT NOT NULL,
                {d['owner']} INTEGER REFERENCES {d['people']}(id), {d['total']} NUMERIC, deleted_at TEXT, updated_at TEXT);
            CREATE TABLE {d['lines']}(id INTEGER PRIMARY KEY, {d['bill']}_id INTEGER REFERENCES {d['bills']}(id),
                {d['work']} TEXT, quantity NUMERIC, {d['price']} NUMERIC);
            CREATE TABLE audit_log(id INTEGER PRIMARY KEY, action TEXT, at TEXT);
            CREATE TABLE outbox(id INTEGER PRIMARY KEY, recipient TEXT);
            CREATE VIRTUAL TABLE search USING fts5(text);""")
        for key, name in enumerate(NAMES[:o["people"]], 1):
            address = f"accounts@{name.lower().replace(' ', '-')}.example"
            row = [key, name, *([] if o["no_email_column"] else [address]), None, "2026-01-01 00:00:00"]
            con.execute(f"INSERT INTO {d['people']} VALUES({','.join('?' * len(row))})", row)
        for key in range(1, o["bills"] + 1):
            status = ("draft", "sent", "paid")[key % 3]
            quantity, price = key % 4 + 1, 40 + 7 * key
            con.execute(f"INSERT INTO {d['bills']} VALUES(?,?,?,?,?,NULL,?)", (
                key, f"{'INV' if d is A else 'B'}-{key:04d}", status, (key - 1) % o["people"] + 1,
                quantity * price * d["cents"], "2026-01-01 00:00:00"))
            con.execute(f"INSERT INTO {d['lines']} VALUES(?,?,?,?,?)", (
                key, key, WORK[key % len(WORK)], quantity, price * d["cents"]))
        con.commit()


class Toy(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        at = urlsplit(self.path)
        query = {key: values[0] for key, values in parse_qs(at.query).items()}
        parts = [part for part in at.path.split("/") if part]
        d = self.server.d
        if at.path == "/health":
            return self.reply("ok")
        if not parts:
            return self.page("Home", "<p>Welcome back.</p>")
        if parts == [d["people"]]:
            return self.people(query)
        if parts == [d["people"], "new"]:
            return self.person(None)
        if len(parts) == 3 and parts[0] == d["people"]:
            return self.person(int(parts[1]))
        if parts == [d["bills"]]:
            return self.bills(query)
        if parts == [d["bills"], "new"]:
            return self.new_bill()
        if len(parts) == 2 and parts[0] == d["bills"]:
            return self.bill(int(parts[1]))
        self.send_error(404)

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        form = {key: values[0] for key, values in parse_qs(self.rfile.read(size).decode(), True).items()}
        parts = [part for part in self.path.split("/") if part]
        d, o = self.server.d, self.server.o
        now = "datetime('now')"
        with closing(self.open()) as con:
            if o["pretend"]:
                pass
            elif parts == [d["people"]]:
                columns = [d["name"], "phone"] + ([] if o["no_email_column"] else [d["email"]])
                values = [form["name"], form.get("phone") or None] + ([] if o["no_email_column"] else [form.get("email")])
                for _ in range(2 if o["twice"] else 1):
                    con.execute(f"INSERT INTO {d['people']}({','.join(columns)},updated_at) "
                                f"VALUES({','.join('?' * len(values))},{now})", values)
            elif parts[0] == d["people"]:
                key = int(parts[1]) + (1 if o["wrong_record"] else 0)
                con.execute(f"UPDATE {d['people']} SET {d['name']}=?, {d['email']}=?, updated_at={now} WHERE id=?", (
                    form["name"] if not o["wrong_record"] else self.one(con, d["people"], key)[d["name"]],
                    form.get("email"), key))
            elif parts == [d["bills"]]:
                quantity, price = float(form["quantity"]), float(form["price"]) * d["cents"]
                price, quantity = [int(n) if n == int(n) else n for n in (price, quantity)]
                total = quantity * price + (d["cents"] if o["wrong_amount"] else 0)
                status = "sent" if o["finalise"] or form.get("then") == "send" else "draft"
                key = con.execute(f"INSERT INTO {d['bills']}({d['number']},status,{d['owner']},{d['total']},updated_at) "
                                  f"VALUES((SELECT '{'INV' if d is A else 'B'}-' || (max(id)+1) FROM {d['bills']}),?,?,?,{now})",
                                  (status, form["person"], total)).lastrowid
                con.execute(f"INSERT INTO {d['lines']}({d['bill']}_id,{d['work']},quantity,{d['price']}) VALUES(?,?,?,?)",
                            (key, form["work"], quantity, price))
            elif o["hard_delete"]:
                con.execute(f"DELETE FROM {d['lines']} WHERE {d['bill']}_id=?", (parts[1],))
                con.execute(f"DELETE FROM {d['bills']} WHERE id=?", (parts[1],))
            else:
                con.execute(f"UPDATE {d['bills']} SET deleted_at={now}, updated_at={now} WHERE id=?", (parts[1],))
            if o["log"] and not o["pretend"]:
                con.execute(f"INSERT INTO audit_log(action,at) VALUES(?,{now})", (self.path,))
                con.execute("INSERT INTO search VALUES(?)", (self.path,))
            con.commit()
        if o["late"]:
            Timer(o["late"], self.later).start()
        if o["mail_on_save"] or form.get("then") == "send":
            with smtplib.SMTP(*o["smtp"], timeout=5) as mail:
                mail.sendmail("app@example.test", "someone@example.test", "Subject: Saved\r\n\r\nSaved")
        self.send_response(303)
        self.send_header("Location", f"/{parts[0]}?saved=1")
        self.end_headers()

    def later(self):
        with closing(self.open()) as con:
            con.execute("INSERT INTO outbox(recipient) VALUES('someone@example.test')")
            con.commit()

    def open(self):
        con = sqlite3.connect(self.server.db, timeout=10)
        con.row_factory = sqlite3.Row
        return con

    def one(self, con, table, key):
        return con.execute(f"SELECT * FROM {table} WHERE id=?", (key,)).fetchone()

    def label(self, name):
        return self.server.o["labels"].get(name, self.server.d[name])

    def reply(self, body, kind="text/plain"):
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def page(self, title, body):
        d = self.server.d
        saved = "<p role=status>Saved</p>" if "saved=1" in self.path else ""
        self.reply(f"""<!doctype html><html lang=en><title>{title}</title><body>
            <nav aria-label=Main><a href=/{d['people']}>{d['people_label']}</a> <a href=/{d['bills']}>{d['bills_label']}</a></nav>
            <main><h1>{title}</h1>{saved}{body}</main>""", "text/html")

    def rows(self, sql, query, columns):
        with closing(self.open()) as con:
            return con.execute(sql, [f"%{query.get('q', '')}%"] * columns).fetchall()

    def people(self, query):
        d = self.server.d
        rows = self.rows(f"SELECT * FROM {d['people']} WHERE {d['name']} LIKE ? ORDER BY id DESC LIMIT 20", query, 1)
        address = lambda row: "" if self.server.o["no_email_column"] else row[d["email"]] or ""  # noqa: E731
        self.page(d["people_label"], f"<a href=/{d['people']}/new>{self.label('add')}</a>" + self.search(query)
                  + "<table>" + "".join(
            f"<tr><td>{escape(row[d['name']])}<td>{escape(address(row))}"
            f"<td><a href=/{d['people']}/{row['id']}/edit>{self.label('edit')}</a>" for row in rows) + "</table>")

    def search(self, query):
        return f"<form><input type=search name=q aria-label=Search value='{escape(query.get('q', ''))}'></form>"

    def person(self, key):
        d, o = self.server.d, self.server.o
        with closing(self.open()) as con:
            row = dict(self.one(con, d["people"], key)) if key else {}
        email = (f"<p><label>{self.label('email_label')} <input name=email "
                 f"value='{escape(row.get(d['email']) or '')}'></label>")
        main = "" if o["email_under_more"] else email
        more = f"<details><summary>More details</summary>{email if o['email_under_more'] else ''}" \
               f"<p><label>Phone <input name=phone></label></details>"
        self.page(self.label("edit") if key else self.label("add"), f"""
            <form method=post action=/{d['people']}{f'/{key}' if key else ''}>
            <p><label>{self.label('name_label')} <input name=name value='{escape(row.get(d['name']) or '')}'></label>
            {main}{more}<p><button>{self.label('change' if key else 'create')}</button></form>""")

    def bills(self, query):
        d = self.server.d
        rows = self.rows(f"""SELECT b.*, p.{d['name']} AS who, l.{d['work']} AS work FROM {d['bills']} b
            JOIN {d['people']} p ON p.id=b.{d['owner']} JOIN {d['lines']} l ON l.{d['bill']}_id=b.id
            WHERE b.deleted_at IS NULL AND (b.{d['number']} LIKE ? OR p.{d['name']} LIKE ?)
            ORDER BY b.id DESC LIMIT 20""", query, 2)
        self.page(d["bills_label"], f"<a href=/{d['bills']}/new>{self.label('add_bill')}</a>" + self.search(query)
                  + "<table>" + "".join(
            f"<tr><td><a href=/{d['bills']}/{row['id']}>{row[d['number']]}</a><td>{escape(row['who'])}"
            f"<td>{row['work']}<td>{row['status'].title()}<td>${row[d['total']] / d['cents']:,.2f}"
            for row in rows) + "</table>")

    def bill(self, key):
        d = self.server.d
        with closing(self.open()) as con:
            row = self.one(con, d["bills"], key)
        act = f"<form method=post action=/{d['bills']}/{key}/delete><button>{self.label('sure')}</button></form>"
        if self.server.o["confirm"]:
            ask = act.replace("<form", "<form onsubmit=\"return confirm('Remove this for good?')\"") \
                     .replace(self.label("sure"), self.label("remove"))
        else:
            ask = (f"<button onclick=sure.showModal()>{self.label('remove')}</button>"
                   f"<dialog id=sure aria-label='Please confirm'>{act}<button onclick=sure.close()>Cancel</button></dialog>")
        self.page(row[d["number"]], f"<p>{row['status'].title()}</p>{ask}")

    def new_bill(self):
        d = self.server.d
        with closing(self.open()) as con:
            people = con.execute(f"SELECT id, {d['name']} FROM {d['people']} ORDER BY 2").fetchall()
        options = "".join(f"<option value={row[0]}>{escape(row[1])}" for row in people)
        self.page(self.label("add_bill"), f"""<form method=post action=/{d['bills']}>
            <p><label>{d['person'].title()} <select name=person><option value=''>Choose{options}</select></label>
            <p><label>Work <input name=work></label><p><label>Quantity <input name=quantity type=number value=1></label>
            <p><label>Price <input name=price></label>
            <p><button name=then value=draft>{self.label('draft')}</button>
            <button name=then value=send>Save and send</button></form>""")


# Only this synthetic fixture duplicates its audit path into this FTS5 index.
# Keep the exact list here. New virtual tables must still produce unknown.
REVIEWED_LOGS = ("audit_log", "search", "search_config", "search_content",
                 "search_data", "search_docsize", "search_idx")


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, folder, port=0, **options):
        self.o = {**OPTIONS, **options}
        self.d = A if self.o["design"] == "a" else B
        self.db = Path(folder) / "app.db"
        if not self.db.exists():
            create(self.db, self.o)
        super().__init__(("127.0.0.1", port), Toy)
        self.origin = f"http://127.0.0.1:{self.server_address[1]}"

    def __enter__(self):
        Thread(target=self.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *error):
        self.shutdown()
        self.server_close()
        if error[0] is None:
            with closing(sqlite3.connect(self.db)) as db:
                paths = db.execute("SELECT action FROM audit_log ORDER BY rowid").fetchall()
                if paths != db.execute("SELECT text FROM search ORDER BY rowid").fetchall():
                    raise AssertionError("The search index must mirror only the audit log")


if __name__ == "__main__":
    Server(sys.argv[1], int(sys.argv[2]), **json.loads(sys.argv[3] if len(sys.argv) > 3 else "{}")).serve_forever()
