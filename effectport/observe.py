"""Read committed SQLite state in small, isolated test databases."""
from ._sqlite import reader, parameter
from collections import Counter
from contextlib import closing
from pathlib import Path

Snapshot = dict[str, Counter]


class Effects(dict):
    """Keep exclusions separate from observed values."""
    def __init__(self, values, *, ignored=()):
        super().__init__(values)
        self.ignored = tuple(sorted(set(ignored)))


def read_fields(db, table, fields, *, key, identity):
    """Project one uniquely identified row into named effects. Missing means unknown."""
    def quote(name):
        return '"' + name.replace('"', '""') + '"'

    if not fields:
        raise ValueError("Select at least one field")
    uri = Path(db).resolve(strict=True).as_uri() + "?mode=ro"
    with closing(reader(uri)) as con:
        columns = ", ".join("t." + quote(col) for col in fields.values())
        placeholder, identity = parameter(identity)
        rows = con.execute(
            f"SELECT {columns} FROM {quote(table)} AS t WHERE t.{quote(key)} = {placeholder} LIMIT 2",
            (identity,),
        ).fetchall()
    if len(rows) > 1:
        raise ValueError("Ambiguous record identity")
    return dict(zip(fields, rows[0])) if rows else dict.fromkeys(fields)


def snapshot(db, *, ignore=()) -> Snapshot:
    """Read all included tables in a single read transaction."""
    if isinstance(ignore, str):
        raise TypeError("Pass a collection of table names")
    excluded = set(ignore)
    uri = Path(db).resolve(strict=True).as_uri() + "?mode=ro"
    state = {}
    with closing(reader(uri)) as con:
        con.execute("BEGIN")
        names = con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT GLOB 'sqlite_*' ORDER BY name"
        )
        for (name,) in names:
            if name in excluded:
                continue
            quoted = name.replace('"', '""')
            rows = con.execute(f'SELECT * FROM "{quoted}"')
            # Python equates 1 and 1.0. Preserve SQLite storage types.
            state[name] = Counter(tuple((type(v), v) for v in row) for row in rows)
    return state


def diff(before: Snapshot, after: Snapshot) -> dict[str, int]:
    """Count net row additions and removals, retaining table lifecycle events."""
    effects = {}
    for name in sorted(before.keys() | after.keys()):
        old = before.get(name, Counter())
        new = after.get(name, Counter())
        effects[name + ".added"] = (new - old).total()
        effects[name + ".removed"] = (old - new).total()
        if name not in before:
            effects[name + ".created"] = True
        if name not in after:
            effects[name + ".dropped"] = True
    return effects


def observe(db, action, *, ignore=()):
    """Call action once. Exceptions propagate and writes are not rolled back."""
    if isinstance(ignore, str):
        raise TypeError("Pass a collection of table names")
    excluded = tuple(ignore)
    before = snapshot(db, ignore=excluded)
    action()
    return Effects(diff(before, snapshot(db, ignore=excluded)), ignored=excluded)


def normalize(effects, aliases):
    """Rename resources while preserving operation and unmapped effects."""
    result = Effects({}, ignored=getattr(effects, "ignored", ()))
    for key, value in effects.items():
        table, sep, operation = key.rpartition(".")
        if not sep or not table or not operation:
            raise ValueError(f"Expected resource.operation, got {key!r}")
        resource = aliases.get(table, table)
        if not isinstance(resource, str) or not resource.strip():
            raise ValueError("Resource names must be nonempty strings")
        canonical = f"{resource}.{operation}"
        if canonical in result:
            raise ValueError(f"Ambiguous resource mapping for {canonical}")
        result[canonical] = value
    return result
