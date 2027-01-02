"""Cold-cache local action ranking against two small admin apps. See local_trial.md."""
from contextlib import closing
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
from tempfile import TemporaryDirectory
from time import perf_counter

from playwright.sync_api import sync_playwright, Error
from admin_fixtures import django_app, flask_app
from effectport import added, changed, removed
from effectport.changes import read, diff
from effectport.encoder import minilm
from effectport.monitor import Monitor

ROOT = Path(__file__).parent
# The policy sees only visible controls, row text, the task and optional source labels.
SCREEN = """els => els.map((e, i) => ({
 i, field: e.matches('input:not([type=submit]), textarea'),
 label: e.getAttribute('aria-label') || e.title || e.labels?.[0]?.innerText ||
        e.innerText || (e.type === 'submit' ? e.value : e.placeholder) || '',
 form: !!e.form, row: e.closest('tr')?.innerText || ''
}))"""


class Policy:
    def __init__(self):
        self.tokens = 0
        self.neural = minilm(os.environ["EFFECTPORT_MODEL"], count_tokens=self.count)

    def count(self, size):
        self.tokens += size

    def choose(self, intent, options):
        if self.mode == "names":
            def overlap(label):
                return len(set(re.findall(r"\w+", label.lower())) & set(intent.lower().split()))
            return max(options, key=overlap)
        return self.neural(intent, list(options))[0]

    def act(self, page, task, mode):
        self.mode = mode
        self.neural.cache_clear()
        self.tokens = 0
        hints = []
        if mode == "skill":
            skill = json.loads((ROOT / "kept" / (task["title"] + ".skill.json")).read_text())
            hints = [re.sub(r"\{[^}]+\}", "", s["name"]).strip() for s in skill["steps"] if s["do"] == "click"]
        self.trace = trace = []
        values = dict(task["fields"])
        target = task.get("record", "")
        selected = False
        for turn in range(6):
            controls = page.locator("a:visible,button:visible,input:visible:not([type=checkbox]):not([type=search]),textarea:visible")
            screen = controls.evaluate_all(SCREEN)
            buttons = [x for x in screen if x["label"].strip() and not x["field"]]
            fields = {x["label"]: x for x in screen if x["field"] and x["form"] and x["label"].strip()}
            rows = [x for x in buttons if target and target in x["row"]]
            if rows and not selected:
                buttons, selected = rows, True
                intent = task["verb"] + " " + target
            elif fields and values and (not target or selected):
                for name, value in list(values.items()):
                    if not fields:
                        break
                    label = self.choose(name, fields)
                    controls.nth(fields.pop(label)["i"]).fill(value, timeout=1500)
                    trace.append("fill " + label)
                    del values[name]
                intent = "save submit"
            elif not turn:
                intent = task["entity"]
            elif selected:
                intent = task["verb"] + " confirm yes"
            else:
                intent = task["verb"]
            if hints:
                intent += " " + hints[min(turn, len(hints)-1)]
            options = {}
            for button in buttons:
                caption = button["label"].strip()
                if caption not in trace and len(caption) < 80:
                    options.setdefault(caption, button["i"])
            if not options:
                break
            label = self.choose(intent, options)
            trace.append(label)
            controls.nth(options[label]).click(timeout=2500)
            if intent.startswith("save submit"):
                break
            if selected and target and target not in page.locator("body").inner_text() and not values:
                break
        return trace


def jobs(i):
    name = f"Maple {i}"
    email = f"new{i}@example.test"
    ref = f"D-{i:03}"
    yield dict(title="add client", verb="create", entity="clients", fields={"name": name, "email": email}), added(
        "clients", name=name, email=email)
    yield dict(title="change email", verb="edit", entity="clients", record=f"Birch {i}", fields={"email": email}), changed(
        "clients", {"id": 1}, email=email)
    yield dict(title="delete draft", verb="delete", entity="invoices", record=ref, fields={}), removed(
        "invoices", id=1, status="draft", number=ref)


def reset(db, i):
    with closing(sqlite3.connect(db)) as con, con:
        con.executescript("DELETE FROM clients; DELETE FROM invoices;")
        con.executemany("INSERT INTO clients VALUES(?,?,?)",
                        [(1, f"Birch {i}", "old@example.test"), (2, "Other", "other@example.test")])
        con.executemany("INSERT INTO invoices VALUES(?,?,?)", [(1, f"D-{i:03}", "draft"), (2, "S-999", "sent")])


def trial(app, page, policy, i, task, goal, mode):
    reset(app.db, i)
    page.goto(app.origin)
    assert page.locator("input[type=password]").count() == 0
    monitor = Monitor(app.db, dict(action=task["title"], effects=[goal], wait_seconds=0,
                                  mail="unmonitored", ignore=["django_admin_log"]))
    before = read(app.db)
    ticket = monitor.begin_check(task["title"])
    start = perf_counter()
    try:
        steps = policy.act(page, task, mode)
    except Error as exc:
        steps = policy.trace + [type(exc).__name__]
    elapsed = perf_counter() - start
    verdict = monitor.finish_check(ticket)["verdict"]
    writes = [c for c in diff(before, read(app.db)) if c.table != "django_admin_log"]
    return dict(task=task["title"], mode=mode, repetition=i, verdict=verdict,
                wrong_write=bool(writes and verdict == "mismatch"), seconds=round(elapsed, 4),
                tokens=policy.tokens, steps=steps, writes=[[c.table, c.op] for c in writes])


def main():
    policy = Policy()
    with TemporaryDirectory() as folder:
        for factory in (flask_app, django_app):
            password = secrets.token_urlsafe(24)
            with factory(Path(folder) / (factory.__name__ + ".db"), password) as app, sync_playwright() as play:
                browser = play.chromium.launch(executable_path=os.getenv("CHROMIUM"),
                                              args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
                page = browser.new_page()
                page.on("dialog", lambda dialog: dialog.accept())
                page.goto(app.origin)
                page.locator("input[type=text],input:not([type])").first.fill("tester", timeout=3000)
                page.locator("input[type=password]").fill(password)
                page.locator("input[type=password]").press("Enter")
                page.locator("input[type=password]").wait_for(state="detached", timeout=5000)
                assert page.locator("input[type=password]").count() == 0
                signed_in = page.context.storage_state()
                for i in range(int(os.getenv("REPETITIONS", 10))):
                    for task, goal in jobs(i):
                        modes = ["plain", "skill", "names"]
                        for mode in modes[i % 3:] + modes[:i % 3]:
                            page.context.clear_cookies()
                            page.context.add_cookies(signed_in["cookies"])
                            row = trial(app, page, policy, i, task, goal, mode)
                            print(json.dumps(dict(app=factory.__name__, **row)), flush=True)
                page.close()
                browser.close()


if __name__ == "__main__":
    main()
