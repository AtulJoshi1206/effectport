"""Row-level changes between two reads of a SQLite database."""
import re
import sqlite3
from ._sqlite import reader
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
        self.columns = {}  # Names with declared types, also for tables that hold nothing yet.
        self.derived = ()
        self.search = {}  # Rows of full-text indexes, or None for one that cannot be read.


def _quote(name):
    return '"' + name.replace('"', '""') + '"'


def _index(con, name):
    """An index usually repeats text kept elsewhere. Reading it shows whether that is all it holds."""
    try:
        return {row[0]: tuple(row[1:]) for row in con.execute(f"SELECT rowid, * FROM {_quote(name)}")}
    except sqlite3.Error:
        return None


def read(db, *, max_bytes=None):
    """Read every table in one transaction. Virtual tables are listed apart from the others."""
    state = State()
    uri = Path(db).resolve(strict=True).as_uri() + "?mode=ro"
    with closing(reader(uri, timeout=10)) as con:
        con.execute("BEGIN")
        if max_bytes is not None:
            pages = con.execute("PRAGMA page_count").fetchone()[0]
            size = con.execute("PRAGMA page_size").fetchone()[0]
            if pages * size > max_bytes:
                raise ValueError("Snapshot exceeds the byte budget")
        found = con.execute("SELECT name, sql FROM sqlite_master WHERE type='table' "
                            "AND name NOT GLOB 'sqlite_*' ORDER BY name").fetchall()
        virtual = {name for name, sql in found if (sql or "").upper().startswith("CREATE VIRTUAL")}
        shadow = {f"{name}_{part}" for name in virtual for part in SHADOWS}
        # SQLite 3.37+ identifies actual shadow tables, including custom modules.
        kinds = {row[1]: row[2] for row in con.execute("PRAGMA table_list") if row[0] == "main"}
        skipped = ({name for name, kind in kinds.items() if kind in {"virtual", "shadow"}}
                   if kinds else virtual | shadow)
        state.derived = tuple(name for name, _ in found if name in skipped)
        for name, sql in found:
            if name in state.derived:
                # An index declared without content gives back empty rows, which show nothing.
                if name in virtual and re.search(r"USING\s+fts", sql, re.I) \
                        and not re.search(r"""content\s*=\s*(''|"")""", sql, re.I):
                    state.search[name] = _index(con, name)
                continue
            info = con.execute(f"PRAGMA table_info({_quote(name)})").fetchall()
            keys = [row[1] for row in sorted(info, key=lambda row: row[5]) if row[5]]
            # SQLite allows an empty key unless the column is INTEGER PRIMARY KEY. Such a
            # key names no record, so the table falls back to SQLite's own row number.
            if keys and con.execute(f"SELECT 1 FROM {_quote(name)} WHERE " + " OR ".join(
                    f"{_quote(key)} IS NULL" for key in keys) + " LIMIT 1").fetchone():
                keys = []
            prefix = ""
            if not keys:
                names = {r[1].lower() for r in con.execute(f"PRAGMA table_xinfo({_quote(name)})")}
                identity = next((x for x in ("_rowid_", "rowid", "oid") if x not in names), None)
                if identity is None:
                    raise ValueError("All SQLite row identifiers are shadowed")
                prefix = identity + ", "
            rows = con.execute(f"SELECT {prefix}* FROM {_quote(name)}")
            # Cursor metadata includes generated columns omitted by table_info.
            offset = 0 if keys else 1
            columns = [entry[0] for entry in rows.description[offset:]]
            declared = {row[1]: row[2].lower() for row in info}
            state.columns[name] = {column: declared.get(column, "") for column in columns}
            state[name] = {}
            for row in rows:
                record = dict(zip(columns, row[offset:], strict=True))
                key = tuple(record[k] for k in keys) if keys else row[:1]
                if key in state[name] or None in key:
                    raise ValueError("Missing or ambiguous SQLite identity")
                state[name][key] = record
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
