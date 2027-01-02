"""Turn trial runs into saved routes, one for each app and task.

    python integration/keep.py <folder holding the app checkouts> <results of trial.py>

A route is kept only if its run was a match and it then works by itself, without a model, in
freshly filled copies of the app: once with the same values, and once with others. Otherwise
it might only work because its record happened to be on the first page.
"""
import json
import sys
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

import apps
import learn as demonstrated
from effectport import mapping
from effectport.changes import read
from effectport.claude import Claude
from effectport.mailbox import Mailbox
from effectport.route import Broken, Route, follow, generalise
from effectport.screen import Screen
from effectport.skill import learn
from effectport.verify import Profile, verify
from faults import GIVEN
from trial import TASKS

KEPT = Path(__file__).with_name("kept")


def works(root, filled, folder, app, skill, route, inputs):
    """Whether a route does its task in a fresh app, or why not."""
    with Mailbox() as mail, apps.signed_in(app, root / app, filled, folder, mail=mail) as (page, db):
        screen = Screen(page)
        screen.open("/")
        before, sent = read(db), mail()
        try:
            follow(screen, route, inputs)
        except Broken as error:
            return str(error)
        page.wait_for_timeout(1000)
        result = verify(skill, inputs, before, read(db), Profile(**route.profile), mail=mail() - sent if mail.proven else None)
    return True if result.verdict == "match" else "; ".join(result.reasons())


def main():
    root, rows = Path(sys.argv[1]).resolve(), [json.loads(line) for line in open(sys.argv[2], encoding="utf-8")][1:]
    KEPT.mkdir(exist_ok=True)
    with TemporaryDirectory() as folder:
        work = Path(folder)
        for app in ("machine", "ink", "node"):
            apps.seed(app, root / app, work / app)
        for title, (inputs, _) in TASKS.items():
            skill = learn(demonstrated.record(root / "machine", work / "machine", work, title))
            skill.save(KEPT / f"{title}.skill.json")
            for app in ("ink", "node"):
                if (KEPT / f"{app} {title}.route.json").exists():
                    continue
                good = [row for row in rows if row["app"] == app and row["task"] == title and row.get("verdict") == "match"]
                profile = asdict(mapping.ask(skill, read(work / app / "app.db"), Claude())[0]) if good else None
                outcome = "no run was a match, so nothing is kept"
                for number, row in enumerate(sorted(good, key=lambda row: len(row["route"]))):
                    route = Route(generalise(row["route"], inputs), profile, skill.fingerprint())
                    for turn, values in enumerate((inputs, GIVEN[title])):
                        outcome = works(root, work / app, work / f"{app}-{title}-{number}-{turn}", app, skill, route, values)
                        if outcome is not True:
                            break
                    if outcome is True:
                        route.save(KEPT / f"{app} {title}.route.json")
                        outcome = f"kept, {len(route.steps)} steps, after {number + 1} tried"
                        break
                print(f"{app:5} {title:13} {outcome}", flush=True)


if __name__ == "__main__":
    main()
