"""Profile mapping: find where a new app keeps what a skill talks about.

It is settled before anything is done in the app, from its tables alone. What the
skill expects is never part of it, so a mapping can be wrong but cannot lower the bar:
a wrong place holds other values, and that shows up as a mismatch or as unknown.
"""
import json
import re

from .automatic import _words
from .claude import answer
from .private import Guard
from .verify import Profile, places

# Only a table named as a log may be set aside, whatever a model says, and never one that could
# hold an effect someone would want to know about.
LOG = {"log", "logs", "event", "events", "audit", "audits", "history", "histories", "activity", "activities", "trail"}
NEVER_LOG = re.compile(r"mail|messag|outbox|queue|job|notif|webhook|pay|transact|refund|charge|order|send|sent", re.I)


def is_log(table):
    """Whether a table's name says that it only keeps a history."""
    words = re.sub(r"([a-z])([A-Z])", r"\1_\2", table).lower().split("_")
    return bool(LOG.intersection(words)) and not NEVER_LOG.search(table)


SYSTEM = """You match the fields of one business app to the database of another.
Reply with one JSON object and nothing else:
{"tables": {"<field table>": "<table in this app>" or null},
 "columns": {"<field>": "<table>.<column> in this app" or null},
 "cents": ["<field whose amounts this app stores in cents or another smallest unit>"],
 "words": {"<field>": {"<word used in the first app>": "<word this app stores for the same state>"}},
 "log": ["<table that only keeps a history of activity>"]}
Use null when this app has nothing that holds the same thing. Do not guess.
Amounts of money kept in an integer column are almost always in cents. Look at the values if there are any.
A column may be in a linked table, such as the name of an invoice's client in the clients table.
List under log only tables that record what people did, never ones that hold or send something."""


def tables(state, rows=2, width=40):
    """The tables of an app in words, with private values hidden."""
    guard, lines = Guard(), []
    for name, records in state.items():
        samples = [guard.row(row) for row in list(records.values())[-rows:]]
        columns = [f"{column} {kind}".strip() for column, kind in state.columns.get(name, {}).items()]
        lines.append(f"{name} ({len(records)} records){': ' + ', '.join(columns) if columns else ''}")
        for row in samples:
            shown = {column: str(value)[:width] for column, value in row.items() if value is not None}
            lines.append("  " + json.dumps(shown, ensure_ascii=False))
        for column, (owner, _) in state.links.get(name, {}).items():
            lines.append(f"  {column} points to {owner}")
    return "\n".join(lines)


def _fields(skill):
    """What has to be found, with an example of each value where there is one."""
    lines, rules = [], {}
    for effect in skill.effects:
        for name, rule in [*effect.get("where", {}).items(), *effect.get("set", {}).items()]:
            rules[name] = rule
    for name in places(skill)[1]:
        rule = rules.get(name, {})
        example = skill.inputs.get(name, {}).get("example") or (rule.get("is") and f"the word {rule['is']!r}")
        kind = "a date that marks the record" if "marked" in rule else "an amount worked out from others" \
            if "product" in rule else f"for example {example}" if example else "no example"
        lines.append(f"{name}: {kind}")
    return lines


def _checked(skill, state, data):
    """Accept a mapping only if every name in it exists. Drop nothing silently."""
    wanted_tables, wanted_columns = places(skill)
    found = {name: data["tables"].get(name) for name in wanted_tables}
    columns = {name: data["columns"].get(name) for name in wanted_columns}
    for name, table in found.items():
        if table is not None and table not in state:
            raise ValueError(f"there is no table {table!r}")
    for name, place in columns.items():
        if place is None:
            continue
        table, _, column = str(place).partition(".")
        if column not in state.columns.get(table, ()):
            raise ValueError(f"there is no column {place!r}")
    places_used = [place for place in columns.values() if place]
    repeated = {place for place in places_used if places_used.count(place) > 1}
    for place in repeated:
        # Two fields may share a place only if the skill gives them the same value.
        names = [name for name, used in columns.items() if used == place]
        given = {json.dumps(effect["set"][name], sort_keys=True) for effect in skill.effects
                 for name in names if name in effect.get("set", {})}
        if len(given) > 1:
            raise ValueError(f"{' and '.join(names)} cannot both be {place}")
    log = [table for table in data.get("log") or [] if table in state and table not in found.values() and is_log(table)]
    words = {name: {str(k): str(v) for k, v in pairs.items() if v is not None} for name, pairs in (data.get("words") or {}).items()
             if name in columns and isinstance(pairs, dict)}
    return Profile({k: v for k, v in found.items() if v}, {k: v for k, v in columns.items() if v},
                   [name for name in data.get("cents") or [] if name in columns], words, log)


def ask(skill, state, model):
    """Have a model match the fields. Returns the profile and every reply paid for."""
    prompt = ("Fields to find:\n" + "\n".join(_fields(skill)) + "\n\nTables of this app:\n" + tables(state))
    return answer(model, SYSTEM, prompt, lambda data: _checked(skill, state, data))


def by_name(skill, state):
    """Match the fields by the words in their names, without a model."""
    def best(name, options):
        words = _words(name)
        scored = sorted(((len(words & _words(option)) / len(words | _words(option)), option)
                         for option in options if words & _words(option)), reverse=True)
        if scored and (len(scored) == 1 or scored[0][0] > scored[1][0]):
            return scored[0][1]
        return None
    wanted_tables, wanted_columns = places(skill)
    found = {name: best(name, state) for name in wanted_tables}
    columns = {}
    for name in wanted_columns:
        table, column = name.split(".", 1)
        place = best(column, state.columns.get(found.get(table), ()))
        columns[name] = f"{found[table]}.{place}" if place else None
    used = list(columns.values())
    columns = {name: place if used.count(place) == 1 else None for name, place in columns.items()}
    # Whole numbers in a column of amounts are the usual sign of cents.
    cents = []
    for name, place in columns.items():
        if place and re.search(r"price|total|amount|cost|rate", name):
            table, column = place.split(".", 1)
            values = [row[column] for row in state[table].values() if row[column] not in (None, 0)]
            if values and all(type(value) is int for value in values) and all(value % 100 == 0 for value in values):
                cents.append(name)
    log = [table for table in state if is_log(table) and table not in found.values()]
    return Profile({k: v for k, v in found.items() if v}, {k: v for k, v in columns.items() if v}, cents, {}, log)
