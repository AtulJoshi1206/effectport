"""Turn one recording into a skill: what to do, and what must be true afterwards.

Nothing here knows about any particular app, table or task. The expected result is
worked out from the recorded changes, by asking where each stored value came from.
"""
import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path


@dataclass
class Skill:
    """Steps and effects with the values that vary taken out and named."""
    steps: list
    inputs: dict = field(default_factory=dict)
    effects: list = field(default_factory=list)
    mail: int = 0
    home: dict = field(default_factory=dict)  # How the recorded app stores things.
    unexplained: list = field(default_factory=list)

    def to_dict(self):
        return dict(inputs=self.inputs, steps=self.steps, effects=self.effects, mail=self.mail,
                    home=self.home, unexplained=self.unexplained)

    def save(self, path):
        Path(path).write_text(json.dumps(self.to_dict(), indent=1) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path):
        return cls(**json.loads(Path(path).read_text(encoding="utf-8")))

    def fingerprint(self):
        """Identifies the expected result. Steps can be relearned without changing it."""
        text = json.dumps([self.effects, self.mail], sort_keys=True)
        return hashlib.sha256(text.encode()).hexdigest()

    def describe(self):
        """The steps in words, with inputs in braces."""
        return "\n".join(f"{number}. {words(step)}" for number, step in enumerate(self.steps, 1))

    def outcome(self):
        """The expected result in words."""
        lines = []
        for effect in self.effects:
            line = {"add": "Adds", "update": "Changes", "remove": "Removes"}[effect["op"]]
            line += f" 1 record in {effect['table']}"
            where = [f"{name} is {told(rule)}" for name, rule in effect.get("where", {}).items()]
            if where:
                line += " where " + " and ".join(where)
            made = [f"{name} {told(rule)}" for name, rule in effect.get("set", {}).items()]
            lines.append(line + (": " + ", ".join(made) if made else "") + ".")
        lines.append(f"Sends {self.mail or 'no'} email. Nothing else changes.")
        return "\n".join(lines)


def told(rule):
    """One rule in words."""
    [(kind, detail)] = rule.items()
    if kind == "input":
        return "{" + detail + "}"
    if kind == "product":
        return " x ".join("{" + name + "}" for name in detail)
    return {"is": repr(detail), "marked": "gets a date", "cleared": "is emptied",
            "same_as": f"equals {detail}", "new": f"points to the new record in {detail}",
            "record": "points to the record where " + " and ".join(f"{name} is {{{given}}}" for name, given in detail.items())
            if kind == "record" else ""}[kind]


def words(step):
    text = f"{step['do']} {step.get('role', '')} \"{step.get('name', '')}\"".replace("  ", " ")
    if step["do"] == "press":
        text = f"press {step['key']} in {step.get('role', '')} \"{step.get('name', '')}\""
    if step.get("value"):
        text += f" with {step['value']}"
    if step.get("row"):
        text += " in the row showing " + ", ".join(step["row"])
    if step.get("dialog"):
        text += f" in the dialog \"{step['dialog']}\""
    if step.get("accept"):
        text += " and accept the browser's question"
    return text


def number(value):
    """Read a number the way a person writes one, or None."""
    if isinstance(value, (bool, bytes)) or value is None:
        return None
    try:
        found = Decimal(re.sub(r"[\s$€£,]", "", str(value)))
    except InvalidOperation:
        return None
    return found if found.is_finite() else None


def same(given, stored, times=1):
    """Whether a stored value is the given one, allowing for money kept in cents."""
    if given is None or stored is None or isinstance(stored, bytes):
        return False
    if times == 1 and str(given).strip() == str(stored).strip():
        return True
    left, right = number(given), number(stored)
    # Apps that keep money as floating point store 0.30000000000000004 for 0.3.
    return left is not None and right is not None and abs(left * times - right) < Decimal("0.0000001")


def moment(value):
    """Read a stored time, or None."""
    if isinstance(value, str) and re.match(r"\d{4}-\d\d-\d\d", value):
        try:
            found = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
        return found if found.tzinfo else found.replace(tzinfo=timezone.utc)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        for scale in (1, 1000, 1000000):
            if 1e9 < value / scale < 4e9:
                return datetime.fromtimestamp(value / scale, timezone.utc)
    return None


def recent(value, started, ended):
    """Whether a stored time falls in a period, in any time zone."""
    found = moment(value)
    return found is not None and started - timedelta(hours=26) <= found <= ended + timedelta(hours=26)


def clock(before, after, column=""):
    """Whether a change only moves a "last changed" time forward."""
    old, new = moment(before), moment(after)
    if new is None:
        return False
    return new >= old if old else before is None and re.search(r"updat|modif|edit|last_", column, re.I) is not None


def shown(value, text):
    """Whether clicked text showed this value. Short values would match by chance."""
    if value in (None, "", 0) or isinstance(value, bytes):
        return False
    if isinstance(value, str) and number(value) is None:
        return (len(value.strip()) >= 4 and moment(value) is None
                and re.search(rf"(?<!\w){re.escape(value.strip())}(?!\w)", text) is not None)
    # Amounts count only when written as money, such as $1,250.00.
    amounts = re.findall(r"[$€£]\s?\d[\d,]*\.\d\d(?!\d)", text)
    return any(same(amount, value) or same(amount, value, 100) for amount in amounts)


def _alike(label, column):
    plain = lambda text: re.sub(r"[^a-z]+", " ", text.lower()).strip()  # noqa: E731
    shared = set(plain(label).split()) & set(plain(column).split())
    return len(shared) + SequenceMatcher(None, plain(label), plain(column)).ratio()


class _Learner:
    def __init__(self, recording):
        self.recording = recording
        self.start = moment(recording.started) or datetime.now(timezone.utc)
        self.end = moment(recording.ended) or self.start
        self.inputs, self.named, self.cents = {}, {}, set()
        self.facts = list(self._facts())

    def near(self, change):
        return [item for item in self.recording.related if item["of"] == change["table"]]

    def _facts(self):
        """Values the task touched, as (column, value, how it was used)."""
        for change in self.recording.changes:
            before, after = change["before"] or {}, change["after"] or {}
            for column, value in (after or before).items():
                name = f"{change['table']}.{column}"
                if change["op"] == "remove" or (change["op"] == "update" and value == before.get(column)):
                    yield name, value, "find"
                    continue
                yield name, value, "set"
                if change["op"] == "update":
                    yield name, before.get(column), "find"
        new = {(change["table"], str(change["key"])) for change in self.recording.changes if change["op"] == "add"}
        for item in self.recording.related:
            for column, value in item["row"].items():
                # A record the task created could not have been chosen by it.
                yield f"{item['table']}.{column}", value, "set" if (item["table"], str(item["key"])) in new else "find"

    def _plain(self, names):
        """Leave out copies. An invoice may repeat its client's name, which belongs to the client."""
        tables = {name.split(".", 1)[0] for name in names}
        points = {(column.split(".", 1)[0], owner) for column, owner in self.recording.links.items()}
        return [name for name in names if not any((name.split(".", 1)[0], other) in points for other in tables
                                                  if other != name.split(".", 1)[0])]

    def name(self, value, label):
        """Name a value after the column that holds it, or its label on screen."""
        for name, known in self.named.items():
            if same(known, value) or same(value, known):
                return name
        found = [(name, use, 1 if same(value, stored) else 100) for name, stored, use in self.facts
                 if same(value, stored) or same(value, stored, 100)]
        if number(value) is None:
            plain = self._plain([item[0] for item in found])
            found = [item for item in found if item[0] in plain]
        found.sort(key=lambda item: (-_alike(label, item[0].split(".", 1)[1]), item[2], len(item[0])))
        name, use = found[0][:2] if found else (label or "value", "find")
        base, extra = name, 2
        while name in self.inputs:
            name, extra = f"{base} {extra}", extra + 1
        self.inputs[name] = {"label": label, "example": str(value), "use": use}
        self.named[name] = value
        return name

    def steps(self):
        made = []
        for step in self.recording.steps:
            new = {key: step[key] for key in ("do", "role", "name", "key", "accept") if key in step}
            if "value" in step:
                new["value"] = "{" + self.name(step["value"], step.get("name", "")) + "}"
            elif step.get("secret"):
                new["value"] = "{password}"
            place = step.get("in", "")
            row = re.match(r'row "(.*?)"(?: in |$)', place)
            dialog = re.search(r'dialog "(.*?)"$', place)
            if dialog:
                new["dialog"] = dialog[1]
            if step["do"] in ("click", "press"):
                self._pick(step, new, row[1] if row else "")
            made.append(new)
        return made

    def _pick(self, step, new, row):
        """A chosen record shows up as its own values in what was clicked."""
        seen = {}
        for name, value, use in self.facts:
            # A state such as "sent" says what a record is like, not which one it is.
            if use == "find" and name not in self.recording.states and (
                    shown(value, step.get("name", "")) or shown(value, row)):
                seen.setdefault(str(value), (value, []))[1].append(name)
        for value, names in seen.values():
            # Several columns can hold one value. The shortest name is the plainest.
            plain = min(self._plain(names) if number(value) is None else names, key=len)
            self.name(value, plain.split(".", 1)[1].replace("_", " "))
        for name, value in sorted(self.named.items(), key=lambda item: -len(str(item[1]))):
            if isinstance(value, str) and len(value.strip()) >= 4 and "{" + name + "}" not in new.get("name", ""):
                new["name"] = re.sub(rf"(?<!\w){re.escape(value.strip())}(?!\w)",
                                     lambda _: "{" + name + "}", new.get("name", ""))
        listed = ["{" + name + "}" for name, value in self.named.items() if row and shown(value, row)]
        if listed:
            new["row"] = listed

    # What the task led to.

    def source(self, column, value):
        """Where a stored value came from: an input, or two inputs multiplied."""
        if value is None or isinstance(value, bytes):
            return None
        for times in (1, 100):
            for name, given in self.named.items():
                small = number(given) is not None and len(str(given)) < 3
                # Small numbers turn up everywhere, so only their own column counts.
                if same(given, value, times) and (not small or name == column):
                    if times == 100:
                        self.cents.add(column)
                    return {"input": name}
        amounts = [(name, number(given)) for name, given in self.named.items() if number(given) is not None]
        for times in (1, 100):
            for (one, left), (two, right) in combinations(amounts, 2):
                if abs(number(value) or 0) >= 10 and same(left * right, value, times):
                    if times == 100:
                        self.cents.add(column)
                    return {"product": [one, two]}
        return None

    def effects(self):
        """Keep what the inputs explain. List the rest instead of guessing."""
        found, spare = [], []
        new = {(change["table"], tuple(change["key"])) for change in self.recording.changes if change["op"] == "add"}
        for change in self.recording.changes:
            table, before, after = change["table"], change["before"], change["after"]
            if change["op"] not in ("add", "update", "remove"):
                spare.append(f"{table} ({change['op']})")
                continue
            effect, used = {"op": change["op"], "table": table}, False
            if change["op"] != "add":
                effect["where"] = self._where(change)
                used = any("input" in rule for rule in effect["where"].values())
            effect["set"], left = {}, []
            for column, value in (after or {}).items():
                name = f"{table}.{column}"
                if value is None and change["op"] == "add":
                    continue
                if change["op"] == "update" and (value == before[column] or clock(before[column], value, column)):
                    continue
                rule = self.source(name, value) or self._other(change, column, value, new)
                if rule:
                    effect["set"][name] = rule
                    used = used or bool(rule.keys() & {"input", "product", "record"})
                else:
                    left.append(name)
            if not used:
                spare.append(f"{table} ({change['op']})")
                continue
            if change["op"] == "add":
                spare += left
            elif left:
                # Part of the outcome, but nothing explains the value.
                effect["also"] = left
            found.append(effect)
        return found, sorted(set(spare))

    def _other(self, change, column, value, new):
        """Explanations that do not involve an input."""
        table, name = change["table"], f"{change['table']}.{column}"
        owner = self.recording.links.get(name)
        for item in self.near(change) if owner else ():
            if item["table"] == owner and tuple(item["key"]) == (value,):
                if (owner, (value,)) in new:
                    return {"new": owner}
                chosen = {f"{owner}.{key}": given for key, held in item["row"].items()
                          for given, example in self.named.items() if same(example, held) and number(held) is None}
                if chosen:
                    return {"record": chosen}
        if change["op"] == "add":
            return {"is": value} if name in self.recording.states else None
        if change["before"][column] is None and recent(value, self.start, self.end):
            return {"marked": True}
        if value is None:
            return {"cleared": True}
        if isinstance(value, str) and len(value) <= 24 and not re.search(r"\d", value):
            return {"is": value}
        for other, stored in change["after"].items():
            if other != column and number(value) and same(value, stored) and stored == change["before"][other]:
                return {"same_as": f"{table}.{other}"}
        return None

    def _where(self, change):
        """How the record was chosen: by values that were named, and the state it was in."""
        where = {}
        rows = [(change["table"], change["before"])] + [(item["table"], item["row"]) for item in self.near(change)]
        for name, given in self.named.items():
            table, _, column = name.partition(".")
            held = [row[column] for owner, row in rows if owner == table and column in row]
            if any(same(given, value) for value in held):
                where[name] = {"input": name}
            elif any(same(given, value, 100) for value in held):
                where[name] = {"input": name}
                self.cents.add(name)
        for column, value in change["before"].items():
            if f"{change['table']}.{column}" in self.recording.states:
                where[f"{change['table']}.{column}"] = {"is": value}
        return where


def learn(recording):
    """Name what varies and work out what the task leads to.

    A typed value or a picked record becomes an input, named by the column that
    holds it. Effects are the record changes that the inputs explain. Changes they
    do not explain are listed in `unexplained` for a person to read.
    """
    learner = _Learner(recording)
    steps = learner.steps()
    effects, spare = learner.effects()
    kept = {effect["table"] for effect in effects}
    log = sorted({item.split(" (")[0] for item in spare if " (" in item} - kept)
    return Skill(steps=steps, inputs=learner.inputs, effects=effects, mail=recording.mail or 0,
                 home={"cents": sorted(learner.cents), "log": log}, unexplained=spare)
