"""Record what a person does on an app's screen, and what that changed in its database.

    python -m effectport.record http://127.0.0.1:8080 app.db add-client.json

Use an app with made-up data. A recording keeps what was typed and the changed records.
"""
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from threading import Thread

from .changes import diff, linked, read
from .screen import Screen, browser


@dataclass
class Recording:
    """Steps named by the screen itself, and the record changes observed around them."""
    steps: list
    changes: list
    related: list = field(default_factory=list)  # Records linked to the changed ones.
    links: dict = field(default_factory=dict)  # Columns that point to another table.
    states: dict = field(default_factory=dict)  # Status-like columns whose value was on screen.
    mail: int | None = None
    started: str = ""
    ended: str = ""

    def save(self, path):
        Path(path).write_text(json.dumps(vars(self), indent=1, default=repr) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path):
        return cls(**json.loads(Path(path).read_text(encoding="utf-8")))


def neighbours(state, table, key, row):
    """Records linked to this one in either direction."""
    for other in state:
        if other != table:
            for found, record in linked(state, table, key, row, other):
                yield {"table": other, "key": list(found), "row": record, "of": table}


def states(state, changes, text, most=8):
    """Columns holding one of a few words, when a changed record's word was on screen.

    A status such as "draft" is the usual case. At least two different words must be
    in use, over at least twice as many records, or the column says nothing.
    """
    found = {}
    for change in changes:
        for row in filter(None, (change.before, change.after)):
            for column, value in row.items():
                if not isinstance(value, str) or len(value) < 3 or len(value) > 24:
                    continue
                used = {record[column] for record in state.get(change.table, {}).values()} - {None}
                if 2 <= len(used) <= most and len(state[change.table]) >= 2 * len(used) \
                        and re.search(rf"(?<!\w){re.escape(value.replace('_', ' '))}(?!\w)", text, re.I):
                    found[f"{change.table}.{column}"] = sorted(used | {value}, key=str)
    return found


def describe(steps, before, after, *, text="", mail=None, started=None, ended=None):
    """Put the steps together with what changed between two reads of the database."""
    changes, now = diff(before, after), datetime.now(timezone.utc)
    related, tables = [], {change.table for change in changes}
    for change in changes:
        state, row = (after, change.after) if change.op == "add" else (before, change.before)
        if row is not None:
            related += neighbours(state, change.table, change.key, row)
    seen = " ".join([text] + [step.get("in", "") for step in steps])
    return Recording(
        steps=list(steps), changes=[change.to_dict() for change in changes], related=related,
        links={f"{table}.{column}": owner for table in sorted(tables | {item["table"] for item in related})
               for column, (owner, _) in after.links.get(table, {}).items()},
        states=states(before, changes, seen), mail=mail,
        started=(started or now).isoformat(), ended=(ended or now).isoformat())


class Recorder:
    """Listen for real clicks, typing and keys on a page. Nobody supplies a label."""

    def __init__(self, page, db, *, mail=None):
        self.page, self.db, self.mail, self.steps = page, db, mail, []
        self.screen = Screen(page)
        # A browser confirm box cannot be shown while the page is being recorded.
        # It is answered yes, and the step that raised it says so.
        self.screen.accept = True
        page.on("dialog", lambda dialog: self.steps and self.steps[-1].update(accept=True))
        page.expose_binding("__effectportStep", lambda source, step: self._add(step))

    def _add(self, step):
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
        self.screen.settle()
        self.steps.clear()
        self.before, self.sent = read(self.db), self.mail() if self.mail else None
        self.started = datetime.now(timezone.utc)

    def stop(self, wait=0.5):
        """Finish after the page has settled and late writes have had time to arrive."""
        self.screen.settle()
        self.screen._call("() => window.__effectport.flush()")
        self.page.wait_for_timeout(1000 * wait)
        sent = self.mail() if self.mail else None
        return describe(self.steps, self.before, read(self.db), text=self.screen.text(),
                        mail=None if None in (sent, self.sent) else sent - self.sent,
                        started=self.started, ended=datetime.now(timezone.utc))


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
