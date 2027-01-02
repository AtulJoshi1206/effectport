"""Record what a person does on an app's screen, and what that changed in its database.

    python -m effectport.record http://127.0.0.1:8080 app.db add-client.json

Use an app with made-up data. A recording keeps what was typed and the changed records.
"""
import json
import os
import re
from ._json import loads
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from threading import Thread

from .changes import diff, linked, read
from .screen import Screen, StepError, browser
from .plugins import CounterPlugin
from .private import Guard, sensitive_name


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
    skipped: list[str] = field(default_factory=list)

    def save(self, path):
        # Only this user may read the file. It still holds the records the task changed.
        with open(path, "w", encoding="utf-8", opener=lambda name, flags: os.open(name, flags, 0o600)) as out:
            out.write(json.dumps(vars(self), indent=1, default=repr) + "\n")

    @classmethod
    def load(cls, path):
        data = loads(Path(path).read_text(encoding="utf-8"))
        data.pop("variety", None)  # Saved by earlier versions. Replaced by `states`.
        data.setdefault("skipped", ["<legacy coverage unavailable>"])
        return cls(**data)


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


def describe(steps, before, after, *, text="", mail=None, started=None, ended=None, hidden=()):
    """Put the steps together with what changed between two reads of the database.

    `hidden` holds text typed in password fields, to be blanked wherever it appears.
    """
    changes, now = diff(before, after), datetime.now(timezone.utc)
    related, tables = [], {change.table for change in changes}
    for change in changes:
        state, row = (after, change.after) if change.op == "add" else (before, change.before)
        if row is not None:
            related += neighbours(state, change.table, change.key, row)
    seen = " ".join([text] + [step.get("in", "") for step in steps])
    # Compared first and hidden after, so a changed password is still a change.
    guard = Guard(hidden)

    def keep(table):
        """Columns that link records are needed to follow them, unless they hold a secret."""
        return {name for name in after.links.get(table, {}) if not sensitive_name(name)}
    shown = [dict(change.to_dict(), key=guard.key(change.key, change.before or change.after),
                  before=guard.row(change.before, keep=keep(change.table)),
                  after=guard.row(change.after, change.before, keep(change.table))) for change in changes]
    related = [dict(item, key=guard.key(item["key"], item["row"]), row=guard.row(item["row"], keep=keep(item["table"])))
               for item in related]
    words = {name: values for name, values in states(before, changes, seen).items()
             if not any(guard.private(name.split(".", 1)[1], value) for value in values)}
    return Recording(
        steps=[guard.step(step) for step in steps], changes=shown, related=related, states=words, mail=mail,
        links={f"{table}.{column}": owner for table in sorted(tables | {item["table"] for item in related})
               for column, (owner, _) in after.links.get(table, {}).items()},
        skipped=sorted(set(before.derived) | set(after.derived)),
        started=(started or now).isoformat(), ended=(ended or now).isoformat())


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
        sent = CounterPlugin("smtp", self.mail).sample()
        measured = type(sent) is int and type(self.sent) is int and sent >= self.sent >= 0
        return describe(self.steps, self.before, read(self.db), text=self.screen.text(), hidden=self.hidden,
                        mail=sent - self.sent if measured else None,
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
        recorder.start()
        print("Recording. Do the task once in the browser window. Each step appears here as you do it.\n"
              "When the task is finished and saved, come back here and press Enter.", flush=True)
        told = 0
        while True:
            pressed = []
            waiting = Thread(target=lambda: pressed.append(sys.stdin.readline()), daemon=True)
            waiting.start()
            while waiting.is_alive():
                page.wait_for_timeout(100)
                # The newest step may still be replaced, while a word is being typed.
                told = _tell(recorder.steps[:-1], told, recorder.hidden)
            recording = recorder.stop()
            told = _tell(recording.steps, told)
            if recording.steps and recording.changes:
                break
            if not pressed[0]:
                print("Nothing to save.", file=sys.stderr)
                return 1
            print("Nothing has been recorded yet. Use the browser window that opened, then press Enter here." if not recording.steps
                  else "The app has saved nothing yet. Finish the task, for example with its Save button, then press Enter here.",
                  flush=True)
        recording.save(out)
    print(f"Saved {out}")
    return 0


def _tell(steps, told, hidden=()):
    """Show each step once, so that a person can see the recording is working."""
    guard = Guard(hidden)
    for number, raw in enumerate(steps[told:], told + 1):
        step = guard.step(raw)
        value = "(hidden)" if step.get("secret") else step.get("value", "")
        print(f"  {number}. {step['do']} \"{step.get('name', '')[:60]}\" {value}".rstrip(), flush=True)
    return max(told, len(steps))


if __name__ == "__main__":
    sys.exit(main())
