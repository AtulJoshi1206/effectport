"""Create a per-run fixture from a trusted SQLite database, including committed WAL data."""
from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from time import monotonic


@contextmanager
def disposable(database, *, max_bytes=16 * 1024 * 1024):
    """Give a cooperative application a private path. Discard that copy even on failure."""
    if type(max_bytes) is not int or max_bytes <= 0:
        raise ValueError("Use a positive byte budget")
    uri = Path(database).resolve(strict=True).as_uri() + "?mode=ro"
    with TemporaryDirectory(prefix="effectport-") as folder:
        path = Path(folder) / "test.sqlite"
        with closing(sqlite3.connect(uri, uri=True, timeout=1)) as source, closing(sqlite3.connect(path)) as dest:
            page = source.execute("PRAGMA page_size").fetchone()[0]
            deadline = monotonic() + 10

            def progress(status, remaining, total):
                if page * total > max_bytes:
                    raise ValueError("Fixture exceeds the byte budget")
                if monotonic() > deadline:
                    raise TimeoutError("SQLite backup did not complete")

            source.backup(dest, pages=64, progress=progress)
        yield path
