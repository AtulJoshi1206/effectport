"""Read committed SQLite state in small, isolated test databases."""
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

Snapshot = dict[str, Counter]


def snapshot(db, *, ignore=()) -> Snapshot:
    """Read all included tables in a single read transaction."""
    if isinstance(ignore, str):
        raise TypeError("Pass a collection of table names")
    excluded = set(ignore)
    uri = Path(db).resolve(strict=True).as_uri() + "?mode=ro"
    state = {}
    with closing(sqlite3.connect(uri, uri=True)) as con:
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
