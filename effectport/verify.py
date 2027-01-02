"""Compare what a run changed with what the demonstration led to.

Only the database and the mail count are read. What the person, script or AI
says about the run is never used.
"""
import json
import re
from dataclasses import dataclass, field

from .changes import diff, linked
from .core import Report, compare
from .observe import Effects
from .skill import number, same
from .times import clock

PAST = {"add": "added", "update": "updated", "remove": "removed"}
EMPTY = (None, "", 0, False)


@dataclass
class Profile:
    """Where an app keeps what a skill talks about. Names on the left are the skill's."""
    tables: dict = field(default_factory=dict)
    columns: dict = field(default_factory=dict)
    cents: list = field(default_factory=list)
    words: dict = field(default_factory=dict)
    log: list = field(default_factory=list)  # Tables that only keep a record of activity.

    @classmethod
    def home(cls, skill):
        """The app the skill was recorded in, where every name means itself."""
        tables, columns = places(skill)
        return cls({name: name for name in tables}, {name: name for name in columns},
                   skill.home.get("cents", []), {}, skill.home.get("log", []))


def places(skill):
    """Every table and column the expected result talks about."""
    tables, columns = [], []
    for effect in skill.effects:
        tables.append(effect["table"])
        for name, rule in [*effect.get("where", {}).items(), *effect.get("set", {}).items()]:
            if not rule.keys() & {"new", "record"}:
                columns.append(name)
            columns += list(rule.get("record", ())) + ([rule["same_as"]] if "same_as" in rule else [])
        columns += effect.get("also", [])
    tables += [name.split(".", 1)[0] for name in columns]
    return list(dict.fromkeys(tables)), list(dict.fromkeys(columns))


@dataclass(frozen=True)
class Result:
    report: Report
    expected: dict
    observed: dict
    notes: dict = field(default_factory=dict)

    @property
    def verdict(self):
        return self.report.verdict

    def reasons(self):
        """Every difference and every gap, in words."""
        lines = [f"{name}: expected {self.expected[name]!r}, found {self.observed.get(name)!r}"
                 for name in self.report.changed]
        lines += [f"{name}: {self.observed[name]!r} was not expected" for name in self.report.unexpected]
        lines += [f"{name}: {self.notes.get(name, 'no evidence')}" for name in self.report.unknown]
        return lines


def plain(value, times=1):
    """A stored value in a form that can be compared and shown."""
    if value is None or isinstance(value, bool):
        return value
    found = number(value)
    if found is not None:
        return format((found / times).normalize(), "f")
    return str(value).strip()


class _Run:
    def __init__(self, skill, inputs, before, after, profile):
        self.skill, self.inputs, self.before, self.after, self.profile = skill, inputs, before, after, profile
        self.expected, self.observed, self.notes = {}, {}, {}
        self.entries = []  # (expression, name, expected, observed, was it stored anywhere)
        self.ignored = set()
        self.changes = diff(before, after)
        self.added = {(change.table, change.key) for change in self.changes if change.op == "add"}

    def given(self, name):
        value = self.inputs.get(name)
        return None if value in (None, "") else str(value)

    def times(self, name):
        return 100 if name in self.profile.cents else 1

    def held(self, state, table, key, row, name):
        """Values of a named column in this record or in the records linked to it."""
        place = self.profile.columns.get(name)
        if not place:
            return None
        other, column = place.split(".", 1)
        return [record.get(column) for _, record in linked(state, table, key, row, other)]

    def input(self, state, table, key, row, name, given, label):
        """Check that a given value is stored where it belongs."""
        held, times = self.held(state, table, key, row, name), self.times(name)
        found = None
        if held:
            found = plain(given) if any(same(given, value, times) for value in held) else plain(held[0], times)
            # An empty column is evidence too: the value was not stored there.
            found = "" if found is None else found
        self.entries.append((given, label, plain(given), found, held is not None))

    def check(self, effect, change):
        table = self.profile.tables[effect["table"]]
        for name, rule in effect.get("where", {}).items():
            label = f"record.{name}"
            if "input" in rule:
                given = self.given(rule["input"])
                if given is not None:
                    self.input(self.before, table, change.key, change.before, name, given, label)
                continue
            held = self.held(self.before, table, change.key, change.before, name)
            wanted = self.word(name, rule["is"])
            self.expected[label] = wanted
            if self.translated(wanted, rule["is"]):
                self.doubt(label, wanted, rule["is"])
                continue
            self.observed[label] = wanted if held and held[0] == wanted else None
            if held and held[0] != wanted:
                self.notes[label] = f"the record was {held[0]!r}, and only {wanted!r} was demonstrated"
        for name, rule in effect.get("set", {}).items():
            self.stored(table, change, name, rule)
        for name in effect.get("also", ()):
            self.expected[name], self.observed[name] = True, None
            self.notes[name] = "this changed in the demonstration, and nothing explains its value"

    @staticmethod
    def translated(wanted, value):
        return str(wanted).casefold() != str(value).casefold()

    def doubt(self, label, wanted, value):
        """A model's translation of a state cannot be proof. "draft" read as "sent" would pass anything."""
        self.observed[label] = None
        self.notes[label] = f"this app is thought to say {wanted!r} for {value!r}, which nothing confirms"

    def word(self, name, value):
        return self.profile.words.get(name, {}).get(value, value)

    def stored(self, table, change, name, rule):
        [(kind, detail)] = rule.items()
        row, key = change.after, change.key
        if kind == "input":
            return self.input(self.after, table, key, row, name, self.given(detail), name)
        if kind == "product":
            left, right = (number(self.given(part)) for part in detail)
            return self.input(self.after, table, key, row, name, format((left * right).normalize(), "f"), name)
        if kind == "record":
            for column, part in detail.items():
                if self.given(part) is not None:
                    self.input(self.after, table, key, row, column, self.given(part), f"{name}: {column}")
            return None
        if kind == "new":
            owner = self.profile.tables.get(detail)
            self.expected[name] = True
            self.observed[name] = None if not owner else any(
                (owner, found) in self.added for found, _ in linked(self.after, table, key, row, owner))
            return None
        held = self.held(self.after, table, key, row, name)
        value = held[0] if held else None
        if kind == "is":
            wanted = self.word(name, detail)
            self.expected[name] = wanted
            self.observed[name] = plain(value) if held and value is not None else None
            if self.translated(wanted, detail) and self.observed[name] == wanted:
                self.doubt(name, wanted, detail)
        elif kind in ("marked", "cleared"):
            old = None
            if held and change.before is not None:
                old = (self.held(self.before, table, key, change.before, name) or [None])[0]
            self.expected[name] = True
            self.observed[name] = None if not held else (
                (value not in EMPTY and old in EMPTY) if kind == "marked" else (value in EMPTY and old not in EMPTY))
        elif kind == "same_as":
            other = self.held(self.after, table, key, row, detail)
            self.expected[name] = True
            self.observed[name] = same(value, other[0]) if held and other else None
        return None

    def routine(self, change):
        """Columns of an update that carry no meaning: change times and version counters."""
        return {column for column in change.columns
                if clock(change.before.get(column), change.after[column], column)
                or (re.search(r"version|revision|etag", column, re.I) and isinstance(change.after[column], int)
                    and change.after[column] == (change.before.get(column) or 0) + 1)}

    def score(self, effect, change):
        """How many of an effect's rules a change satisfies, to pair several of each."""
        trial = _Run(self.skill, self.inputs, self.before, self.after, self.profile)
        trial.check(effect, change)
        facts = [(want, found) for _, _, want, found, _ in trial.entries]
        facts += [(want, trial.observed.get(name)) for name, want in trial.expected.items()]
        return sum(want == found for want, found in facts)

    def unique(self, effect, table):
        """Whether the given values single out one record. Two that fit prove nothing."""
        rules = [(name, self.given(rule["input"])) for name, rule in effect["where"].items() if "input" in rule]
        rules = [(name, given) for name, given in rules if given is not None and self.profile.columns.get(name)]
        own = [item for item in rules if self.profile.columns[item[0]].split(".", 1)[0] == table]
        fits = 0
        for key, row in self.before[table].items():
            if all(any(same(given, value, self.times(name)) for value in self.held(self.before, table, key, row, name))
                   for name, given in own + [item for item in rules if item not in own]):
                fits += 1
        label = f"record.{effect['table']}"
        self.expected[label] = True
        self.observed[label] = True if fits == 1 else None
        self.notes[label] = f"{fits} records fit the given values, so the right one cannot be told apart"

    def finish(self, mail):
        groups = {}
        for effect in self.skill.effects:
            groups.setdefault((effect["op"], effect["table"]), []).append(effect)
        used = set()
        for (op, name), effects in groups.items():
            label, table = f"{name}.{PAST[op]}", self.profile.tables.get(name)
            self.expected[label] = len(effects)
            if table not in self.after:
                self.observed[label] = None
                self.notes[label] = "this app's table for it is not known"
                continue
            mine = [change for change in self.changes if change.op == op and change.table == table
                    and (op != "update" or set(change.columns) - self.routine(change))]
            self.observed[label] = len(mine)
            used |= {id(change) for change in mine}
            if op != "add":
                self.unique(effects[0], table)
            left = list(mine)
            for effect in effects:
                if not left:
                    break
                best = left[0] if len(effects) == len(mine) == 1 else max(
                    left, key=lambda change: self.score(effect, change))
                left.remove(best)
                self.check(effect, best)
                if op == "update":
                    self.extra(effect, best, table)
        self.conclude()
        self.others(used)
        self.expected["smtp.added"], self.observed["smtp.added"] = self.skill.mail, mail

    def extra(self, effect, change, table):
        """An edit may change what was asked for and nothing else."""
        asked = {self.profile.columns.get(name) for name in [*effect.get("set", {}), *effect.get("also", ())]}
        for column in change.columns:
            place = f"{table}.{column}"
            if column in self.routine(change):
                self.ignored.add(place)
            elif place not in asked:
                self.observed[f"{place}.changed"] = True

    def conclude(self):
        """Each given value must be found somewhere. Every place known to hold it must agree."""
        known = {given for given, _, _, _, stored in self.entries if stored}
        for given, label, wanted, found, stored in self.entries:
            if stored or given not in known:
                self.expected[label], self.observed[label] = wanted, found
                known.add(given)
                if not stored:
                    self.notes[label] = "where this app stores it is not known"

    def others(self, used):
        """Everything else that changed. Nothing is dropped without being listed."""
        for change in self.changes:
            if id(change) in used:
                continue
            quiet = change.op == "update" and not set(change.columns) - self.routine(change)
            if change.table in self.profile.log or quiet:
                self.ignored.add(change.table)
                continue
            name = f"{change.table}.{PAST.get(change.op, change.op + 'd')}"
            if name in self.expected:
                name += " elsewhere"
            self.observed[name] = self.observed.get(name, 0) + 1

    def copies(self):
        """Search indexes whose changes only repeat the records that were accounted for.

        Any other virtual table is out of sight, and stays so unless a person has
        reviewed it. An index could hold something that no ordinary table shows.
        """
        known = {word for table in self.after for word in _tokens(table)}
        for change in self.changes:
            for row in (change.before, change.after):
                known |= {word for value in (row or {}).values() for word in _tokens(value)}
        found = set()
        for name, new in self.after.search.items():
            old = self.before.search.get(name)
            if old is None or new is None:
                continue
            moved = [(new.get(key) or old.get(key)) for key in old.keys() | new.keys() if old.get(key) != new.get(key)]
            if all(_tokens(cell) <= known for row in moved for cell in row):
                found |= {name, *(part for part in self.after.derived if part.startswith(name + "_"))}
        return found


def _tokens(value):
    """Words without a plural s, so that an index may say "client" for the table clients."""
    return {re.sub(r"s$", "", word) for word in re.findall(r"\w+", str("" if value is None else value).lower())}


def verify(skill, inputs, before, after, profile=None, *, mail=None):
    """Judge a run from the database before and after it, and the mail it sent.

    `inputs` are the values the run was asked to use. Values that only help to find
    a record may be left out if the others single it out. `mail` is a count from a
    server the app is known to reach, or None. Missing evidence is never a match.
    """
    if not skill.effects:
        raise ValueError("The skill expects no change, so there is nothing to check")
    for effect in skill.effects:
        for name, rule in effect.get("set", {}).items():
            needed = [rule["input"]] if "input" in rule else rule.get("product", [])
            missing = [part for part in needed if inputs.get(part) in (None, "")]
            if missing:
                raise ValueError(f"Give a value for {missing[0]}")
            for part in rule.get("product", []):
                if number(inputs[part]) is None:
                    raise ValueError(f"{part} needs a number")
        finds = [rule["input"] for rule in effect.get("where", {}).values() if "input" in rule]
        if finds and not any(inputs.get(part) not in (None, "") for part in finds):
            raise ValueError(f"Say which record, with any of {', '.join(finds)}")
    unknown = sorted(set(inputs) - set(skill.inputs))
    if unknown:
        raise ValueError(f"The skill has no input {unknown[0]}")
    run = _Run(skill, inputs, before, after, profile or Profile.home(skill))
    run.finish(mail)
    observed = Effects(run.observed, ignored=run.ignored)
    report = compare(run.expected, observed).coverage(
        {*before.derived, *after.derived}, run.copies() | set(run.profile.log))
    for name in before.derived + after.derived:
        run.notes["table." + name] = "this virtual table cannot be seen into, and nobody has reviewed it"
    return Result(report, run.expected, run.observed, run.notes)


def save(result, path):
    """Write a result for a person to read."""
    data = dict(verdict=result.verdict, reasons=result.reasons(), ignored=list(result.report.ignored),
                expected=result.expected, observed=result.observed)
    with open(path, "w", encoding="utf-8") as out:
        json.dump(data, out, indent=1, default=str)
