"""Record four tasks on Invoice Machine, then judge a second run of each with other values.

Usage: python integration/learn.py <folder holding the app checkouts> [folder for the recordings]
"""
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import apps
import demonstrations
from effectport.changes import read
from effectport.mailbox import Mailbox
from effectport.record import Recorder, Recording
from effectport.skill import learn
from effectport.verify import verify

TASKS = {
    "add client": ("add_client", "Northgate Pottery", "hello@northgate.example"),
    "add another client": ("add_client", "Ridge Joinery", "office@ridge.example"),
    "change email": ("change_email", "Willow Studio", "billing@willow.example"),
    "create draft": ("create_draft", "Maple Cycles", "Repaint signboard", "3", "125"),
    "delete draft": ("delete_draft", "20270101-88"),
}

# The same tasks with other values, as the demonstration needs them and as the skill names them.
AGAIN = {
    "add client": (("Fern Optics", "desk@fern.example"),
                   {"clients.business_name": "Fern Optics", "clients.email": "desk@fern.example"}),
    "change email": (("Cobalt Dental", "new@cobalt.example"),
                     {"clients.business_name": "Cobalt Dental", "clients.email": "new@cobalt.example"}),
    "create draft": (("Tide Studio", "Paint van", "4", "210.50"),
                     {"clients.business_name": "Tide Studio", "invoice_items.description": "Paint van",
                      "invoice_items.quantity": "4", "invoice_items.unit_price": "210.50"}),
    "delete draft": ((), {}),
}


def draft(db, place):
    """The number of a recent draft. Numbers start with the day, so they cannot be written down here."""
    import sqlite3
    with sqlite3.connect(f"{Path(db).as_uri()}?mode=ro", uri=True) as con:
        return con.execute("SELECT invoice_number FROM invoices WHERE status='draft' ORDER BY id DESC "
                           "LIMIT 1 OFFSET ?", (place,)).fetchone()[0]


def record(code, filled, folder, title):
    task, *values = TASKS[title]
    with apps.signed_in("machine", code, filled, Path(folder) / title) as (page, db):
        if task == "delete_draft":
            values = [draft(db, 0)]
        recorder = Recorder(page, db)
        recorder.screen.open("/dashboard")
        recorder.start()
        getattr(demonstrations, task)(page, *values)
        return recorder.stop()


def again(code, filled, folder, title, skill):
    """Do a task with other values and judge it by what was learned from the first run."""
    values, inputs = AGAIN[title]
    with Mailbox() as mail, apps.signed_in(
            "machine", code, filled, Path(folder) / f"{title} again", mail=mail) as (page, db):
        if title == "delete draft":
            values = [draft(db, 1)]
            inputs = {"invoices.invoice_number": values[0]}
        page.goto("/dashboard")
        before, sent = read(db), mail()
        getattr(demonstrations, TASKS[title][0])(page, *values)
        page.wait_for_timeout(1500)
        after = read(db)
        count = None if sent is None else mail() - sent
    result = verify(skill, inputs, before, after, mail=count)
    name = list(inputs)[-1]
    other = "1" if "price" in name else "someone else"
    return result, verify(skill, {**inputs, name: other}, before, after, mail=count), verify(
        skill, inputs, before, before, mail=count), count is not None


def main():
    root = Path(sys.argv[1]).resolve()
    with TemporaryDirectory() as work:
        filled = Path(work) / "filled"
        apps.seed("machine", root / "machine", filled)
        start = perf_counter()
        with ThreadPoolExecutor(3) as pool:
            made = dict(zip(TASKS, pool.map(lambda title: record(root / "machine", filled, work, title), TASKS)))
        print(f"{len(made)} recordings in {perf_counter() - start:.1f} s")
        skills = {}
        for title, recording in made.items():
            path = Path(work) / "recording.json"
            recording.save(path)
            skills[title] = learn(Recording.load(path))
            print(f"\n{title}\n{skills[title].describe()}")
            print("changed:", ", ".join(f"{c['op']} {c['table']}" for c in recording.changes), flush=True)
            if len(sys.argv) > 2:
                Path(sys.argv[2]).mkdir(exist_ok=True)
                recording.save(Path(sys.argv[2]) / f"{title}.json")
        if skills["add client"].steps != skills["add another client"].steps:
            raise AssertionError("The same task with other values gave another skill")
        different = [skills[title].steps for title in TASKS if title != "add another client"]
        if any(one == two for i, one in enumerate(different) for two in different[i + 1:]):
            raise AssertionError("Different tasks gave the same skill")
        typed = {value for task, *values in TASKS.values() for value in values if len(value) > 3}
        if any(value in str(skill.steps) for skill in skills.values() for value in typed):
            raise AssertionError("A demonstrated value was left in the steps")
        print("\nSame task, other values: same skill. Different tasks: different skills.\n")
        with ThreadPoolExecutor(2) as pool:
            judged = pool.map(lambda title: again(root / "machine", filled, work, title, skills[title]), AGAIN)
            for title, (right, other, nothing, measured) in zip(AGAIN, judged):
                print(title, "expects:", skills[title].outcome().replace("\n", " "))
                print(f"  done with other values: {right.verdict} {right.reasons()}")
                print(f"  asked for something else: {other.verdict} {other.reasons()}")
                print(f"  nothing was done: {nothing.verdict} {nothing.reasons()}", flush=True)
                gaps = () if measured else ("smtp.added",)
                # Invoice Machine refuses a mail server on this computer. Linux gives it another address.
                if sys.platform.startswith("linux") and not measured:
                    raise AssertionError("Its mail was not measured")
                if (right.report.changed, right.report.unexpected, right.report.unknown) != ((), (), gaps) \
                        or other.verdict != "mismatch" or nothing.verdict != "mismatch":
                    raise AssertionError(title)


if __name__ == "__main__":
    main()
