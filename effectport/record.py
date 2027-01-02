"""Record what a person does on an app's screen, and what that changed in its database.

    python -m effectport.record http://127.0.0.1:8080 app.db add-client.json

Use an app with made-up data. A recording keeps what was typed and the changed records.
"""
import json
import os
from ._json import loads
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from threading import Thread

from .changes import diff, read
from .screen import Screen, StepError, browser
from .plugins import CounterPlugin
from .private import Guard, sensitive_name


@dataclass
class Recording:
    """Steps named by the screen itself, and the record changes observed around them."""
    steps: list
    changes: list
    related: list = field(default_factory=list)  # Records linked to the changed ones.
    variety: dict = field(default_factory=dict)  # Columns that hold one of a few values.
    mail: int | None = None
    started: str = ""
    ended: str = ""
    skipped: list[str] = field(default_factory=list)

    def save(self, path):
        # Only this user may read the file. It still holds the records the task changed.
        with open(path, "w", encoding="utf-8", opener=lambda name, flags: os.open(name, flags, 0o600)) as out:
            out.write(json.dumps(vars(self), indent=1, default=repr) + "\n")

    @classmethod
    def load(cls, path):
        data = loads(Path(path).read_text(encoding="utf-8"))
        data.setdefault("skipped", ["<legacy coverage unavailable>"])
        return cls(**data)


def neighbours(state, table, key, row):
    """Records this one points to, and records that point to it."""
    for column, (other, target) in state.links.get(table, {}).items():
        for found, parent in state.get(other, {}).items():
            if row.get(column) is not None and (parent.get(target) if target else found[0]) == row[column]:
                yield {"table": other, "key": list(found), "row": parent, "of": table, "link": column, "way": "parent"}
    for other, links in state.links.items():
        for column, (owner, target) in links.items():
            if owner != table or other == table:
                continue
            for found, child in state.get(other, {}).items():
                if child.get(column) is not None and child[column] == (row.get(target) if target else key[0]):
                    yield {"table": other, "key": list(found), "row": child, "of": table, "link": column, "way": "child"}


def variety(state, tables, most=8):
    """Columns with two to eight distinct values over at least twice as many records."""
    found = {}
    for table in tables:
        rows = list(state.get(table, {}).values())
        for column in rows[0] if rows else ():
            values = {(type(row[column]).__name__, row[column]) for row in rows if row[column] is not None}
            if 2 <= len(values) <= most and len(rows) >= 2 * len(values):
                found[f"{table}.{column}"] = sorted((value for _, value in values), key=repr)
    return found


class Recorder:
    """Listen for real clicks, typing and keys on a page. Nobody supplies a label."""

    def __init__(self, page, db, *, mail=None, accept_confirmations=False):
        self.page, self.db, self.mail, self.steps, self.hidden = page, db, mail, [], set()
        self.screen = Screen(page)
        self.screen.accept = accept_confirmations
        if accept_confirmations:
            page.on("dialog", lambda dialog: dialog.type == "confirm" and self.steps
                    and self.steps[-1].update(accept=True))
        page.expose_binding("__effectportStep", lambda source, step: self._add(step))

    def _add(self, step):
        if step.get("hide"):
            self.hidden.add(step["hide"])
        elif step["do"] in ("fill", "select") and step.get("value") and sensitive_name(step.get("name", "")):
            self.hidden.add(step["value"])
        kept = {key: step[key] for key in ("do", "role", "name", "in", "value", "key", "secret", "page")
                if step.get(key) not in (None, "")}
        # A click reports what a field contained. Only typing and choosing set a value.
        if step["do"] not in ("fill", "select"):
            kept.pop("value", None)
        # Typing in a list picks several options on the way. Only the last one stands.
        elif self.steps and all(self.steps[-1].get(key) == kept.get(key) for key in ("do", "role", "name", "in", "page")):
            self.steps.pop()
        self.steps.append(kept)

    def start(self):
        if not self.screen.settle():
            raise StepError("Page did not settle before recording")
        self.steps.clear()
        self.hidden.clear()
        self.before, self.sent = read(self.db), CounterPlugin("smtp", self.mail).sample()
        self.started = datetime.now(timezone.utc)

    def stop(self, wait=0.5):
        """Finish after the page has settled and late writes have had time to arrive."""
        if not self.screen.settle():
            raise StepError("Page did not settle after recording")
        self.screen._call("() => window.__effectport.flush()")
        self.page.wait_for_timeout(1000 * wait)
        after = read(self.db)
        changes = diff(self.before, after)
        related = []
        for change in changes:
            state, row = (after, change.after) if change.op == "add" else (self.before, change.before)
            if row is not None:
                related += neighbours(state, change.table, change.key, row)
        # Compared first and hidden after, so a changed password is still a change.
        guard, keep = Guard(self.hidden), self._kept(after)
        shown = [dict(change.to_dict(), key=guard.key(change.key, change.before or change.after),
                      before=guard.row(change.before, keep=keep(change.table)),
                      after=guard.row(change.after, change.before, keep(change.table))) for change in changes]
        for item in related:
            item["key"] = guard.key(item["key"], item["row"])
            item["row"] = guard.row(item["row"], keep=keep(item["table"]))
        words = {name: values for name, values in variety(self.before, sorted({c.table for c in changes})).items()
                 if not any(guard.private(name.split(".", 1)[1], value) for value in values)}
        sent = CounterPlugin("smtp", self.mail).sample()
        measured = type(sent) is int and type(self.sent) is int and sent >= self.sent >= 0
        return Recording(
            skipped=sorted(set(self.before.derived) | set(after.derived)),
            steps=[guard.step(step) for step in self.steps], changes=shown, related=related, variety=words,
            mail=sent - self.sent if measured else None,
            started=self.started.isoformat(), ended=datetime.now(timezone.utc).isoformat())

    @staticmethod
    def _kept(state):
        """Columns that link records are needed to follow them, and hold no secret of their own."""
        return lambda table: {name for name in state.links.get(table, {}) if not sensitive_name(name)}


def main(arguments=None):
    arguments = sys.argv[1:] if arguments is None else arguments
    if len(arguments) != 3:
        print("Usage: python -m effectport.record <address> <database> <new file>", file=sys.stderr)
        return 2
    address, db, out = arguments
    if Path(out).exists():
        print(f"{out} already exists", file=sys.stderr)
        return 2
    with browser(address, headless=False) as page:
        recorder = Recorder(page, db)
        recorder.screen.open(address)
        for message, finish in (("Go to where the task starts, then press Enter here.", recorder.start),
                                ("Do the task once, then press Enter here.", lambda: recorder.stop().save(out))):
            print(message)
            waiting = Thread(target=sys.stdin.readline, daemon=True)
            waiting.start()
            while waiting.is_alive():
                page.wait_for_timeout(100)
            finish()
    print(f"Saved {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
