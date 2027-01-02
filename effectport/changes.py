"""Row-level changes between two reads of a SQLite database."""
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
        self.derived = ()


def _quote(name):
    return '"' + name.replace('"', '""') + '"'


def read(db):
    """Read every table in one transaction. Search indexes are listed, not read."""
    state = State()
    uri = Path(db).resolve(strict=True).as_uri() + "?mode=ro"
    with closing(reader(uri, timeout=10)) as con:
        con.execute("BEGIN")
        found = con.execute("SELECT name, sql FROM sqlite_master WHERE type='table' "
                            "AND name NOT GLOB 'sqlite_*' ORDER BY name").fetchall()
        virtual = {name for name, sql in found if (sql or "").upper().startswith("CREATE VIRTUAL")}
        shadow = {f"{name}_{part}" for name in virtual for part in SHADOWS}
        # SQLite 3.37+ identifies actual shadow tables, including custom modules.
        kinds = {row[1]: row[2] for row in con.execute("PRAGMA table_list") if row[0] == "main"}
        skipped = ({name for name, kind in kinds.items() if kind in {"virtual", "shadow"}}
                   if kinds else virtual | shadow)
        state.derived = tuple(name for name, _ in found if name in skipped)
        for name, _ in found:
            if name in state.derived:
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
            state[name] = {}
            for row in rows:
                record = dict(zip(columns, row[offset:], strict=True))
                key = tuple(record[k] for k in keys) if keys else row[:1]
                if key in state[name] or None in key:
                    raise ValueError("Missing or ambiguous SQLite identity")
                state[name][key] = record
            state.links[name] = {
                row[3]: (row[2], row[4]) for row in con.execute(f"PRAGMA foreign_key_list({_quote(name)})")}
    return state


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
