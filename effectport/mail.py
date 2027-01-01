"""Combine a SQLite observation with an isolated SMTP sink's message count."""
from math import isfinite
from time import sleep

from .observe import observe


def _count(reader):
    if reader is None:
        return None
    try:
        value = reader()
    except (OSError, TimeoutError):
        return None
    return value if type(value) is int and value >= 0 else None


def observe_with_mail(db, action, *, count=None, ignore=(), wait_seconds=0):
    """Missing, unavailable or reset counters cannot establish zero delivery."""
    if not isfinite(wait_seconds) or wait_seconds < 0:
        raise ValueError("Use a finite, nonnegative mail window")
    before = _count(count)
    def settled():
        action()
        if wait_seconds:
            sleep(wait_seconds)

    effects = observe(db, settled, ignore=ignore)
    after = _count(count)
    if "smtp.added" in effects:
        raise ValueError("Table name smtp conflicts with SMTP evidence")
    effects["smtp.added"] = (
        after - before if before is not None and after is not None and after >= before
        else None
    )
    return effects
