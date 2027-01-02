"""Row-level changes between two reads of a SQLite database."""
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

# SQLite keeps full-text search data in these companions of a virtual table.
SHADOWS = ("content", "data", "idx", "docsize", "config", "segments", "segdir", "stat")


@dataclass(frozen=True)
class Change:
    op: str  # "add", "remove", "update", "create" or "drop"
    table: str
    key: tuple = ()
    before: dict | None = None
    after: dict | None = None

    @property
    def columns(self):
        """Columns an update changed, including changes of storage type."""
        if self.op != "update":
            return ()
        return tuple(name for name in self.after if name not in self.before
                     or _typed(self.before[name]) != _typed(self.after[name]))

    def to_dict(self):
        return {"op": self.op, "table": self.table, "key": list(self.key),
                "before": self.before, "after": self.after}


def _typed(value):
    return type(value), value


class State(dict):
    """Rows by table and key, with the links between tables they were read with."""

    def __init__(self):
        super().__init__()
        self.links = {}
        self.derived = ()


def _quote(name):
    return '"' + name.replace('"', '""') + '"'


def read(db):
    """Read every table in one transaction. Search indexes are listed, not read."""
    state = State()
    uri = Path(db).resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=10)) as con:
        con.execute("BEGIN")
        found = con.execute("SELECT name, sql FROM sqlite_master WHERE type='table' "
                            "AND name NOT GLOB 'sqlite_*' ORDER BY name").fetchall()
        virtual = {name for name, sql in found if (sql or "").upper().startswith("CREATE VIRTUAL")}
        shadow = {f"{name}_{part}" for name in virtual for part in SHADOWS}
        state.derived = tuple(sorted(virtual))
        for name, _ in found:
            if name in virtual | shadow:
                continue
            info = con.execute(f"PRAGMA table_info({_quote(name)})").fetchall()
            columns = [row[1] for row in info]
            keys = [row[1] for row in sorted(info, key=lambda row: row[5]) if row[5]]
            rows = con.execute(f"SELECT {'' if keys else '_rowid_, '}* FROM {_quote(name)}")
            state[name] = {}
            for row in rows:
                if keys:
                    record = dict(zip(columns, row))
                    state[name][tuple(record[key] for key in keys)] = record
                else:
                    state[name][row[:1]] = dict(zip(columns, row[1:]))
            state.links[name] = {
                row[3]: (row[2], row[4]) for row in con.execute(f"PRAGMA foreign_key_list({_quote(name)})")}
    _infer_links(state)
    return state


def _infer_links(state):
    """Find links that are used but not declared, such as customer_id without a foreign key.

    The column must be named after the other table, and every value must be a key there.
    """
    stem = lambda name: re.sub(r"(ies|es|s)$", "", name.lower())  # noqa: E731
    for table, rows in state.items():
        for column in next(iter(rows.values()), ()):
            base = re.sub(r"_?(id|uuid|ref|key)$", "", column.lower())
            if not base or base == column.lower() or column in state.links[table]:
                continue
            used = {row[column] for row in rows.values()} - {None}
            for other, records in state.items():
                if other != table and used and stem(other) in (stem(base), stem(base) + "y") \
                        and used <= {key[0] for key in records if len(key) == 1}:
                    state.links[table][column] = (other, None)


def linked(state, table, key, row, other):
    """Records of another table this record points to, or that point to it."""
    if other == table:
        return [(key, row)]
    for column, (owner, target) in state.links.get(table, {}).items():
        if owner == other:
            if row.get(column) is None:
                return []
            direct = state.get(other, {}).get((row[column],))
            if direct is not None and (not target or direct.get(target) == row[column]):
                return [((row[column],), direct)]
            return [(found, parent) for found, parent in state.get(other, {}).items()
                    if target and parent.get(target) == row[column]]
    found = []
    for column, (owner, target) in state.links.get(other, {}).items():
        if owner == table:
            wanted = row.get(target) if target else key[0]
            found += [(name, child) for name, child in state.get(other, {}).items()
                      if child.get(column) is not None and child[column] == wanted]
    return found


def diff(before, after):
    """List what happened to each record. An edit is one update, not a removal and an addition."""
    found = []
    for table in sorted(before.keys() | after.keys()):
        if table not in after:
            found.append(Change("drop", table))
            continue
        if table not in before:
            found.append(Change("create", table))
        old, new = before.get(table, {}), after[table]
        for key in sorted(old.keys() | new.keys(), key=repr):
            if key not in old:
                found.append(Change("add", table, key, None, new[key]))
            elif key not in new:
                found.append(Change("remove", table, key, old[key], None))
            else:
                change = Change("update", table, key, old[key], new[key])
                if change.columns or old[key].keys() != new[key].keys():
                    found.append(change)
    return found
