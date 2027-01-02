"""Compare three ways of doing a learned task in an app it was not learned in.

    python integration/trial.py <folder holding the app checkouts> <new results file> [repeats] ["ink: delete draft" ...]

skill   Claude with the skill      plain   the same Claude, asked in ordinary words
names   the demonstrated steps, followed by matching names, without a model

Needs the Claude Code command line, signed in. Every app runs on a fresh copy of made-up data.
"""
import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from time import perf_counter

import apps
import learn as demonstrated
from effectport import mapping, perform
from effectport.changes import read
from effectport.claude import Claude
from effectport.mailbox import Mailbox
from effectport.screen import Screen
from effectport.skill import learn
from effectport.verify import verify
from referee import problems

NAME, WORK, COUNT, PRICE = ("clients.business_name", "invoice_items.description", "invoice_items.quantity",
                            "invoice_items.unit_price")
# Each task as the skill names its inputs, and as the referee wants it.
TASKS = {
    "add client": ({NAME: "Fern Optics", "clients.email": "desk@fern.example"},
                   dict(client="Fern Optics", email="desk@fern.example")),
    "change email": ({NAME: "Cobalt Dental", "clients.email": "new@cobalt.example"},
                     dict(client="Cobalt Dental", email="new@cobalt.example")),
    "create draft": ({NAME: "Tide Studio", WORK: "Paint van", COUNT: "4", PRICE: "210.50"},
                     dict(client="Tide Studio", work="Paint van", quantity=4.0, price=210.5, total=842)),
    "delete draft": ({NAME: "Orchard Studio", "invoices.total": "542", WORK: "Logo refresh"},
                     dict(client="Orchard Studio", total=542)),
}
# Invoice App deletes a draft for good. The skill was learned where it can be restored, so
# the right verdict there is a mismatch even when the right draft was deleted.
PERMANENT = {("node", "delete draft")}


class NotStarted(Exception):
    """The app or the browser did not come up, so the task was never tried."""


class Trial:
    def __init__(self, root, work, model):
        self.root, self.work, self.model = root, Path(work), model
        self.skills, self.profiles, self.lock, self.count = {}, {}, Lock(), 0

    def prepare(self, targets):
        for name in ("machine", *targets):
            apps.seed(name, self.root / name, self.work / name)
        with ThreadPoolExecutor(2) as pool:
            for title, recording in zip(TASKS, pool.map(lambda title: demonstrated.record(
                    self.root / "machine", self.work / "machine", self.work, title), TASKS)):
                self.skills[title] = learn(recording)
        cost = calls = 0
        for app in targets:
            state = read(self.work / app / "app.db")
            for title, skill in self.skills.items():
                # Settled before anything is done in the app, and the same for every run.
                asked, replies = mapping.ask(skill, state, self.model)
                self.profiles[app, title] = {"skill": asked, "plain": asked, "names": mapping.by_name(skill, state)}
                cost, calls = cost + sum(reply.cost for reply in replies), calls + len(replies)
        return {"calls": calls, "cost": round(cost, 4)}

    def run(self, app, title, arm, turn):
        skill, (inputs, want) = self.skills[title], TASKS[title]
        with self.lock:
            self.count += 1
            folder = self.work / f"run-{self.count}"
        try:
            return self._run(app, title, arm, turn, skill, inputs, want, folder)
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def _run(self, app, title, arm, turn, skill, inputs, want, folder):
        with ExitStack() as stack:
            try:
                mail = stack.enter_context(Mailbox())
                page, db = stack.enter_context(apps.signed_in(app, self.root / app, self.work / app, folder, mail=mail))
                screen = Screen(page)
                screen.open("/")
                before, sent = read(db), mail()
            except Exception as error:
                raise NotStarted(str(error).split("\n")[0][:200]) from None
            if arm == "names":
                done = perform.by_names(screen, skill, inputs)
            else:
                ask = perform.taught if arm == "skill" else perform.request
                done = perform.by_model(screen, self.model, ask(title, skill, inputs), inputs.values())
            page.wait_for_timeout(1000)
            after = read(db)
            count = mail() - sent if mail.proven else None
        result = verify(skill, inputs, before, after, self.profiles[app, title][arm], mail=count)
        wrong = problems(app, title, want, before, after, count)
        right = "match" if not wrong and (app, title) not in PERMANENT else "mismatch"
        extra = [item for item in wrong if "emails" in item or " in " in item and "not" not in item]
        return dict(app=app, task=title, arm=arm, turn=turn, success=not wrong, problems=wrong, verdict=result.verdict,
                    right_verdict=right, reasons=result.reasons(), said=done.said, why=done.why, steps=len(done.steps),
                    wrong_actions=len(done.failed) + len(done.invented) + len(extra), invented=done.invented,
                    failed=done.failed, seconds=round(done.seconds, 1), calls=done.calls, cost=round(done.cost, 5),
                    tokens=done.tokens, route=done.steps)


def summary(rows):
    tried = [row for row in rows if "never_started" not in row]
    lines = ["| Way | Done right | Claimed done but was not | Wrong actions | Median time | Cost per run | Model calls |",
             "|---|---|---|---|---|---|---|"]
    for arm in ("skill", "plain", "names"):
        mine = [row for row in tried if row["arm"] == arm]
        ran = [row for row in mine if "error" not in row]
        if ran:
            times = sorted(row["seconds"] for row in ran)
            lines.append(f"| {arm} | {sum(r['success'] for r in mine)} of {len(mine)} | "
                         f"{sum(r['said'] == 'done' and not r['success'] for r in ran)} | {sum(r['wrong_actions'] for r in ran)} | "
                         f"{times[len(times) // 2]:.0f} s | ${sum(r['cost'] for r in ran) / len(ran):.4f} | "
                         f"{sum(r['calls'] for r in ran) / len(ran):.1f} |")
    judged = [row for row in tried if "error" not in row]
    false = [row for row in judged if row["verdict"] == "match" and row["right_verdict"] != "match"]
    return "\n".join(lines) + (
        f"\n\nVerdict was right in {sum(r['verdict'] == r['right_verdict'] for r in judged)} of {len(judged)} runs. "
        f"False matches: {len(false)}. Broke off while running: {len(tried) - len(judged)}. "
        f"Never started: {len(rows) - len(tried)}. Needed another start: {sum(r['starts'] > 1 for r in tried)}.")


def main(model=None):
    root, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
    repeats, only = int(sys.argv[3]) if len(sys.argv) > 3 else 3, sys.argv[4:]
    if out.exists():
        raise SystemExit(f"{out} already exists")
    model, targets, start = model or Claude(), ("ink", "node"), perf_counter()
    with TemporaryDirectory() as work:
        trial = Trial(root, work, model)
        setup = trial.prepare(targets)
        print(f"learned 4 tasks and mapped {len(targets)} apps in {perf_counter() - start:.0f} s, {setup}", flush=True)
        # Name matching gives the same answer every time, so it runs once.
        jobs = [(app, title, arm, turn) for turn in range(repeats) for title in TASKS for app in targets
                for arm in ("skill", "plain", "names") if (arm != "names" or turn == 0)
                and (not only or f"{app}: {title}" in only)]

        def one(job):
            row = dict(zip(("app", "task", "arm", "turn"), job), starts=0)
            while True:
                row["starts"] += 1
                try:
                    row.update(trial.run(*job))
                except NotStarted as error:
                    if row["starts"] < 3:
                        continue
                    row.update(never_started=str(error))
                except Exception as error:  # It had begun, so it counts as not done.
                    row.update(success=False, error=f"{type(error).__name__}: {error}".split("\n")[0][:300])
                break
            with trial.lock, open(out, "a", encoding="utf-8") as kept:
                kept.write(json.dumps(row) + "\n")
            print(f"{row['app']:5} {row['task']:13} {row['arm']:6} " + (row.get("error") or row.get("never_started") or (
                f"{'done' if row['success'] else 'NOT DONE'}, judged {row['verdict']}"
                f"{'' if row['verdict'] == row['right_verdict'] else ' BUT SHOULD BE ' + row['right_verdict']}, "
                f"{row['seconds']:.0f} s {row['problems'] or ''}")), flush=True)
            return row
        with open(out, "w", encoding="utf-8") as kept:
            kept.write(json.dumps(dict(model=getattr(model, "model", "?"), setup=setup, repeats=repeats)) + "\n")
        with ThreadPoolExecutor(3) as pool:
            rows = list(pool.map(one, jobs))
    print("\n" + summary(rows) + f"\nTotal {perf_counter() - start:.0f} s.")


if __name__ == "__main__":
    main()
