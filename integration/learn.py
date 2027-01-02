"""Record four tasks on Invoice Machine and check what is learned from them.

Usage: python integration/learn.py <folder holding the app checkouts> [folder for the recordings]
"""
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import apps
import demonstrations
from effectport.record import Recorder, Recording
from effectport.skill import learn

TASKS = {
    "add client": ("add_client", "Northgate Pottery", "hello@northgate.example"),
    "add another client": ("add_client", "Ridge Joinery", "office@ridge.example"),
    "change email": ("change_email", "Willow Studio", "billing@willow.example"),
    "create draft": ("create_draft", "Maple Cycles", "Repaint signboard", "3", "125"),
    "delete draft": ("delete_draft", "20270101-88"),
}


def newest_draft(db):
    import sqlite3
    with sqlite3.connect(f"{Path(db).as_uri()}?mode=ro", uri=True) as con:
        return con.execute("SELECT invoice_number FROM invoices WHERE status='draft' ORDER BY id DESC").fetchone()[0]


def record(code, filled, folder, title, *, wrap=()):
    task, *values = TASKS[title]
    with apps.signed_in("machine", code, filled, Path(folder) / title, wrap=wrap) as (page, db):
        if task == "delete_draft":
            values = [newest_draft(db)]
        recorder = Recorder(page, db)
        recorder.screen.open("/dashboard")
        recorder.start()
        getattr(demonstrations, task)(page, *values)
        return recorder.stop()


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
        print("\nSame task, other values: same skill. Different tasks: different skills.")


if __name__ == "__main__":
    main()
