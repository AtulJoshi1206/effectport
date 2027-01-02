"""Combine a SQLite observation with an isolated SMTP sink's message count."""
from .plugins import CounterPlugin, observe_counters


def observe_with_mail(db, action, *, count=None, ignore=(), wait_seconds=0):
    """Missing, unavailable or reset counters cannot establish zero delivery."""
    return observe_counters(db, action, plugins=[CounterPlugin("smtp", count)],
                            ignore=ignore, wait_seconds=wait_seconds)
