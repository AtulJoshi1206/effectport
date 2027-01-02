"""Preserve non-UTF8 SQLite TEXT separately from BLOB and valid Unicode."""
import sqlite3


def reader(uri, **kwargs):
    con = sqlite3.connect(uri, uri=True, **kwargs)
    con.text_factory = lambda data: data.decode("utf-8", errors="surrogateescape")
    return con


def parameter(value):
    """SQLite cannot directly bind a Python string containing escaped bytes."""
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            return "CAST(? AS TEXT)", value.encode("utf-8", errors="surrogateescape")
    return "?", value
