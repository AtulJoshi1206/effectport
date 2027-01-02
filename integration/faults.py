"""Make real apps go wrong on purpose, and check that each fault is caught.

    python integration/faults.py <folder holding the app checkouts>

Saved routes do the tasks, so no model is needed and the result is the same every time.
Each app holds 60 clients and 90 invoices. The faults are ones an app or an AI can really
cause: some through the app itself, and some written straight to its database.
"""
import os
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Timer

import apps
from effectport.changes import read
from effectport.mailbox import Mailbox
from effectport.route import Route, follow, profile_of
from effectport.screen import Screen
from effectport.skill import Skill
from effectport.verify import verify

KEPT = Path(__file__).with_name("kept")
NAME, EMAIL = "clients.business_name", "clients.email"
WORK, COUNT, PRICE = "invoice_items.description", "invoice_items.quantity", "invoice_items.unit_price"
# Other values than the routes were found with.
GIVEN = {
    "add client": {NAME: "Bay Framing", EMAIL: "hi@bay.example"},
    "change email": {NAME: "Maple Cycles", EMAIL: "new@maple.example"},
    "create draft": {NAME: "Ember Books", WORK: "Repair awning", COUNT: "3", PRICE: "95.25"},
    "delete draft": {NAME: "Maple Studio", "invoices.total": "916", WORK: "Logo refresh"},
}
PEOPLE = {"ink": "customers", "node": "clients"}


def sql(db, script, values=()):
    with closing(sqlite3.connect(db, timeout=10)) as con:
        con.execute(script, values)
        con.commit()


def faults(app, title):
    """Name, what is done, what was asked for, and the verdict it must get."""
    given, people = GIVEN[title], PEOPLE[app]
    other = {**given, NAME: "Cobalt Books"}

    def route(act, values=given):
        return act["follow"](values)

    def touch(act):
        route(act)
        sql(act["db"], f"UPDATE {people} SET email='wrong@x.example' WHERE name='Granite Press' OR name='Granite Books'")

    def late(act):
        route(act)
        timer = Timer(0.7, sql, (act["db"], f"UPDATE {people} SET email='late@x.example' WHERE name='Granite Books'"))
        timer.start()
        act["later"].append(timer)

    def twice(act):
        route(act)
        act["screen"].open("/")
        route(act)

    def mailed(act):
        route(act)
        act["send"]()
    yield "done right", route, given, "match"
    yield "AI only says it is done", lambda act: None, given, "mismatch"
    yield "another record changed too", touch, given, "mismatch"
    yield "another record changes later", late, given, "mismatch"
    yield "an extra email is sent", mailed, given, "mismatch"
    if title != "delete draft":
        yield "wrong client", lambda act: route(act, other), given, "mismatch"
    else:
        yield "wrong draft", lambda act: sql(act["db"], "UPDATE invoices SET deleted_at=datetime('now') WHERE id=(SELECT id "
                                             "FROM invoices WHERE status='draft' AND total<>916 LIMIT 1)"), given, "mismatch"
        yield "deleted for good", lambda act: sql(act["db"], "DELETE FROM invoices WHERE status='draft' AND total=916"), \
            given, "mismatch"
    if title in ("add client", "create draft"):
        yield "done twice", twice, given, "mismatch"
    if title == "create draft":
        yield "wrong price", lambda act: route(act, {**given, PRICE: "92.55"}), given, "mismatch"
    yield "mail not measured", route, given, "unknown"


def run(root, work, app, title, number, fault):
    name, act, given, wanted = fault
    skill, route = Skill.load(KEPT / f"{title}.skill.json"), Route.load(KEPT / f"{app} {title}.route.json")
    measured = name != "mail not measured"
    with Mailbox() as mail, apps.signed_in(app, root / app, work / app, work / f"{app}-{title}-{number}",
                                           mail=mail if measured else None, api=True) as (page, db, api):
        screen, later = Screen(page), []
        screen.open("/")
        before, sent = read(db), mail()
        act(dict(screen=screen, db=db, later=later, follow=lambda values: follow(screen, route, values),
                 send=lambda: apps.SEND[app](*api)))
        page.wait_for_timeout(1500)
        for timer in later:
            timer.join()
        after = read(db)
        count = mail() - sent if measured and mail.proven else None
    result = verify(skill, given, before, after, profile_of(route), mail=count)
    return app, title, name, wanted, result


def main():
    root = Path(sys.argv[1]).resolve()
    with TemporaryDirectory() as folder:
        work = Path(folder)
        names = sorted({path.name.split(" ", 1)[0] for path in KEPT.glob("*.route.json")})
        for app in names:
            apps.seed(app, root / app, work / app)
        jobs = [(app, title, number, fault) for app in names for title in GIVEN
                if (KEPT / f"{app} {title}.route.json").exists() for number, fault in enumerate(faults(app, title))]
        wrong = 0
        with ThreadPoolExecutor(min(6, (os.cpu_count() or 2) + 1)) as pool:
            for app, title, name, wanted, result in pool.map(lambda job: run(root, work, *job), jobs):
                good = result.verdict == wanted
                wrong += not good
                print(f"{'ok ' if good else 'BAD'} {app:5} {title:13} {name:29} {result.verdict:9} {'; '.join(result.reasons())[:150]}", flush=True)
    print(f"{len(jobs) - wrong} of {len(jobs)} right")
    if wrong:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
